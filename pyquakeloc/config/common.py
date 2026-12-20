#!/usr/bin/env python3
"""Resolve, validate, and export layered pyquakeloc configuration."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import shlex
import shutil
import struct
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

CONFIG_DIR = Path(__file__).resolve().parents[1] / "defaults"
STAGE_DIR = CONFIG_DIR / "stages"
SCHEMA_FILE = CONFIG_DIR / "schemas" / "config.schema.json"

PATH_KEYS = {
    "root", "python", "file", "phasenet_dir", "model_dir", "work_dir", "waveform_dir",
    "data_dir", "input_dir", "output_dir", "picks_dir", "stations_dir", "relocation_dir",
    "cache_dir", "catalog_input", "assignments_input", "ph2dt_input", "relocation_input", "run_input_template",
}


class ConfigError(ValueError):
    pass


def read_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ConfigError(f"Configuration file not found: {path}")
    with path.open(encoding="utf-8") as stream:
        try:
            class UniqueLoader(yaml.SafeLoader):
                pass
            def mapping(loader, node, deep=False):
                result = {}
                for key_node, value_node in node.value:
                    key = loader.construct_object(key_node, deep=deep)
                    if key in result:
                        raise ConfigError(f'Duplicate YAML key {key} in {path}:{key_node.start_mark.line + 1}')
                    result[key] = loader.construct_object(value_node, deep=deep)
                return result
            UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, mapping)
            value = yaml.load(stream, Loader=UniqueLoader) or {}
        except yaml.YAMLError as exc:
            raise ConfigError(f"Invalid YAML in {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ConfigError(f"Top-level YAML value must be a mapping: {path}")
    return value


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def set_nested(config: dict[str, Any], dotted_key: str, value: Any) -> None:
    parts = dotted_key.split(".")
    if not parts or any(not part for part in parts):
        raise ConfigError(f"Invalid override key: {dotted_key}")
    current = config
    for part in parts[:-1]:
        node = current.setdefault(part, {})
        if not isinstance(node, dict):
            raise ConfigError(f"Cannot set {dotted_key}: {part} is not a mapping")
        current = node
    current[parts[-1]] = value


def _is_path_key(key: str) -> bool:
    return key in PATH_KEYS or key.endswith(("_file", "_path", "_dir"))


def _resolve_values(value: Any, root: Path, key: str = "") -> Any:
    if isinstance(value, dict):
        return {k: _resolve_values(v, root, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve_values(item, root, key) for item in value]
    if isinstance(value, str):
        expanded = os.path.expanduser(os.path.expandvars(value))
        if key == "magnitude_file" and expanded == "auto":
            return expanded
        if _is_path_key(key) and expanded:
            if key == "python" and not Path(expanded).is_absolute() and "/" not in expanded:
                return expanded
            path = Path(expanded)
            return str((root / path).absolute() if not path.is_absolute() else path.absolute())
        return expanded
    return value


def _parse_time(value: str, key: str) -> datetime:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ConfigError(f"{key} must be an ISO-8601 timestamp") from exc


