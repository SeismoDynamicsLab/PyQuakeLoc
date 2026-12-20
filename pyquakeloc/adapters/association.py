"""Associate daily picks and merge globally unique event IDs."""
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

def association_day(config, config_path, date):
    root = Path(config['project']['root'])
    stage = config['associate']
    output = Path(stage['output_dir']) / date
    output.mkdir(parents=True, exist_ok=True)
    engine = stage['engine']
    cat_path, ass_path = output / f'catalog_{engine}.csv', output / f'assignments_{engine}.csv'
    receipt = output / 'association_status.json'
    receipt.unlink(missing_ok=True)
    cat_path.unlink(missing_ok=True)
    ass_path.unlink(missing_ok=True)
    picks = pd.read_csv(Path(stage['picks_dir']) / date / 'picks.csv')
    if picks.empty:
        csv_atomic(pd.DataFrame(columns=CAT_COLUMNS[:-1]), cat_path)
        csv_atomic(pd.DataFrame(columns=ASS_COLUMNS[:-2]), ass_path)
    else:
        from pyquakeloc.pipeline import stage_environment
        effective = copy.deepcopy(config)
        if stage['station_source'] == 'stationdat':
            snapshot = output / '.station_input.dat'
            snapshot.write_bytes(Path(stage['station_file']).read_bytes())
            effective['associate']['station_file'] = str(snapshot)
        if stage['station_source'] == 'sac':
            daily = copy.deepcopy(config)
            daily['region']['start_time'] = pd.Timestamp(date, tz='UTC').isoformat()
            daily['region']['end_time'] = (pd.Timestamp(date, tz='UTC') + pd.Timedelta(days=1)).isoformat()
            view = waveform_view(daily, Path(stage['output_dir']) / '.integration/waveforms')
            effective['download']['output_dir'] = str(view)
        path = save_config(effective, output / '.effective_config.yaml')
        env = stage_environment(effective, path)
        script = 'asso.py' if engine == 'pyocto' else 'associate_gamma.py'
        log = output / 'association.log'
        try:
            command = [config['runtime']['python'], root / 'engines/3_associate' / script, date]
            if engine == 'gamma':
                command = [config['runtime']['python'], '-m', 'pyquakeloc.gamma_runner',
                           '--config', str(path), date]
            elif stage.get('station_delays_file') or stage['pyocto']['model_type']=='0d':
                command = [config['runtime']['python'], '-m', 'pyquakeloc.association_runner',
                           '--config', str(path), date]
            run_logged(command,
                       cwd=root, env=env, log=log)
        except subprocess.CalledProcessError:
            expected = {f'RuntimeError: GaMMA detected no events for {date}',
                        f'RuntimeError: GaMMA events for {date} did not pass configured phase/station thresholds',
                        'RuntimeError: PyOcto events did not pass the configured unique-station threshold'}
            if not normal_empty(log, expected):
                raise
        if not cat_path.exists():
            csv_atomic(pd.DataFrame(columns=CAT_COLUMNS[:-1]), cat_path)
            csv_atomic(pd.DataFrame(columns=ASS_COLUMNS[:-2]), ass_path)
        elif not ass_path.exists():
            raise ValueError(f'Association produced events without assignments: {output}')
    catalog = pd.read_csv(cat_path)
    atomic_json(receipt, {'status': 'empty' if catalog.empty else 'complete',
                         'engine': engine, 'date': date,
                         'catalog_sha256': digest_file(cat_path),
                         'assignments_sha256': digest_file(ass_path), 'count': len(catalog)})


def merge_association(config):
    """Join daily contracts without heuristic deletion of nearby real events."""
    stage = config['associate']
    output = Path(stage['output_dir'])
    catalogs, assignments = [], []
    for date in dates(config):
        day = output / date
        status = json.loads((day / 'association_status.json').read_text())
        if (status.get('date') != date or status['engine'] != stage['engine']
                or status['status'] not in {'empty', 'complete'}):
            raise ValueError(f'Invalid daily association state: {day}')
        cat_path = day / f"catalog_{stage['engine']}.csv"
        ass_path = day / f"assignments_{stage['engine']}.csv"
        if digest_file(cat_path) != status['catalog_sha256'] or digest_file(ass_path) != status['assignments_sha256']:
            raise ValueError(f'Daily association files differ from completion record: {day}')
        cat, ass = pd.read_csv(cat_path), pd.read_csv(ass_path)
        if cat['idx'].duplicated().any():
            raise ValueError(f'Duplicate daily event IDs: {day}')
        cat['date'], ass['date'] = date, date
        catalogs.append(cat)
        assignments.append(ass)
    cat = pd.concat(catalogs, ignore_index=True).sort_values('time', kind='stable').reset_index(drop=True)
    mapping = {(str(row.date), int(row.idx)): index for index, row in cat.iterrows()}
    cat['idx'] = cat.index.astype(int)
    ass = pd.concat(assignments, ignore_index=True)
    keys = [(str(d), int(i)) for d, i in zip(ass['date'], ass['event_idx'])]
    unknown = [key for key in keys if key not in mapping]
    if unknown:
        raise ValueError(f'Assignments reference absent events: {unknown[:3]}')
    ass['event_idx'] = [mapping[key] for key in keys]
    ass['pick_time'] = [
        (pd.Timestamp(str(date), tz='UTC') + pd.Timedelta(seconds=float(seconds))).isoformat()
        for date, seconds in zip(ass['date'], ass['time'])]
    csv_atomic(cat, output / 'catalog_merged.csv')
    csv_atomic(ass, output / 'assignments_merged.csv')
    atomic_json(output / 'merge_status.json', {'status': 'empty' if cat.empty else 'complete',
                                             'events': len(cat), 'dates': list(dates(config)),
                                             'deduplication': 'none; daily inputs have disjoint time ownership'})


