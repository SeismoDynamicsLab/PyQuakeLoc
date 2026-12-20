#!/usr/bin/env python3
"""GaMMA daily association with pyquakeloc-compatible outputs."""

from __future__ import annotations

import argparse
import importlib.util
import logging
import os
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import yaml
from pyproj import Proj

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from pick_utils import deduplicate_physical_station_picks

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
ROOT = Path(os.environ.get("SEISLOC_ROOT", Path(__file__).resolve().parents[2]))


def load_pyocto_helpers():
    path = Path(__file__).with_name("asso.py")
    spec = importlib.util.spec_from_file_location("pyquakeloc_association_helpers", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_config() -> dict:
    path = os.environ.get("SEISLOC_CONFIG")
    if not path:
        raise RuntimeError("SEISLOC_CONFIG is required")
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def load_picks(path: Path, minimum_score: float, day_start: pd.Timestamp) -> pd.DataFrame:
    raw = pd.read_csv(path)
    scores = pd.to_numeric(raw.get("phase_score", 1.0), errors="coerce").fillna(0.0)
    timestamps = pd.to_datetime(raw["phase_time"], utc=True, errors="coerce")
    phases = raw["phase_type"].astype(str).str.upper().str.strip()
    keep = timestamps.notna() & phases.isin(["P", "S"]) & (scores >= minimum_score)
    raw = raw.loc[keep].copy().reset_index(drop=True)
    config = read_config()
    if config["associate"].get("deduplicate_physical_station_picks", True):
        raw = deduplicate_physical_station_picks(
            raw, station_column="station_id", phase_column="phase_type",
            time_column="phase_time", score_column="phase_score",
            tolerance_s=float(config["associate"].get("duplicate_pick_tolerance_s", 0.3)))
        scores = pd.to_numeric(raw.get("phase_score", 1.0), errors="coerce").fillna(0.0)
        timestamps = pd.to_datetime(raw["phase_time"], utc=True, errors="coerce")
        phases = raw["phase_type"].astype(str).str.upper().str.strip()
    else:
        timestamps = timestamps.loc[keep].reset_index(drop=True)
        phases = phases.loc[keep].reset_index(drop=True)
        scores = scores.loc[keep].reset_index(drop=True)
    amplitude = (pd.to_numeric(raw["phase_amplitude"], errors="coerce").fillna(0.0)
                 if "phase_amplitude" in raw else pd.Series(0.0, index=raw.index))
    result = pd.DataFrame({
        "id": raw["station_id"].astype(str).str.strip(),
        "timestamp": timestamps,
        "type": phases,
        "prob": scores,
        "amp": amplitude,
    })
    result["time"] = (result["timestamp"] - day_start).dt.total_seconds()
    result = result[(result["time"] >= 0) & (result["time"] < 86400)].reset_index(drop=True)
    if result.empty:
        raise RuntimeError(f"No usable picks in {path}")
    return result


def station_table(config: dict, date: str, helpers) -> pd.DataFrame:
    stage, download = config["associate"], config["download"]
    source = stage["station_source"]
    kwargs = {
        "sac": {"sac_dir": Path(download["output_dir"]) / date},
        "stationdat": {"dat_file": stage["station_file"], "bands": stage["station_bands"]},
        "json": {"station_dir": stage["station_json_dir"]},
        "fdsn": {
            "network": ",".join(download["networks"]),
            "start_time": f"{date[:4]}-{date[4:6]}-{date[6:]}",
            "channel": ",".join(download["channels"]),
            "provider": download["provider"],
        },
    }
    return helpers.load_stations(source, **kwargs[source])


def gamma_config(config: dict, projection: Proj) -> dict:
    region, stage = config["region"], config["associate"]
    settings = stage["gamma"]
    lat, lon = region["center"]["latitude"], region["center"]["longitude"]
    radius = float(region["search_radius_km"])
    dlat = radius / 111.19
    dlon = radius / (111.19 * max(np.cos(np.radians(lat)), 0.01))
    xlim = projection([lon - dlon, lon + dlon], [lat, lat])[0]
    ylim = projection([lon, lon], [lat - dlat, lat + dlat])[1]
    depth = settings["depth_range_km"]
    result = {
        "center": [lon, lat], "xlim_degree": [lon - dlon, lon + dlon],
        "ylim_degree": [lat - dlat, lat + dlat], "x(km)": xlim, "y(km)": ylim,
        "z(km)": tuple(depth), "vel": {"p": settings["vp_km_s"], "s": settings["vs_km_s"]},
        "method": settings["method"], "use_dbscan": settings["use_dbscan"],
        "dbscan_eps": settings["dbscan_eps_s"],
        "dbscan_min_samples": settings["dbscan_min_samples"],
        "oversample_factor": settings["oversample_factor"],
        "initial_points": settings["initial_points"],
        "min_picks_per_eq": settings["minimum_picks"],
        "min_p_picks_per_eq": settings["minimum_p_picks"],
        "min_s_picks_per_eq": settings["minimum_s_picks"],
        "use_amplitude": settings["use_amplitude"],
        "dims": ["x(km)", "y(km)", "z(km)"],
        "max_sigma11": settings["max_sigma_time_s"],
        "max_sigma22": settings["max_sigma_amplitude"],
        "covariance_prior": settings["covariance_prior"], "ncpu": settings["ncpu"],
        "bfgs_bounds": ((min(xlim) - 1, max(xlim) + 1),
                        (min(ylim) - 1, max(ylim) + 1),
                        (depth[0], depth[1] + 1), (None, None)),
    }
    if settings["velocity_model"] == "eikonal":
        model = settings["eikonal"]
        result["eikonal"] = {
            "vel": {"z": model["z_km"], "p": model["p_km_s"], "s": model["s_km_s"]},
            "h": model["grid_spacing_km"],
            "xlim": [min(xlim), max(xlim)], "ylim": [min(ylim), max(ylim)],
            "zlim": list(depth),
        }
    return result


def project_points(projection: Proj, x, y, *, inverse: bool = False) -> np.ndarray:
    """Project one or many points without PyProj's deprecated size-one coercion."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if x.size == 1:
        first, second = projection(float(x[0]), float(y[0]), inverse=inverse)
        return np.asarray([[first, second]], dtype=float)
    first, second = projection(x, y, inverse=inverse)
    return np.column_stack((first, second))


def process_date(date: str) -> None:
    from gamma.utils import association
    config = read_config()
    stage = config["associate"]
    helpers = load_pyocto_helpers()
    out = Path(stage["output_dir"]) / date
    out.mkdir(parents=True, exist_ok=True)
    for name in ("catalog_gamma.csv", "assignments_gamma.csv", "station.dat"):
        path = out / name
        if path.exists():
            path.unlink()
    day_start = pd.Timestamp(date, tz="UTC")
    picks = load_picks(Path(stage["picks_dir"]) / date / "picks.csv",
                       float(stage["gamma"]["minimum_pick_score"]), day_start)
    stations = station_table(config, date, helpers)
    matched = set(stations["id"]) & set(picks["id"])
    if not matched:
        raise RuntimeError("GaMMA stations and picks have no matching station IDs")
    stations = stations[stations["id"].isin(matched)].drop_duplicates("id").copy()
    picks = picks[picks["id"].isin(matched)].reset_index(drop=True)
    helpers.export_stations_to_dat(stations, out / "station.dat", with_elevation=True)
    center = config["region"]["center"]
    projection = Proj(f"+proj=aeqd +lon_0={center['longitude']} +lat_0={center['latitude']} +units=km")
    stations[["x(km)", "y(km)"]] = project_points(
        projection, stations["longitude"].to_numpy(), stations["latitude"].to_numpy())
    stations["z(km)"] = -stations["elevation"].fillna(0).to_numpy() / 1000.0
    settings = gamma_config(config, projection)
    catalogs, links = association(picks[["id", "timestamp", "type", "prob", "amp"]],
                                  stations[["id", "x(km)", "y(km)", "z(km)"]],
                                  settings, method=settings["method"])
    events = pd.DataFrame(catalogs)
    if events.empty:
        raise RuntimeError(f"GaMMA detected no events for {date}")
    if "event_index" not in events:
        events["event_index"] = events.index
    if "sigma_time" in events:
        events = events[events["sigma_time"] <= settings["max_sigma11"]].copy()
    links = pd.DataFrame(links, columns=["pick_idx", "event_index", "gamma_score"])
    valid_ids = set(events["event_index"].astype(int))
    links = links[links["event_index"].astype(int).isin(valid_ids)].copy()
    linked_picks = links.join(picks[["id", "type"]], on="pick_idx")
    linked_picks["physical_station"] = linked_picks["id"].map(
        lambda value: ".".join(str(value).split(".")[:2]))
    grouped = linked_picks.groupby("event_index")
    quality = pd.DataFrame({
        "total": grouped.size(),
        "p": grouped["type"].apply(lambda values: int((values == "P").sum())),
        "s": grouped["type"].apply(lambda values: int((values == "S").sum())),
        "stations": grouped["physical_station"].nunique(),
    })
    gamma_stage = config["associate"]["gamma"]
    quality_ids = set(quality[
        (quality["total"] >= gamma_stage["minimum_picks"])
        & (quality["p"] >= gamma_stage["minimum_p_picks"])
        & (quality["s"] >= gamma_stage["minimum_s_picks"])
        & (quality["stations"] >= gamma_stage["minimum_stations"])
    ].index.astype(int))
    events = events[events["event_index"].astype(int).isin(quality_ids)].copy()
    links = links[links["event_index"].astype(int).isin(quality_ids)].copy()
    if events.empty:
        raise RuntimeError(f"GaMMA events for {date} did not pass configured phase/station thresholds")
    id_map = {old: new for new, old in enumerate(events["event_index"].astype(int))}
    events["idx"] = events["event_index"].astype(int).map(id_map)
    events[["longitude", "latitude"]] = project_points(
        projection, events["x(km)"].to_numpy(), events["y(km)"].to_numpy(), inverse=True)
    events["depth_km"] = events["z(km)"]
    events["time"] = pd.to_datetime(events["time"], utc=True)
    if "num_picks" in events:
        events["picks"] = events["num_picks"]
    else:
        counts = links.groupby("event_index").size().to_dict()
        events["picks"] = events["event_index"].astype(int).map(counts).fillna(0).astype(int)
    events["x"], events["y"], events["z"] = events["x(km)"], events["y(km)"], events["z(km)"]
    events[["idx", "time", "latitude", "longitude", "depth_km", "x", "y", "z", "picks"]].to_csv(
        out / "catalog_gamma.csv", index=False)
    links["event_idx"] = links["event_index"].astype(int).map(id_map)
    links = links.join(picks[["id", "type", "time"]], on="pick_idx")
    links["residual"] = np.nan
    links.rename(columns={"id": "station", "type": "phase"}, inplace=True)
    links[["event_idx", "pick_idx", "residual", "station", "phase", "time", "gamma_score"]].to_csv(
        out / "assignments_gamma.csv", index=False)
    logging.info("GaMMA %s: %d events, %d assignments", date, len(events), len(links))


def merge_days() -> None:
    config = read_config()
    out = Path(config["associate"]["output_dir"])
    expected = os.environ.get("SEISLOC_EXPECTED_DATES", "").split(",")
    catalogs, assignments = [], []
    for date in filter(None, expected):
        cat_path, ass_path = out / date / "catalog_gamma.csv", out / date / "assignments_gamma.csv"
        if not cat_path.is_file():
            continue
        cat, ass = pd.read_csv(cat_path), pd.read_csv(ass_path)
        cat["date"], ass["date"] = date, date
        catalogs.append(cat); assignments.append(ass)
    if not catalogs:
        raise RuntimeError("No GaMMA daily catalogs found for configured dates")
    cat = pd.concat(catalogs, ignore_index=True).sort_values("time").reset_index(drop=True)
    mapping = {(row.date, int(row.idx)): new for new, row in cat.iterrows()}
    cat["idx"] = cat.index
    ass = pd.concat(assignments, ignore_index=True)
    ass["event_idx"] = [mapping.get((str(d), int(i)), -1) for d, i in zip(ass.date, ass.event_idx)]
    ass = ass[ass.event_idx >= 0].reset_index(drop=True)
    cat.to_csv(out / "catalog_merged.csv", index=False)
    ass.to_csv(out / "assignments_merged.csv", index=False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("date", nargs="?")
    parser.add_argument("--merge", action="store_true")
    args = parser.parse_args()
    if args.date:
        process_date(args.date)
    if args.merge:
        merge_days()
    if not args.date and not args.merge:
        parser.error("provide YYYYMMDD or --merge")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
