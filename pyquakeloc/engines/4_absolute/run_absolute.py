#!/usr/bin/env python3
"""Run configurable absolute location on PyOcto association output."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from locator import (FMMTravelTime, LocatorConfig, ScaledTravelTime,
                     load_station_delays)


def floats(value):
    return [float(x) for x in value.split(",") if x.strip()]


# Dispatch both the main location and sensitivity runs through the same engine.
from hypoinverse_style import make_locator as HypocenterLocator


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine", choices=("hypoinverse_style",), default="hypoinverse_style")
    p.add_argument("--hi-layer-model-file", default=None,
                   help="Explicit homogeneous layer tops: depth_km vp_km_s vs_km_s")
    p.add_argument("--hi-gradient-table-file", default=None, help="Native HYPOINVERSE CRT file")
    p.add_argument("--hi-vp-vs-ratio", type=float, default=1.78)
    p.add_argument("--hi-eigenvalue-cutoff", type=float, default=.012)
    p.add_argument("--hi-damping", type=float, default=.9)
    p.add_argument("--hi-reading-error-s", type=float, default=.15)
    p.add_argument("--hi-error-coefficient", type=float, default=1.)
    p.add_argument("--hi-distance-start", type=int, default=4)
    p.add_argument("--hi-distance-cutoff-km", type=float, default=50.0)
    p.add_argument("--hi-distance-near-factor", type=float, default=1.0)
    p.add_argument("--hi-distance-far-factor", type=float, default=3.0)
    p.add_argument("--hi-residual-start", type=int, default=4)
    p.add_argument("--hi-rms-floor-s", type=float, default=0.16)
    p.add_argument("--hi-residual-near-factor", type=float, default=1.5)
    p.add_argument("--hi-residual-far-factor", type=float, default=3.0)
    p.add_argument("--catalog", required=True)
    p.add_argument("--assignments", required=True)
    p.add_argument("--stations-root", required=True,
                   help="Directory containing <YYYYMMDD>/station.dat")
    p.add_argument("--travel-time", help="Required for FMM backend only")
    p.add_argument("--surface-vp", type=float, help="Required for FMM backend only")
    p.add_argument("--surface-vs", type=float, help="Required for FMM backend only")
    p.add_argument("--workers", type=int, default=1,
                   help="Number of event-location worker processes")
    p.add_argument("--min-real-depth-km", type=float, default=0.0)
    p.add_argument("--max-real-depth-km", type=float,
                   help="Maximum physical depth; defaults to the travel-time table limit")
    p.add_argument("--trial-depths-km", default="",
                   help="Comma-separated real depths; empty uses the association depth")
    p.add_argument("--horizontal-offsets-km", default="0",
                   help="Comma-separated x/y multistart offsets")
    p.add_argument("--sigma-p", type=float, default=0.10)
    p.add_argument("--sigma-s", type=float, default=0.25)
    p.add_argument("--s-downweight-factor", type=float, default=1.5)
    p.add_argument("--max-iterations", type=int, default=20)
    p.add_argument("--multistart-mode", choices=("fixed", "adaptive"), default="adaptive")
    p.add_argument("--depth-quantiles", default="0.1,0.3,0.5,0.7,0.9")
    p.add_argument("--horizontal-d2-factors", default="0.15")
    p.add_argument("--maximum-horizontal-offset-km", type=float, default=3.0)
    p.add_argument("--trigger-gap-deg", type=float, default=120.0)
    p.add_argument("--trigger-condition", type=float, default=1000.0)
    p.add_argument("--trigger-shift-km", type=float, default=3.0)
    p.add_argument("--trigger-rms-s", type=float, default=0.30)
    p.add_argument("--station-jackknife", choices=("off", "auto", "always"), default="auto")
    p.add_argument("--jackknife-minimum-stations", type=int, default=8)
    p.add_argument("--jackknife-maximum-runs", type=int, default=12)
    p.add_argument("--velocity-scale-factors", default="0.97,1.03")
    p.add_argument("--velocity-trigger-horizontal-km", type=float, default=1.0)
    p.add_argument("--velocity-trigger-depth-km", type=float, default=3.0)
    p.add_argument("--station-delays", help="Fixed CSV: station,phase,delay_s[,n_events,mad_s]")
    p.add_argument("--station-delay-version", default="none")
    p.add_argument("--station-delay-min-events", type=int, default=0)
    p.add_argument("--station-delay-max-mad-s", type=float, default=float("inf"))
    p.add_argument("--primary-solution", choices=("joint", "p_only", "s_downweighted"), default="joint")
    p.add_argument("--date", help="Restrict to YYYYMMDD")
    p.add_argument("--event-id", type=int, help="Restrict to merged catalog idx")
    p.add_argument("--output", required=True)
    return p


def read_stations(root, date):
    stations = {}
    with open(Path(root) / str(date) / "station.dat") as f:
        for line in f:
            parts = line.split()
            if len(parts) < 3:
                continue
            elevation = float(parts[3]) if len(parts) >= 4 else 0.0
            stations[parts[0]] = (float(parts[1]), float(parts[2]), elevation)
    return stations


def make_picks(event, assignments, stations):
    time = pd.to_datetime(event.time, utc=True)
    day_start = pd.Timestamp(str(event.date), tz="UTC")
    picks = []
    for row in assignments.itertuples():
        station = ".".join(str(row.station).split(".")[:2])
        if station not in stations:
            continue
        lat, lon, elevation_m = stations[station]
        pick_time = (pd.to_datetime(row.pick_time, utc=True)
                     if pd.notna(getattr(row, "pick_time", None))
                     else pd.Timestamp(str(row.date), tz="UTC") + pd.Timedelta(seconds=float(row.time))
                     if getattr(row, "date", None) is not None
                     else day_start + pd.Timedelta(seconds=float(row.time)))
        obs_tt = (pick_time - time).total_seconds()
        if not (-1.0 < obs_tt < 120.0):
            continue
        picks.append(dict(station=station, phase=str(row.phase).upper(), slat=lat, slon=lon,
                          receiver_elevation_km=elevation_m / 1000.0,
                          obs_tt=obs_tt))
        # Explicit location fields only: ML detection scores are not timing errors.
        for column, target in (("location_weight", "weight"), ("uncertainty_s", "uncertainty_s"),
                               ("weight_code", "weight_code")):
            value = getattr(row, column, None)
            if value is not None and not pd.isna(value):
                picks[-1][target] = float(value)
    return picks


def horizontal_shift_km(a, b):
    dy = (a["latitude"] - b["latitude"]) * 111.19
    dx = (a["longitude"] - b["longitude"]) * 111.19 * np.cos(np.radians(b["latitude"]))
    return float(np.hypot(dx, dy))


def make_locator_config(args, sigma_s):
    return LocatorConfig(
        engine=args.engine,
        hypoinverse_eigenvalue_cutoff=args.hi_eigenvalue_cutoff,
        hypoinverse_damping=args.hi_damping,
        hypoinverse_reading_error_s=args.hi_reading_error_s,
        hypoinverse_error_coefficient=args.hi_error_coefficient,
        hypoinverse_distance_start=args.hi_distance_start,
        hypoinverse_distance_cutoff_km=args.hi_distance_cutoff_km,
        hypoinverse_distance_near_factor=args.hi_distance_near_factor,
        hypoinverse_distance_far_factor=args.hi_distance_far_factor,
        hypoinverse_residual_start=args.hi_residual_start,
        hypoinverse_rms_floor_s=args.hi_rms_floor_s,
        hypoinverse_residual_near_factor=args.hi_residual_near_factor,
        hypoinverse_residual_far_factor=args.hi_residual_far_factor,
        sigma_p=args.sigma_p, sigma_s=sigma_s,
        max_iterations=args.max_iterations,
        min_depth_km=args.min_real_depth_km,
        max_depth_km=args.max_real_depth_km,
        multistart_mode=args.multistart_mode,
        depth_quantiles=tuple(floats(args.depth_quantiles)),
        horizontal_d2_factors=tuple(floats(args.horizontal_d2_factors)),
        maximum_horizontal_offset_km=args.maximum_horizontal_offset_km,
        trigger_gap_deg=args.trigger_gap_deg,
        trigger_condition=args.trigger_condition,
        trigger_shift_km=args.trigger_shift_km,
        trigger_rms_s=args.trigger_rms_s,
    )


def needs_extended_uncertainty(solution, config):
    flags = set(str(solution.get("quality_flags", "")).split(";"))
    return (
        solution["gap_deg"] >= config.trigger_gap_deg
        or solution["condition"] >= config.trigger_condition
        or solution["rms_s"] >= config.trigger_rms_s
        or solution["horizontal_shift_from_initial_km"] >= config.trigger_shift_km
        or bool(flags & {"depth_boundary", "solver_stalled", "max_iterations",
                         "large_gap", "large_shift", "high_rms"})
    )


def station_jackknife(locator, picks, solution, maximum_runs):
    stations = sorted({pick["station"] for pick in picks})
    if len(stations) > maximum_runs:
        # A subset of leave-one-station solutions is a sensitivity sample, not
        # a valid delete-one jackknife. Skip instead of reporting an understated
        # jackknife standard error.
        return {"jackknife_runs": 0, "jackknife_sigma_h_km": np.nan,
                "jackknife_sigma_z_km": np.nan, "jackknife_max_shift_km": np.nan,
                "jackknife_status": "skipped_too_many_stations"}
    values = []
    for station in stations:
        subset = [pick for pick in picks if pick["station"] != station]
        candidate = locator.locate(
            subset, solution["latitude"], solution["longitude"],
            solution["depth_model_km"], solution["origin_correction_s"])
        if candidate and (candidate["converged"] and not set(candidate["quality_flags"].split(";")) &
                {"rank_deficient", "depth_boundary", "ill_conditioned", "insufficient_redundancy"}):
            values.append(candidate)
    if len(values) != len(stations):
        return {"jackknife_runs": len(values), "jackknife_sigma_h_km": np.nan,
                "jackknife_sigma_z_km": np.nan, "jackknife_max_shift_km": np.nan,
                "jackknife_status": "incomplete"}
    if len(values) < 3:
        return {"jackknife_runs": len(values), "jackknife_sigma_h_km": np.nan,
                "jackknife_sigma_z_km": np.nan, "jackknife_max_shift_km": np.nan,
                "jackknife_status": "insufficient_runs"}
    dx = np.asarray([(value["longitude"] - solution["longitude"]) * 111.19
                     * np.cos(np.radians(solution["latitude"])) for value in values])
    dy = np.asarray([(value["latitude"] - solution["latitude"]) * 111.19
                     for value in values])
    dz = np.asarray([value["depth_model_km"] - solution["depth_model_km"]
                     for value in values])
    shifts = np.hypot(dx, dy)
    count = len(values)
    # Delete-one jackknife SE: sqrt((n-1)/n * sum((theta_i - mean(theta))^2)).
    scale = (count - 1) / count
    se_x = float(np.sqrt(scale * np.sum((dx - dx.mean()) ** 2)))
    se_y = float(np.sqrt(scale * np.sum((dy - dy.mean()) ** 2)))
    se_z = float(np.sqrt(scale * np.sum((dz - dz.mean()) ** 2)))
    return {
        "jackknife_runs": len(values),
        "jackknife_sigma_h_km": float(np.hypot(se_x, se_y)),
        "jackknife_sigma_z_km": se_z,
        "jackknife_max_shift_km": float(shifts.max()),
        "jackknife_status": "complete",
    }


def velocity_sensitivity(tt, config, delays, picks, solution, scales):
    values = []
    for scale in scales:
        locator = HypocenterLocator(ScaledTravelTime(tt, scale), config, delays)
        candidate = locator.locate(
            picks, solution["latitude"], solution["longitude"],
            solution["depth_model_km"], solution["origin_correction_s"])
        if candidate:
            horizontal = horizontal_shift_km(candidate, solution)
            values.append((float(scale), horizontal,
                           abs(candidate["depth_model_km"] - solution["depth_model_km"])))
    return {
        "velocity_sensitivity_runs": len(values),
        "velocity_sensitivity_h_km": max((value[1] for value in values), default=np.nan),
        "velocity_sensitivity_z_km": max((value[2] for value in values), default=np.nan),
    }


def make_travel_time(args):
    if args.hi_gradient_table_file:
        if args.hi_layer_model_file or args.engine != "hypoinverse_style":
            raise ValueError("CRT requires hypoinverse_style and no simultaneous layer model")
        from hypoinverse_core import GradientTableTravelTime
        return GradientTableTravelTime(args.hi_gradient_table_file, args.hi_vp_vs_ratio,
                                       max_depth=args.max_real_depth_km)
    if args.hi_layer_model_file:
        if args.engine != "hypoinverse_style":
            raise ValueError("Layer model requires hypoinverse_style engine")
        from hypoinverse_core import HomogeneousLayerTravelTime
        return HomogeneousLayerTravelTime.from_file(
            args.hi_layer_model_file, max_depth=args.max_real_depth_km or 60.)
    if not args.travel_time or args.surface_vp is None or args.surface_vs is None:
        raise ValueError("FMM requires --travel-time, --surface-vp and --surface-vs")
    return FMMTravelTime(args.travel_time, args.surface_vp, args.surface_vs)


def build_context(args, tt=None):
    if tt is None:
        tt = make_travel_time(args)
    delays = load_station_delays(args.station_delays, args.station_delay_min_events,
                                 args.station_delay_max_mad_s)
    return {
        "args": args,
        "tt": tt,
        "delays": delays,
        "offsets": floats(args.horizontal_offsets_km),
        "requested_depths": floats(args.trial_depths_km),
        "configs": {
            "joint": make_locator_config(args, args.sigma_s),
            "p_only": make_locator_config(args, args.sigma_s),
            "s_downweighted": make_locator_config(
                args, args.sigma_s * args.s_downweight_factor),
        },
    }


def locate_event(task, context):
    event, all_picks = task
    args = context["args"]
    all_picks = [dict(p, reference_sigma_s=args.sigma_p if p["phase"] == "P"
                     else args.sigma_s) for p in all_picks]
    tt = context["tt"]
    delays = context["delays"]
    configs = context["configs"]
    if len(all_picks) < 4:
        return None
    input_model_depth = float(event["depth_km"])
    solutions = {}
    for mode, config in configs.items():
        picks = [pick for pick in all_picks if pick["phase"] == "P"] if mode == "p_only" else all_picks
        if len(picks) < 4:
            continue
        solutions[mode], _ = HypocenterLocator(tt, config, delays).locate_adaptive(
            picks, float(event["latitude"]), float(event["longitude"]), input_model_depth,
            context["requested_depths"], context["offsets"])
        if solutions[mode] is None:
            del solutions[mode]
    primary = solutions.get(args.primary_solution)
    if not primary:
        return None
    primary_config = configs[args.primary_solution]
    primary_picks = ([pick for pick in all_picks if pick["phase"] == "P"]
                     if args.primary_solution == "p_only" else all_picks)
    primary.update(velocity_sensitivity(
        tt, primary_config, delays, primary_picks, primary,
        floats(args.velocity_scale_factors)))
    model_sensitive = (
        primary["velocity_sensitivity_h_km"] > args.velocity_trigger_horizontal_km
        or primary["velocity_sensitivity_z_km"] > args.velocity_trigger_depth_km)
    if model_sensitive:
        flags = [flag for flag in str(primary["quality_flags"]).split(";")
                 if flag and flag != "ok"]
        primary["quality_flags"] = ";".join([*flags, "model_sensitive"])
    extended = needs_extended_uncertainty(primary, primary_config) or model_sensitive
    if (args.station_jackknife == "always"
            or (args.station_jackknife == "auto" and extended)):
        if len({pick["station"] for pick in primary_picks}) >= args.jackknife_minimum_stations:
            primary.update(station_jackknife(
                HypocenterLocator(tt, primary_config, delays), primary_picks,
                primary, args.jackknife_maximum_runs))
    primary.setdefault("jackknife_runs", 0)
    primary.setdefault("jackknife_sigma_h_km", np.nan)
    primary.setdefault("jackknife_sigma_z_km", np.nan)
    primary.setdefault("jackknife_max_shift_km", np.nan)
    primary.setdefault("jackknife_status", "not_run")
    output = dict(idx=int(event["idx"]), date=int(event["date"]),
                  input_time=event["time"],
                  time=pd.to_datetime(event["time"], utc=True)
                  + pd.Timedelta(seconds=primary["origin_correction_s"]),
                  latitude=primary["latitude"], longitude=primary["longitude"],
                  depth_km=primary["depth_model_km"],
                  origin_correction_s=primary["origin_correction_s"],
                  solution_type=args.primary_solution,
                  velocity_model=str(Path(args.hi_gradient_table_file or args.hi_layer_model_file or args.travel_time).resolve()),
                  travel_time_backend=getattr(tt, "backend", "fmm"),
                  station_delay_version=args.station_delay_version,
                  station_delay_count=len(delays))
    output.update({key: value for key, value in primary.items() if key not in
                   {"latitude", "longitude", "depth_model_km", "origin_correction_s"}})
    for mode, solution in solutions.items():
        output[f"{mode}_rms_s"] = solution["rms_s"]
        output[f"{mode}_depth_km"] = solution["depth_model_km"]
        output[f"{mode}_shift_from_input_km"] = horizontal_shift_km(
            solution, {"latitude": float(event["latitude"]),
                       "longitude": float(event["longitude"])})
    return output


_WORKER_CONTEXT = None


def initialize_worker(args_dict):
    global _WORKER_CONTEXT
    _WORKER_CONTEXT = build_context(argparse.Namespace(**args_dict))


def locate_event_worker(task):
    return locate_event(task, _WORKER_CONTEXT)


def main():
    args = parser().parse_args()
    if args.workers < 1:
        raise ValueError("workers must be positive")
    catalog = pd.read_csv(args.catalog)
    assignments = pd.read_csv(args.assignments)
    if "date" not in catalog or "date" not in assignments:
        raise ValueError("Merged catalog and assignments must contain a date column")
    if args.date:
        catalog = catalog[catalog.date.astype(str) == args.date]
    if args.event_id is not None:
        catalog = catalog[catalog.idx == args.event_id]
    if catalog.empty:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(columns=list(dict.fromkeys(list(catalog.columns) + [
            "converged", "quality_flags", "rms_s", "n_picks", "n_stations"]))).to_csv(output_path, index=False)
        print(f"No input events -> {output_path}")
        return
    tt = make_travel_time(args)
    if args.max_real_depth_km is None:
        args.max_real_depth_km = tt.max_depth - 0.05
    assignment_groups = {
        (int(date), int(event_idx)): group
        for (date, event_idx), group in assignments.groupby(["date", "event_idx"], sort=False)
    }
    empty_group = assignments.iloc[0:0]
    station_cache, tasks = {}, []
    for event in catalog.itertuples():
        date = int(event.date)
        if date not in station_cache:
            station_cache[date] = read_stations(args.stations_root, date)
        group = assignment_groups.get((date, int(event.idx)), empty_group)
        all_picks = make_picks(event, group, station_cache[date])
        tasks.append((event._asdict(), all_picks))
    if args.workers == 1 or len(tasks) <= 1:
        context = build_context(args, tt)
        results = [locate_event(task, context) for task in tasks]
    else:
        with ProcessPoolExecutor(
                max_workers=min(args.workers, len(tasks)),
                initializer=initialize_worker, initargs=(vars(args),)) as executor:
            results = list(executor.map(locate_event_worker, tasks, chunksize=1))
    rows = [result for result in results if result is not None]
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        if output_path.exists():
            output_path.unlink()
        raise RuntimeError(f"No events could be located from {len(catalog)} input events")
    pd.DataFrame(rows).to_csv(output_path, index=False)
    print(f"Located {len(rows)}/{len(catalog)} events with {args.workers} worker(s) -> {output_path}")


if __name__ == "__main__":
    main()
