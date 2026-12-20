#!/usr/bin/env python3
"""Build a PyOcto 1-D travel-time table from a pyquakeloc model manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct

import numpy as np
import pandas as pd
import yaml
from pyocto.associator import VelocityModel1D


FORMAT = "pyquakeloc.velocity_model.1d"
FORMAT_VERSION = 1


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_manifest(path: Path) -> dict:
    manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("Velocity model manifest must be a mapping")
    if manifest.get("format") != FORMAT or manifest.get("version") != FORMAT_VERSION:
        raise ValueError(f"Expected {FORMAT} version {FORMAT_VERSION}")

    coordinates = manifest.get("coordinates", {})
    expected = {
        "depth_reference": "mean_sea_level",
        "positive_direction": "down",
        "depth_unit": "km",
        "velocity_unit": "km/s",
    }
    for key, value in expected.items():
        if coordinates.get(key) != value:
            raise ValueError(f"coordinates.{key} must be {value!r}")
    nodes = manifest.get("p_velocity_nodes")
    if not isinstance(nodes, list) or len(nodes) < 2:
        raise ValueError("p_velocity_nodes must contain at least two nodes")
    depths = np.asarray([node["depth_km"] for node in nodes], dtype=float)
    vp = np.asarray([node["vp_km_s"] for node in nodes], dtype=float)
    if depths[0] != 0 or not np.all(np.diff(depths) > 0) or not np.all(vp > 0):
        raise ValueError("P nodes must start at 0 km and have increasing depths and positive Vp")

    s_wave = manifest.get("s_wave", {})
    representation = s_wave.get("representation")
    if representation == "velocity_nodes":
        vs = np.asarray([node["vs_km_s"] for node in nodes], dtype=float)
        if not np.all((vs > 0) & (vs < vp)):
            raise ValueError("Each Vs must be positive and smaller than Vp")
    elif representation == "affine_p_travel_time":
        scale = float(s_wave.get("scale", 0))
        offset = float(s_wave.get("offset_s", -1))
        if scale <= 1 or offset < 0:
            raise ValueError("Affine S relation requires scale > 1 and offset_s >= 0")
    else:
        raise ValueError("s_wave.representation must be velocity_nodes or affine_p_travel_time")
    return manifest


def rewrite_s_grid(path: Path, scale: float, offset_s: float) -> None:
    with path.open("r+b") as handle:
        nx, nz, _ = struct.unpack("iid", handle.read(16))
        count = nx * nz
        p_grid = np.fromfile(handle, dtype=np.float64, count=count)
        if p_grid.size != count:
            raise ValueError(f"Incomplete P grid: {path}")
        handle.seek(16 + count * 8)
        handle.write((scale * p_grid + offset_s).astype(np.float64).tobytes())


def build(manifest_path: Path, output: Path | None = None) -> tuple[Path, Path]:
    manifest_path = manifest_path.resolve()
    manifest = load_manifest(manifest_path)
    for source in manifest.get("sources", []):
        if "path" not in source:
            continue
        source_path = (manifest_path.parent / source["path"]).resolve()
        if not source_path.is_file():
            raise FileNotFoundError(f"Model source does not exist: {source_path}")
        expected_hash = source.get("sha256")
        if expected_hash and _sha256(source_path) != expected_hash:
            raise ValueError(f"Model source hash mismatch: {source_path}")
    nodes = manifest["p_velocity_nodes"]
    depths = np.asarray([node["depth_km"] for node in nodes], dtype=float)
    vp = np.asarray([node["vp_km_s"] for node in nodes], dtype=float)
    s_wave = manifest["s_wave"]
    if s_wave["representation"] == "velocity_nodes":
        vs = np.asarray([node["vs_km_s"] for node in nodes], dtype=float)
    else:
        vs = vp / float(s_wave["scale"])

    grid = manifest["grid"]
    delta = float(grid["spacing_km"])
    xdist = float(grid["maximum_horizontal_distance_km"])
    zdist = float(grid.get("maximum_depth_km", depths[-1]))
    if delta <= 0 or xdist <= 0 or zdist < depths[-1]:
        raise ValueError("Grid dimensions must be positive and cover all velocity nodes")

    if output is None:
        configured = manifest.get("artifact", {}).get("path")
        if not configured:
            raise ValueError("Specify --output or artifact.path")
        output = (manifest_path.parent / configured).resolve()
    else:
        output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    VelocityModel1D.create_model(
        model=pd.DataFrame({"depth": depths, "vp": vp, "vs": vs}),
        delta=delta, xdist=xdist, zdist=zdist, path=str(output))
    if s_wave["representation"] == "affine_p_travel_time":
        rewrite_s_grid(output, float(s_wave["scale"]), float(s_wave["offset_s"]))

    metadata = {
        "format": FORMAT,
        "version": FORMAT_VERSION,
        "model_id": manifest["model"]["id"],
        "manifest": str(manifest_path),
        "manifest_sha256": _sha256(manifest_path),
        "artifact": str(output),
        "artifact_sha256": _sha256(output),
        "coordinates": manifest["coordinates"],
        "grid": grid,
        "s_wave": s_wave,
        "sources": manifest.get("sources", []),
    }
    metadata_path = output.with_suffix(output.suffix + ".metadata.json")
    metadata_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n",
                             encoding="utf-8")
    return output, metadata_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output, metadata = build(args.manifest, args.output)
    print(f"Wrote travel-time table: {output}")
    print(f"Wrote audit metadata: {metadata}")


if __name__ == "__main__":
    main()
