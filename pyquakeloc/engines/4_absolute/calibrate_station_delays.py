#!/usr/bin/env python3
"""Estimate fixed station-phase delays from an independent reference catalog."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from locator import FMMTravelTime


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference", required=True)
    p.add_argument("--catalog", required=True)
    p.add_argument("--assignments", required=True)
    p.add_argument("--stations-root", required=True)
    p.add_argument("--travel-time", required=True)
    p.add_argument("--surface-vp", type=float, required=True)
    p.add_argument("--surface-vs", type=float, required=True)
    p.add_argument("--match-window-s", type=float, default=3.0)
    p.add_argument("--minimum-events", type=int, default=5)
    p.add_argument("--maximum-mad-s", type=float, default=0.3)
    p.add_argument("--output", required=True)
    return p


def match_events(reference: pd.DataFrame, catalog: pd.DataFrame, window: float):
    candidates = []
    for reference_index, reference_time in reference["time"].items():
        differences = (catalog["time"] - reference_time).abs().dt.total_seconds()
        for catalog_index, difference in differences[differences <= window].items():
            candidates.append((float(difference), reference_index, catalog_index))
    used_reference, used_catalog, matches = set(), set(), []
    for difference, reference_index, catalog_index in sorted(candidates):
        if reference_index in used_reference or catalog_index in used_catalog:
            continue
        used_reference.add(reference_index)
        used_catalog.add(catalog_index)
        matches.append((reference_index, catalog_index, difference))
    return matches


def read_stations(root: Path, date: int):
    stations = {}
    with open(root / str(date) / "station.dat") as handle:
        for line in handle:
            parts = line.split()
            if len(parts) >= 3:
                elevation_m = float(parts[3]) if len(parts) >= 4 else 0.0
                stations[parts[0]] = (float(parts[1]), float(parts[2]), elevation_m)
    return stations


def main() -> None:
    args = parser().parse_args()
    reference = pd.read_csv(args.reference)
    catalog = pd.read_csv(args.catalog)
    assignments = pd.read_csv(args.assignments)
    reference["time"] = pd.to_datetime(reference["time"], utc=True)
    catalog["time"] = pd.to_datetime(catalog["time"], utc=True)
    depth_column = "depth_km" if "depth_km" in reference else "depth"
    matches = match_events(reference, catalog, args.match_window_s)
    travel_time = FMMTravelTime(args.travel_time, args.surface_vp, args.surface_vs)
    station_root = Path(args.stations_root)
    station_cache, rows = {}, []

    for reference_index, catalog_index, _ in matches:
        event = reference.loc[reference_index]
        associated = catalog.loc[catalog_index]
        date = int(associated["date"])
        if date not in station_cache:
            station_cache[date] = read_stations(station_root, date)
        stations = station_cache[date]
        event_seconds = (event.time.hour * 3600 + event.time.minute * 60
                         + event.time.second + event.time.microsecond / 1e6)
        picks = assignments[(assignments.event_idx == associated["idx"])
                            & (assignments.date == date)]
        for pick in picks.itertuples():
            station = ".".join(str(pick.station).split(".")[:2])
            if station not in stations:
                continue
            station_lat, station_lon, elevation_m = stations[station]
            dy = (station_lat - event.latitude) * 111.19
            dx = ((station_lon - event.longitude) * 111.19
                  * np.cos(np.radians(event.latitude)))
            distance = float(np.hypot(dx, dy))
            receiver_elevation = elevation_m / 1000.0
            predicted = travel_time.time(
                float(event[depth_column]),
                distance, str(pick.phase), receiver_elevation,
            )
            rows.append({
                "event_idx": int(associated["idx"]),
                "station": station,
                "phase": str(pick.phase).upper(),
                "residual_s": float(pick.time) - event_seconds - predicted,
            })

    residuals = pd.DataFrame(rows)
    delays = residuals.groupby(["station", "phase"]).agg(
        delay_s=("residual_s", "median"),
        n_events=("event_idx", "nunique"),
        mad_s=("residual_s", lambda values: 1.4826 * np.median(
            np.abs(values - np.median(values)))),
    ).reset_index()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    delays.to_csv(output, index=False)
    eligible = delays[(delays.n_events >= args.minimum_events)
                      & (delays.mad_s <= args.maximum_mad_s)]
    print(f"Matched {len(matches)}/{len(reference)} reference events")
    print(f"Wrote {len(delays)} delays; {len(eligible)} pass reliability filters -> {output}")


if __name__ == "__main__":
    main()
