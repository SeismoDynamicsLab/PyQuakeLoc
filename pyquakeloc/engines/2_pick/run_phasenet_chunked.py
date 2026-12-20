#!/usr/bin/env python3
"""Run PhaseNet on long SAC files in bounded-memory time chunks."""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

import obspy
import pandas as pd
from obspy import UTCDateTime


PICK_COLUMNS = [
    "station_id",
    "begin_time",
    "phase_index",
    "phase_time",
    "phase_score",
    "phase_type",
    "file_name",
    "phase_amplitude",
    "phase_amp",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phasenet-dir", required=True)
    parser.add_argument("--model-dir", required=True)
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--data-list", required=True)
    parser.add_argument("--result-dir", required=True)
    parser.add_argument("--batch-size", default="1")
    parser.add_argument("--highpass-filter", required=True)
    parser.add_argument("--min-p-prob", required=True)
    parser.add_argument("--min-s-prob", required=True)
    parser.add_argument("--chunk-hours", type=float, default=6.0)
    parser.add_argument("--overlap-seconds", type=float, default=60.0)
    parser.add_argument("--sampling-rate", type=float, default=100.0)
    parser.add_argument("--amplitude", action="store_true")
    return parser.parse_args()


def read_file_names(path: Path) -> list[str]:
    table = pd.read_csv(path)
    if "fname" not in table:
        raise ValueError(f"{path} must contain a fname column")
    return [str(value) for value in table["fname"].dropna()]


def write_chunk(
    source: Path,
    target: Path,
    read_start: UTCDateTime,
    read_end: UTCDateTime,
) -> bool:
    stream = obspy.read(str(source))
    if not stream:
        return False
    available_start = min(trace.stats.starttime for trace in stream)
    available_end = max(trace.stats.endtime for trace in stream)
    if available_end < read_start or available_start >= read_end:
        return False
    # PhaseNet derives absolute pick times from the SAC start header. The extra
    # context is discarded after inference, so chunk boundaries do not create
    # duplicate catalog picks.
    stream.trim(max(available_start, read_start), min(available_end, read_end), pad=False)
    if not stream or max(trace.stats.npts for trace in stream) < 2:
        return False
    stream.write(str(target), format="SAC")
    return True


def main() -> int:
    args = parse_args()
    data_dir = Path(args.data_dir).resolve()
    result_dir = Path(args.result_dir).resolve()
    result_dir.mkdir(parents=True, exist_ok=True)
    file_names = read_file_names(Path(args.data_list))
    if not file_names:
        raise RuntimeError("No SAC files were listed")

    day_text = data_dir.name
    day_start = UTCDateTime(
        f"{day_text[:4]}-{day_text[4:6]}-{day_text[6:8]}T00:00:00Z"
    )
    day_end = day_start + 86400
    chunk_seconds = args.chunk_hours * 3600.0
    all_picks: list[pd.DataFrame] = []
    predict = Path(args.phasenet_dir) / "phasenet" / "predict.py"

    chunk_index = 0
    core_start = day_start
    while core_start < day_end:
        core_end = min(core_start + chunk_seconds, day_end)
        read_start = max(day_start, core_start - args.overlap_seconds)
        read_end = min(day_end, core_end + args.overlap_seconds)
        with tempfile.TemporaryDirectory(prefix=f"pyquakeloc_pick_{day_text}_") as temp:
            temp_root = Path(temp)
            chunk_data = temp_root / "sac"
            chunk_result = temp_root / "result"
            chunk_data.mkdir()
            chunk_result.mkdir()
            name_map: dict[str, str] = {}
            chunk_names: list[str] = []
            for file_name in file_names:
                source = data_dir / file_name
                chunk_name = f"{source.stem}.chunk{chunk_index:02d}{source.suffix}"
                if write_chunk(source, chunk_data / chunk_name, read_start, read_end):
                    chunk_names.append(chunk_name)
                    name_map[chunk_name] = file_name

            if chunk_names:
                chunk_list = temp_root / "fname.csv"
                pd.DataFrame({"fname": chunk_names}).to_csv(chunk_list, index=False)
                command = [
                    sys.executable,
                    str(predict),
                    "--mode=pred",
                    f"--model_dir={args.model_dir}",
                    f"--data_dir={chunk_data}",
                    f"--data_list={chunk_list}",
                    f"--result_dir={chunk_result}",
                    "--format=sac",
                    f"--batch_size={args.batch_size}",
                    f"--highpass_filter={args.highpass_filter}",
                    f"--min_p_prob={args.min_p_prob}",
                    f"--min_s_prob={args.min_s_prob}",
                ]
                if args.amplitude:
                    command.append("--amplitude")
                print(
                    f"[pick-chunk] {day_text} {core_start.isoformat()} "
                    f"to {core_end.isoformat()} ({len(chunk_names)} files)",
                    flush=True,
                )
                subprocess.run(command, check=True)
                chunk_csv = chunk_result / "picks.csv"
                if chunk_csv.exists() and chunk_csv.stat().st_size:
                    picks = pd.read_csv(chunk_csv)
                    phase_time = pd.to_datetime(picks["phase_time"], utc=True, errors="coerce")
                    start = pd.Timestamp(core_start.datetime, tz="UTC")
                    end = pd.Timestamp(core_end.datetime, tz="UTC")
                    keep = phase_time.ge(start) & phase_time.lt(end)
                    picks = picks.loc[keep].copy()
                    if not picks.empty:
                        picks["file_name"] = picks["file_name"].map(name_map)
                        picks["begin_time"] = day_start.strftime("%Y-%m-%dT%H:%M:%S.000")
                        seconds = (
                            pd.to_datetime(picks["phase_time"], utc=True)
                            - pd.Timestamp(day_start.datetime, tz="UTC")
                        ).dt.total_seconds()
                        picks["phase_index"] = (seconds * args.sampling_rate).round().astype(int)
                        all_picks.append(picks)
        core_start = core_end
        chunk_index += 1

    if not all_picks:
        raise RuntimeError(f"PhaseNet produced no picks for {day_text}")
    merged = pd.concat(all_picks, ignore_index=True)
    merged = merged.sort_values(
        ["phase_time", "station_id", "phase_type", "phase_score"],
        ascending=[True, True, True, False],
    )
    merged = merged.drop_duplicates(
        subset=["station_id", "phase_time", "phase_type"], keep="first"
    )
    for column in PICK_COLUMNS:
        if column not in merged:
            merged[column] = pd.NA
    merged[PICK_COLUMNS].to_csv(result_dir / "picks.csv", index=False)
    p_count = int((merged["phase_type"] == "P").sum())
    s_count = int((merged["phase_type"] == "S").sum())
    print(f"[pick-chunk] complete {day_text}: P={p_count}, S={s_count}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
