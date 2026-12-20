#!/usr/bin/env python3
"""Download daily waveform data and write PhaseNet-ready SAC files."""

from __future__ import annotations

import argparse
import sys
import json
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from obspy import UTCDateTime
from obspy.clients.fdsn import Client
from obspy.clients.fdsn.header import URL_MAPPINGS

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from pyquakeloc.runtime import load_resolved
from pyquakeloc.contracts import atomic_json, digest_file
from pyquakeloc.progress import emit

URL_MAPPINGS.setdefault("NCEDC", "https://service.ncedc.org")
URL_MAPPINGS.setdefault("SCEDC", "https://service.scedc.caltech.edu")


def iso_time(value: str) -> UTCDateTime:
    return UTCDateTime(value)


def write_sac(stream, inventory, day: UTCDateTime, output_dir: Path,
              minimum_length: float = 0.0, reject_gaps: bool = False) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    written = 0
    day_end = day + 86400
    coverage = {}
    for trace_id in {trace.id for trace in stream}:
        intervals = sorted(
            (max(trace.stats.starttime, day), min(trace.stats.endtime, day_end))
            for trace in stream if trace.id == trace_id
            and trace.stats.endtime >= day and trace.stats.starttime <= day_end
        )
        merged_intervals = []
        for start, end in intervals:
            if not merged_intervals or start > merged_intervals[-1][1]:
                merged_intervals.append([start, end])
            else:
                merged_intervals[-1][1] = max(merged_intervals[-1][1], end)
        coverage[trace_id] = sum(max(0.0, end - start) for start, end in merged_intervals) / 86400.0
    gaps = {}
    for gap in stream.get_gaps():
        if float(gap[6]) > 0:
            key = ".".join(gap[:4])
            gaps.setdefault(key, []).append([str(gap[4]), str(gap[5])])
    if reject_gaps:
        gapped_ids = {f"{gap[0]}.{gap[1]}.{gap[2]}.{gap[3]}"
                      for gap in stream.get_gaps() if float(gap[6]) > 0}
        stream = stream.__class__([trace for trace in stream if trace.id not in gapped_ids])
    # A SAC trace cannot represent gaps. Zero filling is explicit and avoids
    # creating artificial ramp signals across long outages.
    stream.merge(method=1, fill_value=0)
    for trace in stream:
        if np.ma.is_masked(trace.data):
            trace.data = trace.data.filled(0)
        trace.trim(day, day + 86400, pad=False)
        if not trace.stats.npts:
            continue
        covered = coverage.get(trace.id, 0.0)
        if covered < minimum_length:
            continue
        try:
            coordinates = inventory.get_coordinates(trace.id, trace.stats.starttime)
            trace.stats.sac = {
                "stla": coordinates["latitude"], "stlo": coordinates["longitude"],
                "stel": coordinates.get("elevation", 0.0), "stdp": coordinates.get("local_depth", 0.0),
                "o": 0.0,
            }
        except Exception as exc:
            raise ValueError(f"Station coordinates unavailable for {trace.id}: {exc}") from exc
        date = day.strftime("%Y%m%d")
        filename = output_dir / f"{date}.{trace.id}.sac"
        temporary = filename.with_suffix(".sac.tmp")
        trace.write(str(temporary), format="SAC")
        temporary.replace(filename)
        atomic_json(filename.with_suffix(".gaps.json"), {
            "trace_id": trace.id, "coverage_fraction": covered,
            "gaps_utc": gaps.get(trace.id, []),
            "start_time": str(trace.stats.starttime), "end_time": str(trace.stats.endtime)})
        written += 1
    return written


def download_station(client, inventory, network, station, channels, locations, day, output_dir,
                     minimum_length, reject_gaps, retries=2):
    errors = []
    for attempt in range(retries + 1):
        try:
            stream = client.get_waveforms(
                network=network, station=station, location=locations, channel=channels,
                starttime=day, endtime=day + 86400, attach_response=False)
            # Publish a station only after all its channels have been written.
            # A late coordinate/write error must not leak partial files into a
            # subsequent retry or into the completed daily manifest.
            with tempfile.TemporaryDirectory(prefix=f".{network}-{station}-", dir=output_dir) as temporary:
                staging = Path(temporary)
                count = write_sac(stream, inventory, day, staging, minimum_length, reject_gaps)
                for path in staging.iterdir():
                    path.replace(output_dir / path.name)
            return f"{network}.{station}", count, errors
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")
            if attempt < retries:
                time.sleep(min(2 ** attempt, 8))
    return f"{network}.{station}", 0, errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    config = load_resolved(args.config)
    stage, region = config["download"], config["region"]
    if stage.get('reuse_existing', False):
        from pyquakeloc.contracts import dates, waveform_files
        for date in dates(config):
            manifest = Path(stage['output_dir']) / date / 'download_manifest.json'
            if not manifest.is_file():
                raise ValueError(f'reuse_existing requires a download manifest: {manifest}')
        files = list(waveform_files(config))
        if not files:
            raise ValueError('No verified waveforms to reuse')
        print(f'Reused {len(files)} SHA256-verified waveforms; no network request')
        return 0
    emit("Connecting to FDSN service", detail=stage["provider"])
    client = Client(stage["provider"])
    start, end = iso_time(region["start_time"]), iso_time(region["end_time"])
    networks = ",".join(stage["networks"])
    channels = ",".join(stage["channels"])
    locations = "*" if "*" in stage["location_codes"] else ",".join(
        code if code else "--" for code in stage["location_codes"]
    )
    center = region["center"]
    emit("Querying station availability")
    inventory = client.get_stations(
        network=networks, station="*", channel=channels, location=locations,
        latitude=center["latitude"], longitude=center["longitude"],
        maxradius=region.get("station_radius_km", region["search_radius_km"]) / 111.19,
        starttime=start, endtime=end, level="channel",
    )
    stations = sorted({(network.code, station.code)
                       for network in inventory for station in network})
    output_root = Path(stage["output_dir"])
    restrictions = stage["restrictions"]
    output_root.mkdir(parents=True, exist_ok=True)
    day = start
    total_days = int((end - start) / 86400)
    day_index = 0
    while day < end:
        date_dir = output_root / day.strftime("%Y%m%d")
        date_dir.mkdir(parents=True, exist_ok=True)
        print(f"[{day.strftime('%Y%m%d')}] {len(stations)} stations", flush=True)
        # Stage new files separately. The manifest selects this attempt's files;
        # files from earlier configurations are retained but never selected.
        with tempfile.TemporaryDirectory(prefix=".download-", dir=output_root) as temporary:
            staging = Path(temporary)
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                futures = [pool.submit(download_station, client, inventory, net, sta, channels,
                                       locations, day, staging,
                                       float(restrictions["minimum_length"]),
                                       bool(restrictions["reject_channels_with_gaps"]),
                                       int(stage.get("retries", 2))) for net, sta in stations]
                results = []
                total = total_days * len(stations)
                emit('Download station-days', day_index * len(stations), total, day.strftime('%Y%m%d'))
                for future in as_completed(futures):
                    result = future.result()
                    results.append(result)
                    station, count, errors = result
                    detail = f'{day.strftime("%Y%m%d")} {station}: {count} SAC files'
                    if not count:
                        detail += '; no waveform saved'
                    emit('Download station-days', day_index * len(stations) + len(results), total, detail)
            successful = sum(count > 0 for _, count, _ in results)
            fraction = successful / len(stations) if stations else 0.0
            emit("Publishing waveform files", detail=day.strftime("%Y%m%d"))
            files = {path.name: digest_file(path) for path in sorted(staging.glob("*.sac"))}
            status = ("complete" if files and fraction >= float(
                stage.get("minimum_station_success_fraction", 0.8)) else "incomplete")
            # Invalidate the previous manifest before publishing individual files.
            manifest_path = date_dir / "download_manifest.json"
            atomic_json(manifest_path, {"status": "publishing", "files": {}})
            for path in staging.iterdir():
                path.replace(date_dir / path.name)
            manifest = {
                "status": status, "date": day.strftime("%Y%m%d"),
                "config_sha256": config.get("_meta", {}).get("sha256"),
                "download_settings": stage, "files": files,
                "gap_metadata": {path.name: digest_file(path) for path in date_dir.glob("*.gaps.json")
                                 if path.name.removesuffix(".gaps.json") + ".sac" in files},
                "requested_stations": len(stations), "successful_stations": successful,
                "station_success_fraction": fraction,
                "stations": [{"station": station, "written": count, "attempt_errors": errors}
                             for station, count, errors in sorted(results)]}
            atomic_json(manifest_path, manifest)
        print(f"  wrote {len(files)} SAC files; station success={fraction:.1%} -> {date_dir}", flush=True)
        if status != "complete":
            raise RuntimeError(f"Download coverage below threshold; see {manifest_path}")
        day_index += 1
        day += 86400
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
