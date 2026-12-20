"""Run the package's existing CT and CC engines as separate versioned steps."""
from __future__ import annotations

import copy
from pathlib import Path
from shutil import copyfile
from time import monotonic

import pandas as pd

from pyquakeloc import provenance
from pyquakeloc.adapters.common import save_config
from pyquakeloc.adapters.relocation import normalize_legacy_events
from pyquakeloc.catalog_io import prepare, solver_event_ids
from pyquakeloc.config.weighting import parse_ph2dt
from pyquakeloc.contracts import atomic_json, csv_atomic, load_module, waveform_view
from pyquakeloc.ph2dt_memory import pairing_allocation, pairing_budget
from pyquakeloc.pipeline import stage_environment
from pyquakeloc.user_io import run_with_progress

LABELS = {'ct': 'CT differential times', 'cc': 'CC differential times'}


def run_native(command, cwd, env, log, label):
    print(f'  Log: {log}', flush=True)
    with log.open('w', encoding='utf-8') as output:
        run_with_progress(list(map(str, command)), cwd=cwd, env=env, output=output,
                          label=label, started=monotonic())


def make_ct(config, work, root, env, counts, legacy):
    settings = config['relocate']['hypodd']
    maximum = config['ct']['settings']['allocation_gb']
    atomic_json(work / 'ph2dt_memory_budget.json',
                {**counts, **pairing_allocation(counts), 'maximum_gib': maximum})
    pairing_budget(counts, maximum)
    helper = load_module(root, 'engines/5_relocate/run_relocate.py', 'integration_ct_helper')
    ph2dt = work / 'ph2dt.inp'
    helper.write_ph2dt_input(Path(settings['ph2dt_input']), ph2dt, parse_ph2dt(settings['ph2dt']))
    copyfile(legacy, work / 'phase_legacy.dat')
    copyfile(settings['relocation_input'], work / 'hypoDD.inp')
    lines = ph2dt.read_text().splitlines()
    rows = [index for index, line in enumerate(lines) if line.strip() and not line.lstrip().startswith('*')]
    lines[rows[0]], lines[rows[1]] = 'station.dat', 'phase_legacy.dat'
    ph2dt.write_text('\n'.join(lines) + '\n')
    run_input = work / 'run_relocate.inp'
    helper.write_run_input(Path(settings['run_input_template']), run_input, work, work, work / '.ph2dt')
    run_native([config['runtime']['python'], root / 'ph2dt_runner.py', '--engine-root', root, run_input],
               work, env, work / 'ph2dt.log', 'ph2dt pairing')
    source = config['absolute']['output_file'] if config['absolute']['enabled'] else config['relocate']['catalog_input']
    catalog = solver_event_ids(config, pd.read_csv(source), column='idx')
    for name in ('event.dat', 'event.sel'):
        normalize_legacy_events(work / name, catalog)


def make_cc(config, work, root, env, aliases):
    copyfile(Path(config['ct']['work_dir']) / 'dte.ct', work / 'dte.ct')
    effective = copy.deepcopy(config)
    stage = effective['relocate']
    stage['waveform_dir'] = str(waveform_view(config, work / '.integration/cc_waveforms',
                                            directory=stage['waveform_dir'], aliases=aliases))
    settings = stage['cross_correlation']
    if settings.get('magnitude_file') == 'auto':
        settings['magnitude_file'] = config['magnitude']['output_file'] if config['magnitude']['enabled'] else None
    magnitude = settings.get('magnitude_file')
    if magnitude and Path(magnitude).is_file():
        mapped = solver_event_ids(config, pd.read_csv(magnitude))
        csv_atomic(mapped, work / 'cc_magnitudes.csv')
        settings['magnitude_file'] = str(work / 'cc_magnitudes.csv')
    path = save_config(effective, work / '.cc_config.yaml')
    env.update(SEISLOC_CONFIG=str(path), SEISLOC_WAVEFORM_DIR=stage['waveform_dir'])
    (work / 'dte.cc').unlink(missing_ok=True)
    run_native([config['runtime']['python'], root / 'cc_runner.py'],
               root, env, work / 'cross_correlation.log', 'Cross-correlation')
    output = work / 'dte.cc'
    if not output.is_file() or not output.stat().st_size:
        raise ValueError('Cross correlation yielded no links. See cross_correlation.log.')


def run(config, path, kind):
    label = LABELS[kind]
    print(f'[1/1] {label} | started', flush=True)
    start = monotonic()
    root = Path(config['project']['root'])
    work = Path(config[kind]['work_dir'])
    try:
        before = provenance.snapshot(provenance.inputs(config, kind))
        counts, aliases, legacy = prepare(config, relocation=True)
        if counts['events'] == 0:
            raise ValueError('The selected catalog has no events for differential-time calculation.')
        env = stage_environment(config, path)
        if kind == 'ct':
            make_ct(config, work, root, env, counts, legacy)
        else:
            make_cc(config, work, root, env, aliases)
        provenance.complete(config, kind, before, config['_experiment']['sources'])
    except BaseException:
        info = {'status': 'failed', 'resolved_config': config,
                'config_sha256': provenance.config_digest(config, kind)}
        atomic_json(provenance.receipt_path(config, kind), info)
        raise
    print(f'[1/1] {label} | completed in {monotonic() - start:.1f}s', flush=True)
