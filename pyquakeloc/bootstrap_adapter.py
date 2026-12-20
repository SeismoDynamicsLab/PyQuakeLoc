"""Schedule the existing hypoDD solver with the existing within-pair resampling rule.

The original within-pair resampling rule is preserved. This driver
adds per-trial logs, timeout recovery and explicit event coverage to that rule.

PyQuakeLoc observation-resampling driver, invoking Weiqiang Zhu's
hypodd 0.2.1 through hypodd_adapter. CT and CC rows are resampled separately
within event pairs; this is not residual resampling. See docs/code_sources.md.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
import subprocess

import numpy as np
import pandas as pd

from pyquakeloc.catalog_io import solver_event_ids
from pyquakeloc.contracts import atomic_json, csv_atomic, load_module
from pyquakeloc.relocation_output import read_locations
from pyquakeloc.timeouts import iteration_timeout


def parse_dt(path, event_ids=None):
    groups, header, observations = [], None, []
    keep = False
    for line in Path(path).read_text().splitlines():
        if line.startswith('#'):
            if header is not None and keep:
                groups.append((header, observations))
            keep = event_ids is None or set(map(int, line.split()[1:3])) <= event_ids
            header, observations = line, []
        elif line.strip():
            if header is None:
                raise ValueError(f'Observation without an event-pair header in {path}')
            if keep:
                observations.append(line)
    if header is not None and keep:
        groups.append((header, observations))
    return groups


def write_initial_events(source, relocated, destination):
    """Put relocated coordinates in the event file and retain its time references."""
    coords = relocated.set_index('id')[['latitude', 'longitude', 'depth_km']]
    if not np.isfinite(coords.to_numpy()).all():
        raise ValueError('Non-finite initial coordinates in hypoDD.reloc')
    rows = []
    found = set()
    for line in source.read_text().splitlines():
        fields = line.split()
        if not fields:
            continue
        if len(fields) < 10:
            raise ValueError(f'Invalid row in {source}')
        event_id = int(fields[9])
        if event_id not in coords.index:
            continue
        if event_id in found:
            raise ValueError(f'Duplicate initial event ID {event_id} in {source}')
        found.add(event_id)
        fields[2:5] = [f'{value:.6f}' for value in coords.loc[event_id]]
        rows.append(' '.join(fields))
    if found != set(coords.index):
        raise ValueError('Some relocated event IDs are missing from the input event.dat')
    destination.write_text('\n'.join(rows) + '\n')
    return found


def write_bootstrap_control(source, destination):
    """Start from the prepared event catalog and include all its clusters."""
    lines = source.read_text().splitlines()
    rows = [i for i, line in enumerate(lines) if not line.lstrip().startswith('*')]
    version_two = lines[rows[0]].strip().startswith('hypoDD')
    rows = [i for i in rows[9 + version_two:] if lines[i].strip()]
    solution = lines[rows[2]].split()
    solution[0] = '2'
    lines[rows[2]] = '   ' + ' '.join(solution)
    # Three velocity-model rows follow the weight blocks, plus IMOD in v2.
    # CID and ID were applied when generating the selected hypoDD.reloc.
    selection = 3 + int(solution[-1]) + 3 + version_two
    end = rows[selection] if selection < len(rows) else len(lines)
    destination.write_text('\n'.join(lines[:end] + ['   0']) + '\n')


def resample_to(groups, rng, destination):
    with Path(destination).open('w') as handle:
        for header, observations in groups:
            handle.write(header + '\n')
            if observations:
                for index in rng.integers(0, len(observations), size=len(observations)):
                    handle.write(observations[index] + '\n')


def aggregate(samples, catalog, requested, minimum_fraction):
    rows = []
    for event_id in catalog['id']:
        values = np.asarray(samples.get(int(event_id), []), dtype=float)
        count = len(values)
        usable = count >= 3 and count / requested >= minimum_fraction
        row = {'id': int(event_id), 'n_boot': count, 'bootstrap_requested': requested,
               'bootstrap_coverage': count / requested,
               'bootstrap_quality': 'ok' if usable else 'insufficient_coverage',
               'sigma_x_km': np.nan, 'sigma_y_km': np.nan, 'sigma_h_km': np.nan,
               'sigma_z_km': np.nan, 'sigma_t_s': np.nan}
        if usable:
            klon = 111.32 * math.cos(math.radians(values[:, 0].mean()))
            sx = values[:, 1].std(ddof=1) * klon
            sy = values[:, 0].std(ddof=1) * 111.32
            row.update(sigma_x_km=sx, sigma_y_km=sy, sigma_h_km=math.hypot(sx, sy),
                       sigma_z_km=values[:, 2].std(ddof=1), sigma_t_s=values[:, 3].std(ddof=1))
            for field, index in (('lat', 0), ('lon', 1), ('dep_km', 2)):
                row['p16_' + field] = np.percentile(values[:, index], 16)
                row['p84_' + field] = np.percentile(values[:, index], 84)
        rows.append(row)
    return pd.DataFrame(rows, columns=list(rows[0]) if rows else [
        'id', 'n_boot', 'bootstrap_requested', 'bootstrap_coverage', 'bootstrap_quality',
        'sigma_h_km', 'sigma_z_km', 'sigma_t_s'])


def run(config, config_path):
    root = Path(config['project']['root'])
    stage = config['bootstrap']
    output = Path(stage['output_dir'])
    output.mkdir(parents=True, exist_ok=True)
    source = Path(stage['relocation_dir'])
    catalog = pd.read_csv(stage['catalog_file'])
    if catalog['id'].duplicated().any():
        raise ValueError('Bootstrap input catalog contains duplicate IDs')
    requested = int(stage['samples'])
    if requested < 3:
        raise ValueError('Bootstrap needs at least 3 trials')
    if catalog.empty:
        errors = aggregate({}, catalog, requested, stage.get('minimum_event_fraction', 0.8))
        csv_atomic(errors, output / 'event_errors.csv')
        csv_atomic(catalog.merge(errors, on='id', how='left'), output / 'catalog_final_with_err.csv')
        atomic_json(output / 'bootstrap_summary.json', {'status': 'empty', 'requested': requested})
        return
    from uuid import uuid4
    batch = uuid4().hex[:8]
    relocated = read_locations(config, source)
    if relocated.empty or relocated['id'].duplicated().any():
        raise ValueError('Bootstrap needs unique relative hypocenters in hypoDD.reloc')
    # Use the selected relocation's ID mapping, including when this stage
    # is replayed independently of the main relocation configuration.
    config = {**config, 'relocate': {**config['relocate'], 'work_dir': str(source)}}
    original_ids = set(solver_event_ids(config, relocated, reverse=True)['id'])
    if not original_ids <= set(catalog['id']):
        raise ValueError('Relocated event IDs differ from the bootstrap catalog')
    initial_events = output / f'initial_events_{batch}.dat'
    event_ids = write_initial_events(source / 'event.dat', relocated, initial_events)
    input_template = output / f'initial_control_{batch}.inp'
    write_bootstrap_control(source / 'hypoDD.inp', input_template)
    ct_groups = parse_dt(source / 'dte.ct', event_ids)
    use_cc = config['relocate']['cross_correlation']['enabled']
    cc_groups = parse_dt(source / 'dte.cc', event_ids) if use_cc else []
    if not any(observations for _, observations in ct_groups + cc_groups):
        raise ValueError('No differential observations link the relocated events')
    helper = load_module(root, 'engines/5_relocate/run_relocate.py', 'bootstrap_input_helpers')
    rng = np.random.default_rng(stage['seed'])
    samples, trials = {}, []
    from pyquakeloc.progress import emit
    emit('Bootstrap trials', 0, requested)
    for iteration in range(1, requested + 1):
        work = output / f'trial_{iteration:04d}_{batch}'
        trial_data, trial_output = work, work
        trial_data.mkdir(parents=True)
        (trial_data / 'event.dat').symlink_to(initial_events.resolve())
        for name in ('phase.dat', 'station.dat'):
            source_file = source / name
            if source_file.exists():
                (trial_data / name).symlink_to(source_file.resolve())
        resample_to(ct_groups, rng, trial_data / 'dte.ct')
        if use_cc:
            resample_to(cc_groups, rng, trial_data / 'dte.cc')
        run_input = work / 'run.inp'
        helper.write_run_input(Path(config['relocate']['hypodd']['run_input_template']),
                               run_input, source, trial_data, trial_output)
        env = os.environ.copy()
        env['SEISLOC_CONFIG'] = str(config_path)
        record = {'iteration': iteration, 'work_dir': str(work)}
        try:
            from pyquakeloc.hypodd_adapter import run_solver
            run_solver(config, config_path, input_template=input_template,
                       data_dir=trial_data, output_dir=trial_output, cwd=work,
                       env=env, log=work / 'solver.log',
                       timeout=iteration_timeout(stage.get('iteration_timeout_s', 600)),
                       run_input=run_input)
            locations = read_locations(config, trial_output)
            locations = solver_event_ids(config, locations, reverse=True)
            if locations.empty or locations['id'].duplicated().any():
                raise ValueError('Empty or duplicate relocation output')
            if not set(locations['id']) <= set(catalog['id']):
                raise ValueError('Bootstrap event IDs differ from the input catalog')
            for row in locations.itertuples():
                values = (row.latitude, row.longitude, row.depth_km,
                          pd.to_datetime(row.time, utc=True).timestamp())
                if not np.isfinite(values).all():
                    raise ValueError('Non-finite bootstrap location')
            for row in locations.itertuples():
                samples.setdefault(int(row.id), []).append((
                    row.latitude, row.longitude, row.depth_km,
                    pd.to_datetime(row.time, utc=True).timestamp()))
            record.update(status='complete', events=len(locations))
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError, OSError, ValueError) as exc:
            record.update(status='failed', error=f'{type(exc).__name__}: {exc}')
        trials.append(record)
        emit('Bootstrap trials', iteration, requested, record['status'])
        atomic_json(output / 'bootstrap_progress.json', {'requested': requested, 'trials': trials})
        print(f"[bootstrap-adapter] {iteration}/{requested}: {record['status']}", flush=True)
    success = sum(record['status'] == 'complete' for record in trials)
    errors = aggregate(samples, catalog, requested, stage.get('minimum_event_fraction', 0.8))
    csv_atomic(errors, output / 'event_errors.csv')
    columns = ['id', 'n_boot', 'bootstrap_requested', 'bootstrap_coverage', 'bootstrap_quality',
               'sigma_h_km', 'sigma_z_km', 'sigma_t_s']
    # Repeated runs replace error fields without creating _x/_y suffixes.
    clean = catalog.drop(columns=[column for column in columns if column != 'id' and column in catalog])
    csv_atomic(clean.merge(errors[columns], on='id', how='left', validate='one_to_one'),
               output / 'catalog_final_with_err.csv')
    passed = (success >= 3 and success / requested >= stage.get('minimum_success_fraction', 0.8)
              and errors['bootstrap_quality'].eq('ok').any())
    atomic_json(output / 'bootstrap_summary.json', {'status': 'complete' if passed else 'insufficient_coverage',
        'requested': requested, 'successful': success, 'success_fraction': success / requested,
        'initial_hypocenters': 'relative', 'initial_event_count': len(event_ids),
        'initial_event_file': initial_events.name,
        'usable_events': int(errors['bootstrap_quality'].eq('ok').sum()), 'trials': trials,
        'interpretation': 'within-pair observation resampling conditional on the existing event-pair network'})
    if not passed:
        raise ValueError('Bootstrap coverage is insufficient; diagnostics were saved')
