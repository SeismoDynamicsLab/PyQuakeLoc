"""Shared file contracts and helpers for stage adapters."""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pandas as pd
import yaml

from pyquakeloc.contracts import (atomic_json, csv_atomic, dates, digest_file, load_module,
                                  run_logged, waveform_files, waveform_view)

CAT_COLUMNS = ['idx', 'time', 'latitude', 'longitude', 'depth_km', 'picks', 'date']
ASS_COLUMNS = ['event_idx', 'pick_idx', 'residual', 'station', 'phase', 'time', 'date', 'pick_time']
PICK_COLUMNS = ['station_id', 'begin_time', 'phase_index', 'phase_time', 'phase_score',
                'phase_type', 'file_name', 'phase_amplitude', 'phase_amp']


def save_config(config, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True), encoding='utf-8')
    return path


def model_files(stage):
    directory = Path(stage['model_dir']) if stage['engine'] == 'phasenet' else Path(stage['seisbench']['cache_dir']) / 'models'
    return {str(p.relative_to(directory)): digest_file(p)
            for p in sorted(directory.rglob('*')) if p.is_file()}


def normal_empty(log, expected):
    # conda may append its own failure footer after the Python traceback.
    import re
    errors = [line for line in Path(log).read_text(errors='replace').splitlines()
              if re.match(r'^[A-Za-z_][A-Za-z_0-9.]*(?:Error|Exception):', line)]
    return bool(errors and errors[-1] in set(expected))



def prepare_picker_cache(settings):
    """Copy downloaded, verified model files into the writable inference cache."""
    source=settings.get('pretrained_cache_dir')
    if not source:
        bundled=Path(__file__).resolve().parents[2]/'data/model_weights'
        if not (bundled/'models').is_dir():
            return
        source=bundled
    import shutil
    source=Path(source)
    destination=Path(settings['cache_dir'])
    if source.resolve()==destination.resolve():
        return
    if not (source/'models').is_dir():
        raise ValueError(f'Missing pretrained cache models directory: {source}')
    for path in sorted((source/'models').rglob('*')):
        if not path.is_file():
            continue
        target=destination/path.relative_to(source)
        if target.is_file():
            if digest_file(target)!=digest_file(path):
                raise ValueError(f'Pretrained cache differs from cached weights: {target}; select an empty cache_dir')
            continue
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(path,target)
