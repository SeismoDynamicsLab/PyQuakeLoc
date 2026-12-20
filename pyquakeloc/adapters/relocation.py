"""Prepare solver inputs, run relative location and merge audited results."""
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

from pyquakeloc.ph2dt_memory import pairing_budget, pairing_allocation


def normalize_legacy_events(path, catalog):
    """Eliminate legacy float-to-centisecond truncation without touching the reader."""
    times = {int(row.idx): pd.to_datetime(row.time, utc=True).round('10ms')
             for row in catalog.itertuples()}
    lines = []
    for line in Path(path).read_text().splitlines():
        fields = line.split()
        if not fields:
            continue
        timestamp = times[int(fields[-1])]
        fields[0] = timestamp.strftime('%Y%m%d')
        fields[1] = timestamp.strftime('%H%M%S') + f'{timestamp.microsecond // 10000:02d}'
        lines.append(' '.join(fields))
    Path(path).write_text('\n'.join(lines) + '\n')


def relocate(config, config_path):
    from pyquakeloc.catalog_io import prepare
    root = Path(config['project']['root'])
    stage = config['relocate']
    work = Path(stage['work_dir'])
    counts, aliases, legacy = prepare(config, relocation=True)
    requested = int(stage.get('maximum_pairing_allocation_gb', 8.0) * 1024**3)
    atomic_json(work / 'ph2dt_memory_budget.json', {
        **counts, **pairing_allocation(counts), 'budget_bytes': requested,
        'maximum_gib': stage.get('maximum_pairing_allocation_gb', 8.0),
        'scope': 'Adapted ph2dt major arrays plus runtime allowance; not measured peak RSS or hypoDD solver memory'})
    final_reloc = work / 'hypoDD.reloc'
    final_reloc.unlink(missing_ok=True)
    if counts['events'] == 0:
        final_reloc.parent.mkdir(parents=True, exist_ok=True)
        final_reloc.write_text('')
        if not config['magnitude']['enabled']:
            source = config['absolute']['output_file'] if config['absolute']['enabled'] else stage['catalog_input']
            csv_atomic(pd.read_csv(source).rename(columns={'idx': 'id'}), config['magnitude']['output_file'])
        return
    helper = load_module(root, 'engines/5_relocate/run_relocate.py', 'integration_relocate_helpers')
    data, inputs, outputs = work, work, work
    for directory in (data, inputs, outputs):
        directory.mkdir(parents=True, exist_ok=True)
    hypodd = stage['hypodd']
    from pyquakeloc.config.weighting import parse_ph2dt, parse_hypodd
    controls = parse_hypodd(hypodd['control'])
    helper.write_ph2dt_input(Path(hypodd['ph2dt_input']), inputs / 'ph2dt.inp', parse_ph2dt(hypodd['ph2dt']))
    # The existing driver joins these values to datfol; absolute filenames are
    # supported by os.path.join and preserve explicit custom path settings.
    ph2dt = inputs / 'ph2dt.inp'
    lines = ph2dt.read_text().splitlines()
    rows = [i for i, line in enumerate(lines) if line.strip() and not line.lstrip().startswith('*')]
    (data / 'station.dat').write_bytes(Path(stage['station_file']).read_bytes())
    (data / 'phase_legacy.dat').write_bytes(Path(legacy).read_bytes())
    lines[rows[0]] = 'station.dat'
    lines[rows[1]] = 'phase_legacy.dat'
    ph2dt.write_text('\n'.join(lines) + '\n')
    from pyquakeloc.model_spec import stage_model
    selected_model=stage_model(config,'relocate')
    if selected_model.get('type')=='0d':
        # Feed one exact homogeneous layer to the unchanged hypoDD solver.
        helper.recover_velocity_layers=lambda path:([0.],[selected_model['surface_vp_km_s']],selected_model['vp_vs_ratio'])
    helper.write_hypodd_input(Path(hypodd['relocation_input']), inputs / 'hypoDD.inp',
        use_cc=bool(stage['cross_correlation']['enabled']),
        velocity_table=Path(selected_model.get('source_profile_file') or selected_model['travel_time_file']),
        damping_scale=1.0,
        dist_km=controls['DIST'],
        obscc=controls['OBSCC'], obsct=controls['OBSCT'],
        solution={'istart': controls['ISTART'], 'isolv': controls['ISOLV']},
        weighting=controls['WEIGHTING'])
    # hypoDD's station input also follows the explicit contract.
    hypoinput = inputs / 'hypoDD.inp'
    lines = hypoinput.read_text().splitlines()
    rows = [i for i, line in enumerate(lines) if line.strip() and not line.lstrip().startswith('*')]
    lines[rows[3]] = 'station.dat'
    lines[helper._next_data_line(lines, '* IDAT   IPHA   DIST')] = (
        f"    {controls['IDAT']}     {controls['IPHA']}     {controls['DIST']:g}")
    lines[helper._next_data_line(lines, '* CID')] = f"   {controls['CID']}"
    id_start = next(i for i, line in enumerate(lines) if line.strip() == '* ID') + 1
    lines[id_start:] = [' '.join(map(str, controls['ID'][i:i + 8]))
                        for i in range(0, len(controls['ID']), 8)]
    hypoinput.write_text('\n'.join(lines) + '\n')
    run_input = work / 'run_relocate.inp'
    helper.write_run_input(Path(hypodd['run_input_template']), run_input, inputs, data, work / '.ph2dt')
    from pyquakeloc.pipeline import stage_environment
    env = stage_environment(config, Path(config_path))
    from pyquakeloc import differential_versions as differential
    versioned=bool(config.get('_experiment'))
    ct_reused=versioned and differential.restore(config,'ct',work)
    if not ct_reused:
        pairing_budget(counts, stage.get('maximum_pairing_allocation_gb', 8.0))
        run_logged([config['runtime']['python'], Path(__file__).resolve().parents[1] / 'ph2dt_runner.py',
                    '--engine-root', root, run_input],
                   cwd=work, env=env, log=work / 'ph2dt.log')
    source = config['absolute']['output_file'] if config['absolute']['enabled'] else stage['catalog_input']
    from pyquakeloc.catalog_io import solver_event_ids
    catalog = solver_event_ids(config, pd.read_csv(source), column='idx')
    for name in ('event.dat', 'event.sel'):
        normalize_legacy_events(data / name, catalog)
    if versioned and not ct_reused:differential.store(config,'ct',work)
    if stage['cross_correlation']['enabled']:
        cc_reused=versioned and differential.restore(config,'cc',work)
        if not cc_reused:
            (data/'dte.cc').unlink(missing_ok=True)
            effective = copy.deepcopy(config)
            effective['relocate']['waveform_dir'] = str(waveform_view(
                config, work / '.integration/cc_waveforms', directory=stage['waveform_dir'], aliases=aliases))
            # Explicit null means disabled; "auto" uses this run's magnitude product.
            if stage['cross_correlation'].get('magnitude_file') == 'auto':
                effective['relocate']['cross_correlation']['magnitude_file'] = config['magnitude']['output_file']
            magnitude_source = effective['relocate']['cross_correlation'].get('magnitude_file')
            if magnitude_source and Path(magnitude_source).is_file():
                mapped = solver_event_ids(config, pd.read_csv(magnitude_source))
                csv_atomic(mapped, work / 'cc_magnitudes.csv')
                effective['relocate']['cross_correlation']['magnitude_file'] = str(work / 'cc_magnitudes.csv')
            path = save_config(effective, work / '.cc_config.yaml')
            env['SEISLOC_CONFIG'] = str(path)
            env['SEISLOC_WAVEFORM_DIR'] = effective['relocate']['waveform_dir']
            # The CC entrypoint reads phase.dat in the relative-location directory.
            canonical = data / 'phase.dat'
            if Path(stage['phase_file']) != canonical:
                canonical.write_bytes(Path(stage['phase_file']).read_bytes())
            run_logged([config['runtime']['python'], root / 'cc_runner.py'],
                       cwd=root, env=env, log=work / 'cross_correlation.log')
            cc_path = data / 'dte.cc'
            if not cc_path.exists() or not cc_path.stat().st_size:
                raise ValueError('Cross correlation yielded no links; inspect logs or explicitly disable CC')
            if versioned:differential.store(config,'cc',work)
    if versioned:
        atomic_json(work/'differential_inputs.json',{kind:config['_experiment'].get(kind+'_version') for kind in ('ct','cc')})
    from pyquakeloc.hypodd_adapter import run_solver
    run_solver(config, config_path, input_template=inputs / 'hypoDD.inp',
               data_dir=data, output_dir=outputs, cwd=work, env=env,
               log=work / 'hypodd.log', run_input=run_input)
    if not final_reloc.is_file() or not final_reloc.stat().st_size:
        raise ValueError('hypoDD produced no relocation catalog; see hypodd.log')
    merge_locations(config)


def merge_locations(config):
    """Reuse the existing relocation parser and preserve absolute reference fields."""
    output = Path(config['magnitude']['output_file'])
    source = config['absolute']['output_file'] if config['absolute']['enabled'] else config['relocate']['catalog_input']
    if config['magnitude']['enabled']:
        frame = pd.read_csv(output)
    else:
        frame = pd.read_csv(source).rename(columns={'idx': 'id'})
        frame['location_source'] = 'absolute' if config['absolute']['enabled'] else 'association'
    for column in ('time', 'latitude', 'longitude', 'depth_km'):
        if 'absolute_' + column not in frame:
            frame['absolute_' + column] = frame[column]
    helper = load_module(config['project']['root'], 'engines/6_magnitude/merge_relocated.py', 'integration_merge_parser')
    from pyquakeloc.relocation_output import read_locations
    relocated = read_locations(config, Path(config['relocate']['work_dir']))
    from pyquakeloc.catalog_io import solver_event_ids
    relocated = solver_event_ids(config, relocated, reverse=True)
    if relocated['id'].duplicated().any():
        raise ValueError('Duplicate event IDs in hypoDD output')
    if not set(relocated['id']) <= set(frame['id']):
        raise ValueError('Relocation IDs do not match the input catalog')
    frame = frame.set_index('id')
    for column in relocated:
        if column != 'id':
            if column not in frame:
                frame[column] = pd.Series(index=frame.index, dtype='object')
            elif relocated[column].dtype == object:
                frame[column] = frame[column].astype('object')
            updates = relocated.set_index('id')[column]
            frame.loc[updates.index, column] = updates
    csv_atomic(frame.reset_index(), output)
    from pyquakeloc import provenance
    if config['absolute_uncertainty']['enabled'] and provenance.verify(config, 'absolute_uncertainty'):
        attach_quality(config)


