#!/usr/bin/env python3
"""Run a SeisBench picker and emit the PhaseNet-compatible daily pick contract."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

import numpy as np
import obspy
import pandas as pd
import yaml
from obspy import Stream, UTCDateTime


PICK_COLUMNS = [
    "station_id", "begin_time", "phase_index", "phase_time", "phase_score",
    "phase_type", "file_name", "phase_amplitude", "phase_amp",
]


@dataclass(frozen=True)
class TraceGroup:
    station_id: str
    files: tuple[Path, ...]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    return parser.parse_args()


def utc_days(start: str, end: str) -> Iterable[datetime]:
    cursor = datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone(timezone.utc)
    stop = datetime.fromisoformat(end.replace("Z", "+00:00")).astimezone(timezone.utc)
    cursor = cursor.replace(hour=0, minute=0, second=0, microsecond=0)
    while cursor < stop:
        yield cursor
        cursor += timedelta(days=1)


def discover_trace_groups(day_dir: Path, sac_glob: str) -> list[TraceGroup]:
    groups: dict[str, list[Path]] = {}
    for path in sorted(day_dir.glob(sac_glob)):
        try:
            trace = obspy.read(str(path), headonly=True)[0]
        except Exception as exc:
            raise RuntimeError(f"Unable to read SAC header {path}: {exc}") from exc
        stats = trace.stats
        network = str(getattr(stats, "network", "")).strip()
        station = str(getattr(stats, "station", "")).strip()
        location = str(getattr(stats, "location", "")).strip()
        channel = str(getattr(stats, "channel", "")).strip()
        if not network or not station or len(channel) < 2:
            raise ValueError(f"Incomplete NET/STA/channel SAC headers: {path}")
        station_id = f"{network}.{station}.{location}.{channel[:2]}"
        groups.setdefault(station_id, []).append(path)
    return [TraceGroup(key, tuple(value)) for key, value in sorted(groups.items())]


def read_group_chunk(group: TraceGroup, start: UTCDateTime, end: UTCDateTime,
                     highpass_hz: float | None) -> Stream:
    stream = Stream()
    for path in group.files:
        stream += obspy.read(str(path), starttime=start, endtime=end)
    if not stream:
        return stream
    stream.merge(method=1, fill_value=0)
    stream.trim(start, end, pad=False)
    if highpass_hz is not None:
        stream.detrend("demean")
        stream.filter("highpass", freq=highpass_hz, corners=4, zerophase=True)
    return stream


def load_model(settings: dict):
    try:
        import seisbench.models as sbm
    except ImportError as exc:
        raise RuntimeError(
            "pick.engine=seisbench requires SeisBench; install requirements-seisbench.txt "
            "in runtime.seisbench_environment"
        ) from exc
    model_name = settings["model"]
    model_class = getattr(sbm, model_name, None)
    if model_class is None:
        available = sorted(name for name in dir(sbm) if not name.startswith("_"))
        raise ValueError(f"Unknown SeisBench model {model_name!r}; available exports include {available}")
    model = model_class.from_pretrained(settings["pretrained"])
    device = settings.get("device", "auto")
    if device == "auto":
        model.to_preferred_device()
    else:
        model.to(device)
    model.eval()
    # Use the native CPU LSTM kernel in macOS verification and picker processes.
    # Changing the process backend also covers SeisBench worker threads.
    if sys.platform == "darwin" and model.device.type == "cpu":
        import torch
        if any(isinstance(layer, torch.nn.LSTM) for layer in model.modules()):
            torch.backends.mkldnn.enabled = False
            print(f"[picker] {model_name}: macOS native CPU LSTM (oneDNN disabled)", flush=True)
    return model


def pick_attributes(pick) -> tuple[str, UTCDateTime, float]:
    phase = str(getattr(pick, "phase", "")).upper()
    peak_time = getattr(pick, "peak_time", None)
    peak_value = getattr(pick, "peak_value", None)
    if peak_time is None or peak_value is None:
        raise ValueError(f"Unsupported SeisBench pick object: {pick!r}")
    return phase, UTCDateTime(peak_time), float(peak_value)


def sample_amplitude(stream: Stream, pick_time: UTCDateTime) -> float | None:
    values = []
    for trace in stream:
        index = int(round((pick_time - trace.stats.starttime) * trace.stats.sampling_rate))
        if 0 <= index < trace.stats.npts:
            value = float(abs(trace.data[index]))
            if np.isfinite(value):
                values.append(value)
    return max(values) if values else None


def classify_group(model, stream: Stream, group: TraceGroup, day_start: UTCDateTime,
                   core_start: UTCDateTime, core_end: UTCDateTime, settings: dict,
                   pick_config: dict) -> list[dict]:
    kwargs = {
        "batch_size": settings["batch_size"],
        "P_threshold": pick_config["minimum_p_probability"],
        "S_threshold": pick_config["minimum_s_probability"],
        "strict": settings["strict"],
        "flexible_horizontal_components": settings["flexible_horizontal_components"],
    }
    if settings.get("detection_threshold") is not None:
        kwargs["detection_threshold"] = settings["detection_threshold"]
    try:
        output = model.classify(stream, **kwargs)
    except TypeError as exc:
        raise RuntimeError(
            f"SeisBench model {settings['model']} rejected the configured classification "
            f"arguments {sorted(kwargs)}. Check the model's official classify interface."
        ) from exc

    rows = []
    names = ";".join(path.name for path in group.files)
    for pick in output.picks:
        phase, peak_time, score = pick_attributes(pick)
        if phase not in {"P", "S"} or not core_start <= peak_time < core_end:
            continue
        seconds = float(peak_time - day_start)
        amplitude = sample_amplitude(stream, peak_time) if pick_config["save_amplitude"] else None
        rows.append({
            "station_id": group.station_id,
            "begin_time": day_start.strftime("%Y-%m-%dT%H:%M:%S.000"),
            "phase_index": int(round(seconds * settings["output_sampling_rate_hz"])),
            "phase_time": peak_time.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "phase_score": score,
            "phase_type": phase,
            "file_name": names,
            "phase_amplitude": amplitude,
            "phase_amp": amplitude,
        })
    return rows


def signature(config: dict) -> str:
    selected = {
        "engine": config["pick"]["engine"],
        "sac_glob": config["pick"]["sac_glob"],
        "minimum_p_probability": config["pick"]["minimum_p_probability"],
        "minimum_s_probability": config["pick"]["minimum_s_probability"],
        "save_amplitude": config["pick"]["save_amplitude"],
        "seisbench": config["pick"]["seisbench"],
    }
    raw = json.dumps(selected, sort_keys=True, separators=(",", ":"))
    return "seisbench:" + hashlib.sha256(raw.encode()).hexdigest()


def process_day(model, day: datetime, config: dict) -> None:
    pick_config = config["pick"]
    settings = pick_config["seisbench"]
    day_text = day.strftime("%Y%m%d")
    day_dir = Path(pick_config["input_dir"]) / day_text
    result_dir = Path(pick_config["output_dir"]) / day_text
    result_dir.mkdir(parents=True, exist_ok=True)
    complete = result_dir / ".pick_complete"
    expected = signature(config)
    picks_csv = result_dir / "picks.csv"
    if picks_csv.is_file() and picks_csv.stat().st_size > 0 and complete.is_file():
        if complete.read_text(encoding="utf-8").strip() == expected:
            print(f"[pick] reuse completed {day_text}", flush=True)
            return
    if not day_dir.is_dir():
        raise FileNotFoundError(f"Missing daily waveform directory: {day_dir}")
    groups = discover_trace_groups(day_dir, pick_config["sac_glob"])
    if not groups:
        raise RuntimeError(f"No SAC files matching {pick_config['sac_glob']!r}: {day_dir}")

    day_start = UTCDateTime(day)
    day_end = day_start + 86400
    chunk_seconds = float(settings["chunk_hours"]) * 3600
    overlap = float(settings["overlap_seconds"])
    highpass = (float(pick_config["highpass_filter_hz"])
                if settings.get("apply_highpass_filter") else None)
    rows: list[dict] = []
    core_start = day_start
    while core_start < day_end:
        core_end = min(core_start + chunk_seconds, day_end)
        read_start = max(day_start, core_start - overlap)
        read_end = min(day_end, core_end + overlap)
        for group in groups:
            stream = read_group_chunk(group, read_start, read_end, highpass)
            if not stream:
                continue
            rows.extend(classify_group(
                model, stream, group, day_start, core_start, core_end, settings, pick_config
            ))
        print(f"[pick-seisbench] {day_text} {core_start} to {core_end}: {len(rows)} picks",
              flush=True)
        core_start = core_end

    if not rows:
        raise RuntimeError(f"SeisBench produced no P/S picks for {day_text}")
    frame = pd.DataFrame(rows)
    frame = frame.sort_values(
        ["phase_time", "station_id", "phase_type", "phase_score"],
        ascending=[True, True, True, False],
    ).drop_duplicates(["station_id", "phase_time", "phase_type"], keep="first")
    frame[PICK_COLUMNS].to_csv(picks_csv, index=False)
    complete.write_text(expected + "\n", encoding="utf-8")
    print(f"[pick-seisbench] complete {day_text}: "
          f"P={(frame.phase_type == 'P').sum()} S={(frame.phase_type == 'S').sum()}", flush=True)


def main() -> int:
    args = parse_args()
    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    settings = config["pick"]["seisbench"]
    os.environ["SEISBENCH_CACHE_ROOT"] = str(settings["cache_dir"])
    os.environ.setdefault("MPLCONFIGDIR", str(Path(settings["cache_dir"]) / "matplotlib"))
    model = load_model(settings)
    for day in utc_days(config["region"]["start_time"], config["region"]["end_time"]):
        process_day(model, day, config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
