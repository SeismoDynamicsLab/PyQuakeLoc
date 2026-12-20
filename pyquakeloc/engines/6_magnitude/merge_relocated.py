#!/usr/bin/env python3
"""Attach hypoDD coordinates to the already calculated magnitude catalog."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import yaml


def read_relocated(path: Path) -> pd.DataFrame:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        # Official hypoDD writes 24 fields ending in CID. The bundled relocDD
        # Python port intentionally writes a compact 18-field form ending in
        # MAG CID. Accept both documented contracts, but reject ambiguous
        # intermediate layouts.
        if len(fields) != 18 and len(fields) < 24:
            continue
        second = float(fields[15])
        timestamp = datetime(
            int(fields[10]), int(fields[11]), int(fields[12]),
            int(fields[13]), int(fields[14]), tzinfo=timezone.utc,
        ) + timedelta(seconds=second)
        rows.append({
            "id": int(fields[0]),
            "time": timestamp.isoformat(timespec="microseconds").replace("+00:00", "Z"),
            "latitude": float(fields[1]), "longitude": float(fields[2]),
            "depth_km": float(fields[3]), "x_m": float(fields[4]),
            "y_m": float(fields[5]), "z_m": float(fields[6]),
            "cluster": fields[23] if len(fields) >= 24 else fields[17],
            "location_source": "relative",
            "reloc_file": path.name,
        })
    return pd.DataFrame(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    catalog_path = Path(config["magnitude"]["output_file"])
    reloc_path = Path(config["relocate"]["work_dir"]) / "outputs/EDD/tradouts/hypoDD.reloc"
    if not config["magnitude"]["enabled"] or not catalog_path.is_file():
        print("[relocate] magnitude catalog is disabled or absent; coordinate merge skipped")
        return 0
    if not reloc_path.is_file():
        raise RuntimeError(f"Relocation output not found: {reloc_path}")
    catalog = pd.read_csv(catalog_path)
    relocated = read_relocated(reloc_path)
    if relocated.empty:
        raise RuntimeError(f"No valid relocated events found in {reloc_path}")
    # These columns may have been read as float when they contain only NaN.
    # Give them an object dtype before assigning text values so the merge also
    # remains valid with future pandas releases that reject mixed assignments.
    for column in ("cluster", "reloc_file"):
        if column in catalog.columns:
            catalog[column] = catalog[column].astype("object")
        else:
            catalog[column] = pd.Series(pd.NA, index=catalog.index, dtype="object")
    updates = relocated.set_index("id").to_dict("index")
    matched = 0
    for index, event_id in catalog["id"].items():
        values = updates.get(int(event_id))
        if values:
            matched += 1
            for key, value in values.items():
                catalog.at[index, key] = value
    if matched == 0:
        raise RuntimeError(
            "hypoDD.reloc event IDs do not match the magnitude catalog; refusing a silent merge")
    temporary = catalog_path.with_suffix(catalog_path.suffix + ".tmp")
    catalog.to_csv(temporary, index=False)
    temporary.replace(catalog_path)
    print(f"[relocate] merged {matched}/{len(catalog)} catalog events "
          f"({len(updates)} hypoDD rows) into {catalog_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
