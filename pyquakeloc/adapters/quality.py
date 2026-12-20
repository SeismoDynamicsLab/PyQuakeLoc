"""Attach absolute-location quality and preserve magnitude reference coordinates."""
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


from .common import save_config, model_files, normal_empty, CAT_COLUMNS, ASS_COLUMNS, PICK_COLUMNS

def attach_quality(config, *, include_quality=True):
    """Preserve absolute quality and magnitude-reference coordinates in final CSV."""
    path = Path(config['magnitude']['output_file'])
    if not path.exists():
        return
    frame = pd.read_csv(path)
    if config['magnitude']['enabled']:
        for column in ('time', 'latitude', 'longitude', 'depth_km'):
            key = 'magnitude_location_' + column
            if key not in frame:
                frame[key] = frame[column]
        frame['magnitude_type'] = 'Md' if config['magnitude']['method'] == 'duration_magnitude' else 'ML'
    quality_path = Path(config['absolute_uncertainty']['output_catalog_file'])
    if include_quality and config['absolute_uncertainty']['enabled'] and quality_path.exists():
        quality = pd.read_csv(quality_path).rename(columns={'idx': 'id'})
        quality = quality.rename(columns={column: 'absolute_' + column
                                         for column in ('time', 'latitude', 'longitude', 'depth_km')})
        if quality['id'].duplicated().any():
            raise ValueError('Absolute quality catalog has duplicate event IDs')
        # Explicit provenance; avoid ambiguous suffixes when attaching twice.
        replace = [column for column in quality if column != 'id' and column in frame]
        frame = frame.drop(columns=replace).merge(quality, on='id', how='left', validate='one_to_one')
    csv_atomic(frame, path)


def quality(config, config_path):
    """Run the audited quality analyzer, handling empty input in this adapter."""
    from pyquakeloc.pipeline import quality_command, stage_environment
    stage = config['absolute_uncertainty']
    frame = pd.read_csv(stage['input_file'])
    if frame.empty:
        csv_atomic(frame, stage['output_catalog_file'])
        csv_atomic(pd.DataFrame(columns=['metric', 'count', 'median']), stage['metrics_file'])
        atomic_json(stage['summary_file'], {'status': 'empty', 'count': 0})
    else:
        run_logged(quality_command(config), cwd=config['project']['root'],
                   env=stage_environment(config, Path(config_path)),
                   log=Path(stage['summary_file']).parent / 'quality.log')
    if not config.get('_experiment'):
        attach_quality(config)


