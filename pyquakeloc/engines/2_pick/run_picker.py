#!/usr/bin/env python3
"""Dispatch the configured phase-picking backend."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import yaml


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    return parser.parse_args()


def picker_command(config: dict, config_path: Path, root: Path) -> list[str]:
    engine = config["pick"]["engine"].lower()
    if engine == "phasenet":
        return ["bash", str(root / "engines/2_pick/run_phasenet.sh"), str(config_path)]
    if engine != "seisbench":
        raise ValueError(f"Unsupported pick.engine={engine!r}")

    environment = str(config["runtime"].get("seisbench_environment", "")).strip()
    python = "python" if environment else config["runtime"]["python"]
    command = [python, str(root / "engines/2_pick/run_seisbench.py"),
               "--config", str(config_path)]
    if environment:
        command = ["conda", "run", "--no-capture-output", "-n", environment, *command]
    return command


def main() -> int:
    args = parse_args()
    config_path = Path(args.config).resolve()
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    root = Path(config["project"]["root"])
    subprocess.run(picker_command(config, config_path, root), check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
