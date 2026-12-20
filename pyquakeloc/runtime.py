"""Runtime access to a resolved pyquakeloc configuration."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml


def load_resolved(path: str | Path | None = None) -> dict[str, Any]:
    config_path = Path(path or os.environ.get("SEISLOC_CONFIG", ""))
    if not str(config_path):
        raise RuntimeError("SEISLOC_CONFIG or an explicit configuration path is required")
    if not config_path.is_file():
        raise FileNotFoundError(f"Resolved configuration not found: {config_path}")
    with config_path.open(encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    if not isinstance(config, dict) or "project" not in config:
        raise ValueError(f"Not a resolved pyquakeloc configuration: {config_path}")
    return config


def section(name: str, path: str | Path | None = None) -> dict[str, Any]:
    config = load_resolved(path)
    value = config.get(name)
    if not isinstance(value, dict):
        raise KeyError(f"Missing configuration section: {name}")
    return value
