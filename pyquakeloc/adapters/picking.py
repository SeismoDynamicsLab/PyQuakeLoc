"""Prepare picker inputs and validate daily pick products."""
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

def pick(config, config_path):
    root = Path(config['project']['root'])
    stage = config['pick']
    if stage['engine']=='seisbench':
        from .common import prepare_picker_cache
        prepare_picker_cache(stage['seisbench'])
    view = waveform_view(config, Path(stage['output_dir']) / '.integration/waveforms',
                         directory=stage['input_dir'])
    dispatcher = load_module(root, 'engines/2_pick/run_picker.py', 'integration_picker_dispatcher')
    for date in dates(config):
        output = Path(stage['output_dir']) / date
        output.mkdir(parents=True, exist_ok=True)
        receipt = output / '.input_contract.json'
        inputs = {p.name: digest_file(p) for p in sorted((view / date).glob(stage['sac_glob']))}
        if not inputs:
            raise ValueError(f'No input waveforms for picker: {view / date}')
        contract = {'files': inputs, 'settings': stage, 'runtime': config['runtime'],
                    'implementation': {p.name: digest_file(p) for p in (root / 'engines/2_pick').glob('*')
                                       if p.is_file()}}
        contract['weights'] = model_files(stage)
        key = hashlib.sha256(json.dumps(contract, sort_keys=True).encode()).hexdigest()
        csv = output / 'picks.csv'
        if receipt.is_file() and csv.is_file():
            old = json.loads(receipt.read_text())
            if old.get('input_sha256') == key and old.get('output_sha256') == digest_file(csv):
                print(f'[pick-adapter] verified reuse {date}', flush=True)
                continue
        (output / '.pick_complete').unlink(missing_ok=True)
        effective = copy.deepcopy(config)
        effective['pick']['input_dir'] = str(view)
        effective['region']['start_time'] = pd.Timestamp(date, tz='UTC').isoformat()
        effective['region']['end_time'] = (pd.Timestamp(date, tz='UTC') + pd.Timedelta(days=1)).isoformat()
        path = save_config(effective, output / '.effective_config.yaml')
        command = dispatcher.picker_command(effective, path, root)
        if stage['engine'] == 'seisbench' and stage['seisbench'].get('event_loop_heartbeat_s'):
            original_script = str(root / 'engines/2_pick/run_seisbench.py')
            command = [str(root / 'seisbench_runner.py') if str(item) == original_script
                       else item for item in command]
        log = output / 'picker.log'
        try:
            run_logged(command, cwd=root, log=log)
        except subprocess.CalledProcessError:
            expected = (f'RuntimeError: SeisBench produced no P/S picks for {date}'
                        if stage['engine'] == 'seisbench'
                        else f'RuntimeError: PhaseNet produced no picks for {date}')
            # Only the exact known normal-empty outcome is converted. All other
            # model, dependency and waveform errors retain their failure status.
            if not normal_empty(log, [expected]):
                raise
            csv_atomic(pd.DataFrame(columns=PICK_COLUMNS), csv)
        frame = pd.read_csv(csv)
        if not set(PICK_COLUMNS[:6]) <= set(frame):
            raise ValueError(f'Picker output contract is incomplete: {csv}')
        # First inference can download model weights; record the resulting cache.
        contract['weights'] = model_files(stage)
        key = hashlib.sha256(json.dumps(contract, sort_keys=True).encode()).hexdigest()
        atomic_json(receipt, {'input_sha256': key, 'output_sha256': digest_file(csv),
                             'status': 'empty' if frame.empty else 'complete', 'count': len(frame)})


