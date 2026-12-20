#!/usr/bin/env python3
"""Run ML or Md calculation from resolved configuration."""

import argparse
import os
import subprocess
from pathlib import Path

import yaml


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    config = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    root, stage, relocate = Path(config["project"]["root"]), config["magnitude"], config["relocate"]
    env = os.environ.copy()
    env.update({"SEISLOC_ROOT": str(root), "SEISLOC_MAGNITUDE_OUTPUT": stage["output_file"],
                "SEISLOC_RELOCATE_DIR": relocate["work_dir"]})
    final_output = Path(stage["output_file"])
    method = stage.get("method", "local_magnitude")
    if method not in ("local_magnitude", "duration_magnitude"):
        raise ValueError(f"Unknown magnitude method: {method}")
    if method == "duration_magnitude":
        from md_config import validate_config
        validate_config(stage)
    script = "md.py" if method == "duration_magnitude" else "local_magnitude.py"
    if method == "local_magnitude" and final_output.exists():
        final_output.unlink()
    legacy_output = final_output.with_name("catalog_mag_locflow.txt")
    if method == "local_magnitude" and legacy_output.exists():
        legacy_output.unlink()
    command = [config["runtime"]["python"], str(root / "engines/6_magnitude" / script),
               "--config", str(Path(args.config).resolve())]
    subprocess.run(command, cwd=root, env=env, check=True)
    if not final_output.is_file() or final_output.stat().st_size == 0:
        raise RuntimeError(f"Magnitude stage did not create {final_output}")


if __name__ == "__main__":
    main()
