#!/usr/bin/env python3
"""Run configured hypoDD or SPIDER relocation."""

from __future__ import annotations

import argparse
import os
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import yaml


def run(command, root, env):
    print("[relocate]", " ".join(map(str, command)))
    subprocess.run(command, cwd=root, env=env, check=True)


def write_run_input(template: Path, destination: Path, input_dir: Path, data_dir: Path, output_dir: Path):
    lines = template.read_text(encoding="utf-8").splitlines()
    replacements = {"* Input File Folder": str(input_dir), "* Data File Folder": str(data_dir),
                    "* Output Folder": str(output_dir)}
    for marker, value in replacements.items():
        index = lines.index(marker)
        lines[index + 1] = value
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _next_data_line(lines: list[str], marker: str) -> int:
    start = next(i for i, line in enumerate(lines) if line.strip() == marker)
    for index in range(start + 1, len(lines)):
        value = lines[index].strip()
        if value and not value.startswith("*"):
            return index
    raise ValueError(f"No data line after {marker}")


def recover_velocity_layers(path: Path) -> tuple[list[float], list[float], float]:
    """Recover a compact 1-D model from the vertical column of a PyOcto FMM table."""
    with path.open("rb") as handle:
        nx, nz, delta = struct.unpack("iid", handle.read(16))
        count = nx * nz
        tp = np.fromfile(handle, np.float64, count=count).reshape(nx, nz)
        ts = np.fromfile(handle, np.float64, count=count).reshape(nx, nz)
    if tp.size != count or ts.size != count:
        raise ValueError(f"Incomplete travel-time table: {path}")
    dtp, dts = np.diff(tp[0]), np.diff(ts[0])
    vp = np.divide(delta, dtp, out=np.full_like(dtp, np.nan), where=dtp > 0)
    vs = np.divide(delta, dts, out=np.full_like(dts, np.nan), where=dts > 0)
    valid_ratio = vp / vs
    ratio = float(np.nanmedian(valid_ratio[np.isfinite(valid_ratio)]))
    depths, velocities = [], []
    previous = None
    for index in range(0, len(vp), max(1, int(round(1.0 / delta)))):
        value = float(np.nanmedian(vp[index:index + max(1, int(round(1.0 / delta)))]))
        if not np.isfinite(value):
            continue
        if previous is None or abs(value - previous) >= 0.05:
            depths.append(round(index * delta, 3))
            velocities.append(round(value, 4))
            previous = value
    if not depths:
        raise ValueError(f"Could not recover a velocity profile from {path}")
    return depths, velocities, ratio


def write_ph2dt_input(template: Path, destination: Path, params: dict) -> None:
    """Inject ph2dt neighbour/pairing control into the bundled ph2dt.inp template."""
    lines = template.read_text(encoding="utf-8").splitlines()
    index = _next_data_line(lines, "*MINWGHT MAXDIST MAXSEPE MINSEPS MAXNGH MINLNK MINOBS MAXOBS")
    fields = [
        f'{float(params["min_weight"]):g}',
        f'{float(params["max_distance_km"]):g}',
        f'{float(params["max_event_separation_km"]):g}',
        f'{float(params["max_station_separation_km"]):g}',
        str(int(params["max_neighbors"])),
        str(int(params["min_links"])),
        str(int(params["min_observations_per_pair"])),
        str(int(params["max_observations_per_pair"])),
    ]
    lines[index] = "   " + "    ".join(fields)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_hypodd_input(template: Path, destination: Path, *, use_cc: bool,
                       velocity_table: Path, damping_scale: float,
                       dist_km: float, obscc: int, obsct: int,
                       solution: dict, weighting: list) -> None:
    lines = template.read_text(encoding="utf-8").splitlines()
    lines[_next_data_line(lines, "* IDAT   IPHA   DIST")] = (
        f"    {3 if use_cc else 2}     3     {float(dist_km):g}")
    lines[_next_data_line(lines, "* OBSCC  OBSCT")] = f"    {int(obscc)}   {int(obsct)}"
    depths, velocities, ratio = recover_velocity_layers(velocity_table)
    lines[_next_data_line(lines, "* NLAY  RATIO")] = f"   {len(depths)}  {ratio:.5f}"
    lines[_next_data_line(lines, "* TOP")] = " " + " ".join(map(str, depths))
    lines[_next_data_line(lines, "* VEL")] = " " + " ".join(map(str, velocities))
    if damping_scale <= 0:
        raise ValueError("relocate.hypodd.damping_scale must be positive")
    # Solution control (NSET is derived from the number of weighting sets).
    nset = len(weighting)
    if nset < 1:
        raise ValueError("relocate.hypodd.weighting needs at least one iteration set")
    lines[_next_data_line(lines, "*  ISTART  ISOLV  NSET")] = (
        f"    {int(solution['istart'])}        {int(solution['isolv'])}      {nset}")
    # Replace the whole weighting/re-weighting table; damping_scale multiplies the DAMP column.
    header = next(i for i, line in enumerate(lines) if "NITER WTCCP" in line)
    start = header + 1
    end = start
    while end < len(lines) and lines[end].strip() and not lines[end].strip().startswith("*"):
        end += 1
    rows = []
    for row in weighting:
        if len(row) != 10:
            raise ValueError(
                "each relocate.hypodd.weighting row needs 10 values "
                "[niter, wtccp, wtccs, wrcc, wdcc, wtctp, wtcts, wrct, wdct, damp]")
        fields = [str(int(row[0]))] + [f"{float(value):g}" for value in row[1:-1]]
        fields.append(f"{float(row[-1]) * damping_scale:g}")
        rows.append("   " + " ".join(fields))
    lines[start:end] = rows
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    config_path = Path(args.config).resolve()
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    root = Path(config["project"]["root"])
    stage = config["relocate"]
    package = root / "engines/5_relocate"
    work = Path(stage["work_dir"])
    data_dir, input_dir, output_dir = work / "datas", work / "inputs", work / "outputs"
    data_dir.mkdir(parents=True, exist_ok=True)
    input_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    for stale in (data_dir / "dte.cc", output_dir / "EDD/tradouts/hypoDD.reloc"):
        if stale.exists():
            stale.unlink()
    env = os.environ.copy()
    env["SEISLOC_CONFIG"] = str(config_path)
    env["SEISLOC_ROOT"] = str(root)
    env["SEISLOC_WAVEFORM_DIR"] = stage["waveform_dir"]
    initial_catalog = (config["absolute"]["output_file"]
                       if config["absolute"]["enabled"] else stage["catalog_input"])
    env["SEISLOC_ASSOC_CATALOG"] = initial_catalog
    env["SEISLOC_ASSOC_ASSIGNMENTS"] = stage["assignments_input"]
    env["SEISLOC_RELOCATE_DIR"] = str(work)
    env["SEISLOC_OFFICIAL_CATALOG"] = stage.get("official_catalog_file") or ""
    env["SEISLOC_PYTHON"] = config["runtime"]["python"]
    run_input = work / "run_relocate.inp"
    hypodd = stage["hypodd"]
    write_ph2dt_input(Path(hypodd["ph2dt_input"]), input_dir / "ph2dt.inp", hypodd["ph2dt"])
    velocity_source = Path(config["velocity_model"].get("source_profile_file")
                           or config["velocity_model"]["travel_time_file"])
    write_hypodd_input(Path(hypodd["relocation_input"]), input_dir / "hypoDD.inp",
                       use_cc=bool(stage["cross_correlation"]["enabled"]),
                       velocity_table=velocity_source,
                       damping_scale=float(hypodd["damping_scale"]),
                       dist_km=float(hypodd["cluster_centroid_distance_km"]),
                       obscc=int(hypodd["min_obs_cc_per_pair"]),
                       obsct=int(hypodd["min_obs_ct_per_pair"]),
                       solution=hypodd["solution"], weighting=hypodd["weighting"])
    write_run_input(Path(hypodd["run_input_template"]), run_input, input_dir, data_dir, output_dir)
    python = config["runtime"]["python"]
    run([python, package / "dd/prepare_inputs.py"], root, env)
    run([python, package / "run.py", run_input, "1", "0"], package, env)
    if stage["cross_correlation"]["enabled"]:
        run([python, package / "run_cc_new_assoc.py"], root, env)
    run([python, package / "run.py", run_input, "0", "1"], package, env)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
