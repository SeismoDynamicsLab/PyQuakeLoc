"""Prepare magnitude inputs and validate instrument-response coverage."""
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
from .quality import attach_quality

def magnitude(config, config_path):
    from pyquakeloc.catalog_io import prepare
    counts = prepare(config)
    output = Path(config['magnitude']['output_file'])
    if counts['events'] == 0:
        csv_atomic(pd.DataFrame(columns=['id', 'time', 'latitude', 'longitude', 'depth_km', 'mag',
                                        'magnitude_type', 'magnitude_quality', 'location_source']), output)
        return
    root = Path(config['project']['root'])
    effective = copy.deepcopy(config)
    view = waveform_view(config, output.parent / '.integration/waveforms',
                         directory=config['magnitude']['waveform_dir'])
    effective['magnitude']['waveform_dir'] = str(view)
    # Check response identity and epoch on the actual channel candidates, rather
    # than merely counting station names present anywhere in StationXML.
    ml = load_module(root, 'engines/6_magnitude/local_magnitude.py', 'integration_ml')
    import obspy
    inventory = obspy.read_inventory(config['magnitude']['response_file'])
    events = ml.load_events(config['magnitude']['phase_file'])
    diagnostics, good, eligible = [], 0, 0
    for event in events:
        for station in event.picks:
            if config['magnitude']['method'] == 'local_magnitude':
                pair = ml.find_horizontal_pair(view, event.time, station,
                                               config['magnitude']['horizontal_component_pairs'])
                paths = [p for p in pair if p is not None]
            else:
                network, code = station.split('.', 1)
                day = event.time.strftime('%Y%m%d')
                candidates = ml._component_map(view / day, day, network, code)
                paths = [p for (_, channel), p in candidates.items()
                         if channel in config['magnitude']['md']['channels']]
            if not paths:
                diagnostics.append({'event_id': event.event_id, 'station': station, 'status': 'no_waveforms'})
                continue
            eligible += 1
            failures = []
            for path in paths:
                trace = obspy.read(str(path), headonly=True)[0]
                try:
                    response = inventory.get_response(trace.id, event.time)
                    if not response.response_stages:
                        raise ValueError('Response has no stages')
                except Exception as exc:
                    failures.append(f'{trace.id}: {exc}')
            good += not failures
            diagnostics.append({'event_id': event.event_id, 'station': station,
                                'status': 'missing_response' if failures else 'available',
                                'errors': failures})
    fraction = good / eligible if eligible else 0.0
    atomic_json(output.parent / 'response_preflight.json', {'eligible_measurements': eligible,
                'covered_measurements': good, 'coverage_fraction': fraction, 'measurements': diagnostics})
    if fraction < config['magnitude']['response_minimum_station_coverage']:
        raise ValueError('Channel/epoch response coverage below threshold; see response_preflight.json')
    path = save_config(effective, output.parent / '.magnitude_config.yaml')
    env = os.environ.copy()
    env['SEISLOC_CONFIG'] = str(path)
    run_logged([config['runtime']['python'], root / 'engines/6_magnitude/run_magnitude.py', '--config', path],
               cwd=root, env=env, log=output.parent / 'magnitude.log')
    result = pd.read_csv(output)
    source = config['absolute']['output_file'] if config['absolute']['enabled'] else config['relocate']['catalog_input']
    base = pd.read_csv(source).rename(columns={'idx': 'id'})
    if result['id'].duplicated().any() or not set(result['id']) <= set(base['id']):
        raise ValueError('Magnitude event IDs differ from the input catalog')
    coordinates = ['id', 'time', 'latitude', 'longitude', 'depth_km']
    result = base[coordinates].merge(result.drop(columns=coordinates[1:], errors='ignore'),
                                     on='id', how='left', validate='one_to_one')
    result['magnitude_quality'] = result['magnitude_quality'].fillna('not_measured')
    csv_atomic(result, output)
    valid = int(pd.to_numeric(result['mag'], errors='coerce').notna().sum())
    atomic_json(output.parent / 'magnitude_coverage.json', {
        'events': len(result), 'events_with_magnitude': valid,
        'valid_fraction': valid / len(result) if len(result) else 0})
    attach_quality(config, include_quality=False)
    if not valid:
        raise ValueError('No event has a valid magnitude; inspect magnitude diagnostics before continuing')


