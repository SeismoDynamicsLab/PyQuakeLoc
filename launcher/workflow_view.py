"""Workflow choices and concise summaries shared by both interactive interfaces."""
from datetime import datetime

from launcher.core import STAGE_NAMES, named_input_version, resolve_path

DATA_SOURCES = {
    'local': 'Local waveforms',
    'fdsn': 'Download via FDSN',
    'picks': 'Existing picks',
}
RUN_TASKS = {
    'custom': 'Choose stages',
    'solver': 'Rerun hypoDD only',
    'bootstrap': 'Run Bootstrap',
}
TASK_HELP = {
    'solver': 'Use saved catalogs and differential times. Run the solver only.',
    'bootstrap': 'Use a saved relative location catalog to estimate uncertainty.',
    'custom': 'Choose the first and last steps yourself.',
}
SHORT_STAGE = {
    'download': 'Waveforms', 'pick': 'Picking', 'associate': 'Association',
    'absolute': 'Absolute location', 'magnitude': 'Magnitude',
    'absolute_uncertainty': 'Location quality', 'ct': 'CT', 'cc': 'CC',
    'relocate': 'Relative location', 'bootstrap': 'Bootstrap',
}


def data_source(basic):
    return 'picks' if basic['inputs'].get('picks_dir') else basic['inputs']['mode']


def suggested_run_range(basic):
    source = basic['inputs']['mode']
    start = 'download' if source == 'fdsn' else 'associate' if data_source(basic) == 'picks' else 'pick'
    stages = basic['stages']
    if stages.get('relative', True):
        last = 'relocate'
    elif stages.get('quality', True):
        last = 'absolute_uncertainty'
    elif stages.get('magnitude', True):
        last = 'magnitude'
    else:
        last = 'absolute'
    return start, last


def task_range(task):
    if task == 'solver':
        return 'relocate', 'relocate'
    if task == 'bootstrap':
        return 'bootstrap', 'bootstrap'
    raise ValueError(f'Unknown run task: {task}')


def task_problem(task, basic):
    stages = basic['stages']
    if task in ('solver', 'bootstrap') and not stages.get('relative', True):
        return 'Enable Relative location in Basic settings to use this task.'
    if task == 'bootstrap' and not stages.get('bootstrap'):
        return 'Enable Bootstrap in Basic settings to use this task.'
    return ''


def input_summary(rows, settings, available):
    from launcher.core import run_version_inputs

    selected, missing = [], []
    for stage in run_version_inputs(rows):
        choices = available.get(stage, [])
        name = named_input_version(settings['inputs'][stage], choices)
        text = f'{SHORT_STAGE[stage]} {name}'
        selected.append(text)
        if name not in choices:
            missing.append(text)
    return ' · '.join(selected), missing


def output_summary(rows, settings):
    if not rows:
        return ''
    if len(rows) == 1:
        stage = rows[0][0]
        return f"{SHORT_STAGE[stage]} {settings['outputs'][stage]}"
    versions = {settings['outputs'][stage] for stage, _ in rows}
    if len(versions) == 1:
        return f'{len(rows)} stages in {next(iter(versions))}'
    return ' · '.join(f"{SHORT_STAGE[stage]} {settings['outputs'][stage]}" for stage, _ in rows)


def results_label(folder, package):
    if folder is None:
        return ''
    return str(folder.relative_to(package)) if folder.is_relative_to(package) else str(folder)


def route_text(first, last):
    if first == last:
        return STAGE_NAMES[first]
    return f'{STAGE_NAMES[first]} → {STAGE_NAMES[last]}'


def input_coverage(basic, advanced, config_dir):
    """Check that the selected dates contain the expected files without opening SAC."""
    from pyquakeloc.contracts import dates

    source = data_source(basic)
    if source == 'fdsn':
        provider = str(basic['download'].get('provider') or '').strip()
        if provider:
            return f'Waveforms will be requested from {provider}.'
        return 'Choose a service to download waveforms.'
    key = 'picks_dir' if source == 'picks' else 'waveform_dir'
    folder = resolve_path(basic['inputs'].get(key), config_dir)
    if folder is None or not folder.is_dir():
        return 'Choose the folder that contains the YYYYMMDD subfolders.'
    region = basic['region']
    try:
        start = datetime.fromisoformat(str(region['start_time']).replace('Z', '+00:00'))
        end = datetime.fromisoformat(str(region['end_time']).replace('Z', '+00:00'))
        if start >= end:
            raise ValueError
        config = {'region': {'start_time': start.isoformat(), 'end_time': end.isoformat()}}
        pattern = (advanced or {}).get('pick', {}).get('sac_glob', '*.[HE]H?.sac')
        match = (lambda day: (day / 'picks.csv').is_file()) if source == 'picks' else (
            lambda day: any(path.is_file() for path in day.glob(pattern)))
        expected = list(dates(config))
        found = sum(match(folder / stamp) for stamp in expected)
    except (ValueError, TypeError):
        return 'Set a valid start and end time to check coverage.'
    except OSError:
        return 'The selected folder could not be read.'
    kind = 'picks' if source == 'picks' else 'waveform'
    if not found:
        return f'No matching {kind} files in the selected {len(expected)} UTC day(s).'
    text = f'Found {kind} files for {found} of {len(expected)} selected UTC day(s).'
    return text + (' Picking will be skipped.' if source == 'picks' else '')


def model_name(basic, config_dir):
    from launcher.core import read_document

    try:
        path = resolve_path(basic['velocity_model']['file'], config_dir)
        model = read_document(path)
        mode = model.get('model', {}).get('type', '')
        model_id = model.get('model', {}).get('id', path.stem)
        return f'{mode.upper()} · {model_id}' if mode else model_id
    except (OSError, ValueError, AttributeError, TypeError):
        return 'Select a readable velocity model file'
