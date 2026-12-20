"""A small user configuration mapped onto the unchanged numerical stage settings."""
from __future__ import annotations
from copy import deepcopy
from pathlib import Path
import os
import re
import sys
from .common import ConfigError, read_yaml, deep_merge, _is_path_key
from .tracing import leaves
from .weighting import basic_hypodd_control
from pyquakeloc.picker_models import pretrained_name

FORMAT = 'pyquakeloc.project.1.2'
CODE_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = CODE_ROOT.parent
BASIC_KEYS = {
    'format': None,
    'project': {'name': None, 'output_dir': None, 'run_id': None},
    'inputs': {'mode': None, 'waveform_dir': None, 'station_file': None,
               'response_file': None, 'response_provider': None, 'picks_dir': None, 'model_cache_dir': None},
    'region': {'start_time': None, 'end_time': None, 'center': {'latitude': None, 'longitude': None},
               'search_radius_km': None, 'station_radius_km': None, 'depth_range_km': None},
    'velocity_model': {'file': None, 'station_delays_file': None, 'station_delay_version': None,
        'stages': {k:None for k in ('associate','absolute','relocate')}},
    'methods': {'picker': None, 'pretrained': None, 'association': None,
                'relative_solver': None, 'magnitude': None},
    'stages': {'magnitude': None, 'quality': None, 'relative': None,
               'cross_correlation': None, 'bootstrap': None},
    'download': {'provider': None, 'networks': None, 'channels': None},
    'versions': {'enabled':None, 'launcher': {'default_output':None, 'custom_stages':None, 'differential_version':None}, 'inputs': {k:None for k in ['download','pick','associate','absolute','magnitude','absolute_uncertainty','relocate','bootstrap','ct','cc']}, 'outputs': {k:None for k in ['download','pick','associate','absolute','magnitude','absolute_uncertainty','ct','cc','relocate','bootstrap']}, 'notes': {k:None for k in ['download','pick','associate','absolute','magnitude','absolute_uncertainty','ct','cc','relocate','bootstrap']}},
    'advanced': None,
}
# Values with a single owner in basic.yaml cannot silently reappear in advanced.yaml.
OWNED = {
    'project', 'region', 'velocity_model', 'pipeline', 'versions', 'download.enabled',
    'download.output_dir', 'download.provider', 'download.networks', 'download.channels',
    'pick.enabled', 'pick.engine', 'pick.input_dir', 'pick.output_dir',
    'pick.seisbench.model', 'pick.seisbench.pretrained', 'pick.seisbench.pretrained_cache_dir',
    'associate.enabled', 'associate.engine', 'associate.picks_dir', 'associate.output_dir',
    'associate.station_source', 'associate.station_file', 'associate.station_json_dir',
    'associate.station_delays_file', 'associate.pyocto.depth_range_km',
    'associate.gamma.depth_range_km', 'associate.gamma.velocity_model', 'associate.gamma.eikonal',
    'absolute.enabled', 'absolute.depth_range_km', 'absolute.station_delays.file',
    'absolute.station_delays.version', 'magnitude.enabled', 'magnitude.method',
    'magnitude.response_file', 'absolute_uncertainty.enabled', 'relocate.enabled',
    'relocate.cross_correlation.enabled',
    'bootstrap.enabled',
}


def _check_keys(values, allowed, source, prefix=''):
    if not isinstance(values, dict):
        raise ConfigError(f'{source}: {prefix or "configuration"} must be a mapping')
    for key, value in values.items():
        path = f'{prefix}.{key}' if prefix else key
        if key not in allowed:
            from difflib import get_close_matches
            hint = get_close_matches(str(key), allowed, n=1)
            raise ConfigError(f'{source}: unknown setting {path}' + (f'; did you mean {hint[0]}?' if hint else ''))
        if isinstance(allowed[key], dict):
            _check_keys(value, allowed[key], source, path)


def _path(value, parent):
    if value in (None, ''):
        return None
    if not isinstance(value, str):
        raise ConfigError('File and directory paths must be strings or null')
    p = Path(os.path.expandvars(os.path.expanduser(value)))
    return str((parent / p).resolve() if not p.is_absolute() else p.resolve())


def _advanced_paths(value, parent, key=''):
    if isinstance(value, dict):
        return {k: _advanced_paths(v, parent, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_advanced_paths(v, parent, key) for v in value]
    if isinstance(value, str) and _is_path_key(key):
        if key == 'python' and '/' not in value:
            return value
        if key == 'magnitude_file' and value == 'auto':
            return value
        return _path(value, parent)
    return value


def project_layers(path, association_engine=None):
    path = Path(path).resolve()
    basic = read_yaml(path)
    _check_keys(basic, BASIC_KEYS, path)
    if basic.get('format') != FORMAT:
        raise ConfigError(f'{path}: format must be {FORMAT}')
    required = ['project', 'inputs', 'region', 'velocity_model', 'methods', 'stages']
    for key in required:
        if key not in basic:
            raise ConfigError(f'{path}: missing {key}')
    parent = path.parent
    project, inputs, methods = basic['project'], basic['inputs'], basic['methods']
    methods = deepcopy(methods)
    if association_engine is not None:
        methods['association'] = association_engine
    model, region, switches = basic['velocity_model'], deepcopy(basic['region']), basic['stages']
    name = project.get('name')
    if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}', name):
        raise ConfigError('project.name must be a directory-safe name (letters, numbers, dot, underscore, hyphen)')
    if not project.get('output_dir'):
        raise ConfigError('project.output_dir is required')
    if inputs.get('mode') not in ('local', 'fdsn'):
        raise ConfigError('inputs.mode must be local or fdsn')
    if inputs['mode'] == 'local' and not inputs.get('waveform_dir'):
        raise ConfigError('inputs.waveform_dir is required for local waveform input')
    if not model.get('file'):
        raise ConfigError('velocity_model.file is required')
    try:
        weights=pretrained_name(methods.get('picker'),methods.get('pretrained','auto'))
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    if methods.get('association') not in ('pyocto', 'gamma'):
        raise ConfigError('methods.association must be pyocto or gamma')
    if methods.get('relative_solver') not in ('lsqr', 'svd'):
        raise ConfigError('methods.relative_solver must be lsqr or svd')
    if methods.get('magnitude', 'local_magnitude') not in ('local_magnitude', 'duration_magnitude'):
        raise ConfigError('methods.magnitude must be local_magnitude or duration_magnitude')
    for key, value in switches.items():
        if not isinstance(value, bool):
            raise ConfigError(f'stages.{key} must be true or false')
    enabled = lambda key, default=False: switches.get(key, default)
    if enabled('bootstrap') and not enabled('relative', True):
        raise ConfigError('Bootstrap requires stages.relative=true')
    if enabled('cross_correlation') and not enabled('relative', True):
        raise ConfigError('Cross-correlation requires stages.relative=true')
    for key in ['start_time', 'end_time', 'center', 'search_radius_km', 'depth_range_km']:
        if key not in region:
            raise ConfigError(f'region.{key} is required')
    region.update(name=name, code=name)
    region.setdefault('station_radius_km', region['search_radius_km'])
    output = _path(project['output_dir'], parent)
    waveform = _path(inputs.get('waveform_dir'), parent)
    data_dir = str(Path(waveform).parent) if waveform else output
    waveform = waveform or 'output/00_download'
    station = _path(inputs.get('station_file'), parent)
    picks = _path(inputs.get('picks_dir'), parent)
    manifest = _path(model['file'], parent)
    from pyquakeloc.versions import DEFAULT_VERSION
    versions = {key: value for key, value in basic.get('versions', {}).items() if key != 'launcher'}
    if 'outputs' in versions:
        versions = {**versions, 'outputs': {stage: DEFAULT_VERSION if name == 'new' else name
                                            for stage, name in versions['outputs'].items()}}
    values = {
        'project': {'name': name, 'root': str(CODE_ROOT), 'data_dir': data_dir,
                    'output_dir': output, 'cache_dir': str(Path(output) / '.cache'), 'run_id': project.get('run_id')},
        'runtime': {'python': sys.executable},
        'versions': versions,
        'region': region,
        'velocity_model': {'manifest_file': manifest,
                           'station_delays_file': _path(model.get('station_delays_file'), parent),
                           'station_delay_version': model.get('station_delay_version', 'none')},
        'download': {'enabled': inputs['mode'] == 'fdsn', 'output_dir': waveform, 'reuse_existing': inputs['mode'] == 'local'},
        'pick': {'enabled': picks is None, 'engine': 'seisbench',
                 'seisbench': {'model': methods['picker'], 'pretrained': weights,
                              'cache_dir': str(Path(output) / '.cache/seisbench'),
                              'pretrained_cache_dir': _path(inputs.get('model_cache_dir'), parent)}},
        'associate': {'enabled': True, 'engine': methods['association'],
                      'station_source': 'stationdat' if station else 'sac', 'station_file': station},
        'absolute': {'enabled': True},
        'magnitude': {'enabled': enabled('magnitude', True),
                      'method': methods.get('magnitude', 'local_magnitude'),
                      'response_file': _path(inputs.get('response_file'), parent)},
        'absolute_uncertainty': {'enabled': enabled('quality', True)},
        'relocate': {'enabled': enabled('relative', True),
                     'cross_correlation': {'enabled': enabled('cross_correlation')},
                     'hypodd': {'control': basic_hypodd_control(methods['relative_solver'], enabled('cross_correlation'))}},
        'bootstrap': {'enabled': enabled('bootstrap')},
    }
    if picks:
        values['associate']['picks_dir'] = picks
    values['download'].update(basic.get('download', {}))
    if inputs['mode'] == 'fdsn' and not basic.get('download', {}).get('provider'):
        raise ConfigError('download.provider is required in fdsn mode. Open Download > FDSN service and enter a service name or base URL.')
    stage_types={}
    for stage,selection in model.get('stages',{}).items():
        if selection not in ('shared','0d','1d'):
            raise ConfigError('velocity_model.stages.'+stage+' must be shared, 0d or 1d')
        stage_types[stage]=selection
    values['velocity_model']['stage_types']=stage_types
    advanced = basic.get('advanced', 'advanced.yaml')
    advanced_path = Path(_path(advanced, parent)) if advanced else None
    layers = [(path, values)]
    if advanced_path is not None and advanced_path.exists():
        tuning = read_yaml(advanced_path)
        for key, _ in leaves(tuning):
            if any(key == owner or key.startswith(owner + '.') for owner in OWNED):
                raise ConfigError(f'{advanced_path}: {key} belongs to basic.yaml; remove the duplicate setting')
            if _is_path_key(key.rsplit('.', 1)[-1]) and key != 'runtime.python' and not key.startswith('runtime.'):
                raise ConfigError(f'{advanced_path}: stage input/output paths are managed automatically; use basic.yaml')
        layers.append((advanced_path, _advanced_paths(tuning, advanced_path.parent)))
    elif advanced_path is not None and 'advanced' in basic:
        raise ConfigError(f'Advanced configuration not found: {advanced_path}; use advanced: null for defaults')
    if 'response_provider' in inputs:
        # Retain the advanced provider as a fallback for older projects.
        layers.append((path, {'magnitude': {'response_download': {'provider': inputs['response_provider']}}}))
    return layers
