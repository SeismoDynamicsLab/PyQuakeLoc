"""Stage receipts detect stale or tampered upstream artifacts across partial runs."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pyquakeloc.contracts import atomic_json, dates, digest_file, waveform_files


def config_digest(config, stage):
    root = Path(config['project']['root'])
    modules = {
        'download': ['engines/1_download'],
        'pick': ['adapters/picking.py', 'seisbench_runner.py', 'engines/2_pick'],
        'associate': ['adapters/association.py', 'association_runner.py', 'gamma_runner.py', 'gamma_quality.py', 'engines/3_associate'],
        'absolute': ['absolute_runner.py', 'engines/4_absolute'],
        'magnitude': ['adapters/magnitude.py', 'adapters/quality.py', 'catalog_io.py', 'engines/6_magnitude'],
        'absolute_uncertainty': ['adapters/quality.py', 'engines/4_absolute/analyze_uncertainty.py'],
        'relocate': ['adapters/relocation.py', 'catalog_io.py', 'relocation_output.py', 'hypodd_adapter.py', 'hypodd_runner.py', 'hypodd_compat.py', 'cc_runner.py', 'ph2dt_runner.py', 'ph2dt_memory.py', 'engines/5_relocate'],
        'ct': ['differential_stage.py', 'catalog_io.py', 'ph2dt_runner.py', 'ph2dt_memory.py', 'engines/5_relocate'],
        'cc': ['differential_stage.py', 'catalog_io.py', 'cc_runner.py', 'engines/5_relocate/dd/cc.py'],
        'bootstrap': ['bootstrap_adapter.py', 'hypodd_adapter.py', 'hypodd_runner.py', 'hypodd_compat.py', 'relocation_output.py', 'engines/5_relocate', 'engines/7_bootstrap'],
    }
    implementation = []
    for item in ['contracts.py', *(['model_spec.py','model_assets.py','uniform_model.py'] if stage in ('associate','absolute','relocate') else []), *modules[stage]]:
        path = root / item
        implementation.extend(path.rglob('*.py') if path.is_dir() else [path] if path.is_file() else [])
    import inspect
    from pyquakeloc import pipeline
    builders={name:hashlib.sha256(inspect.getsource(getattr(pipeline,name)).encode()).hexdigest() for name in ('stage_environment','commands_for','quality_command','_csv')}
    scope = {'command_builders':builders,'stage': config[stage], 'region': config['region'],
             'runtime': config['runtime'] if stage == 'pick' else {'python': config['runtime']['python']},
             'integration_source': {str(p.relative_to(root)): digest_file(p) for p in implementation if '__pycache__' not in p.parts},
             'selected_inputs': config.get('_experiment', {}).get('sources', {})}
    if stage=='magnitude':
        scope['response_acquisition']={k:config.get('_experiment',{}).get(k) for k in ('response_source','response_source_sha256','response_provider')}
    if stage=='relocate':
        scope['differential_inputs']={kind:config.get('_experiment',{}).get(kind+'_selection') for kind in ('ct','cc')}
    if stage in {'associate', 'absolute', 'relocate'}:
        from pyquakeloc.model_spec import stage_model
        scope['velocity_model'] = stage_model(config,stage)
    return hashlib.sha256(json.dumps(scope, sort_keys=True, default=str).encode()).hexdigest()


def receipt_path(config, stage):
    if config.get('_experiment'):
        from pyquakeloc.versions import receipt, version_of
        return receipt(config, stage, version_of(config, stage))
    return Path(config['project']['output_dir']) / 'manifests' / (stage + '.json')


def snapshot(paths):
    result = {}
    for path in paths:
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(f'Pipeline artifact is missing: {path}')
        result[str(path)] = digest_file(path)
    return result


def stations(config):
    return [Path(config['absolute']['stations_dir']) / date / 'station.dat'
            for date in dates(config)
            if (Path(config['absolute']['stations_dir']) / date / 'station.dat').exists()]


def inputs(config, stage):
    r, a, m = config['relocate'], config['absolute'], config['magnitude']
    catalog = a['output_file'] if a['enabled'] else r['catalog_input']
    if stage == 'download':
        return []
    if stage == 'pick':
        return list(waveform_files(config, directory=config['pick']['input_dir'], pattern=config['pick']['sac_glob']))
    if stage == 'associate':
        from pyquakeloc.model_spec import stage_model
        model=stage_model(config,'associate')
        result = [model['travel_time_file'], model.get('manifest_file',model['travel_time_file']),
                  *[Path(config['associate']['picks_dir']) / date / 'picks.csv' for date in dates(config)]]
        if config['associate'].get('station_delays_file'):
            result.append(config['associate']['station_delays_file'])
        if config['associate']['station_source'] == 'stationdat':
            result.append(config['associate']['station_file'])
        if config['associate']['station_source'] == 'sac':
            result.extend(waveform_files(config))
        if config['associate']['station_source'] == 'json':
            result.extend(sorted(Path(config['associate']['station_json_dir']).rglob('*.json')))
        return result
    if stage == 'absolute':
        from pyquakeloc.model_spec import stage_model
        model=stage_model(config,'absolute')
        models = [a.get('travel_time_file') or model['travel_time_file'], model.get('manifest_file',model['travel_time_file'])]
        models += [p for p in (a['station_delays'].get('file'),
                   a.get('hypoinverse', {}).get('layer_model_file'),
                   a.get('hypoinverse', {}).get('gradient_table_file')) if p]
        return [a['catalog_file'], a['assignments_file'], *stations(config), *models]
    if stage == 'magnitude':
        return [catalog, r['assignments_input'], m['response_file'], *stations(config),
                *waveform_files(config, directory=m['waveform_dir'])]
    if stage == 'absolute_uncertainty':
        return [config['absolute_uncertainty']['input_file']]
    if stage in ('ct', 'cc'):
        result = [catalog, r['assignments_input'], *stations(config)]
        if stage == 'ct':
            result += [r['hypodd']['ph2dt_input'],r['hypodd']['run_input_template'],r['hypodd']['relocation_input']]
        else:
            result.append(Path(config['ct']['work_dir'])/'dte.ct')
            result.extend(waveform_files(config,directory=r['waveform_dir']))
            magnitude = r['cross_correlation'].get('magnitude_file')
            if magnitude == 'auto':
                magnitude = m['output_file'] if m['enabled'] else None
            if magnitude and Path(magnitude).is_file():
                result.append(magnitude)
        return result
    if stage == 'relocate':
        from pyquakeloc.model_spec import stage_model
        model=stage_model(config,'relocate')
        result = [catalog, r['assignments_input'], *stations(config), model['source_profile_file'],model.get('manifest_file',model['source_profile_file'])]
        if r['cross_correlation']['enabled']:
            result.extend(waveform_files(config, directory=r['waveform_dir']))
        if m['enabled']:
            result.append(config.get('_experiment', {}).get('magnitude_input', m['output_file']))
        from pyquakeloc.differential_versions import DIFFERENTIAL_FILES
        for kind in ('ct','cc'):
            if kind in config.get('_experiment', {}).get('sources', {}):
                result.extend(Path(config[kind]['work_dir'])/name for name in DIFFERENTIAL_FILES[kind])
        return result
    if stage == 'bootstrap':
        work = Path(config['bootstrap']['relocation_dir'])
        import pandas as pd
        if pd.read_csv(config['bootstrap']['catalog_file']).empty:
            return [config['bootstrap']['catalog_file']]
        result = [config['bootstrap']['catalog_file'], work / 'dte.ct', work / 'event.dat',
                  work / 'hypoDD.inp', work / 'hypoDD.reloc', work / 'station.dat']
        if (work / 'event_aliases.json').is_file():
            result.append(work / 'event_aliases.json')
        if r['cross_correlation']['enabled']:
            result.append(work / 'dte.cc')
        return result
    raise ValueError(stage)


def outputs(config, stage):
    if stage == 'download':
        return [Path(config['download']['output_dir']) / date / 'download_manifest.json' for date in dates(config)]
    if stage == 'pick':
        return [Path(config['pick']['output_dir']) / date / 'picks.csv' for date in dates(config)]
    if stage == 'associate':
        base = Path(config['associate']['output_dir'])
        return [base / 'catalog_merged.csv', base / 'assignments_merged.csv', *stations(config)]
    if stage == 'absolute':
        return [config['absolute']['output_file']]
    if stage == 'magnitude':
        return [config['magnitude']['output_file']]
    if stage == 'absolute_uncertainty':
        return [config['absolute_uncertainty']['output_catalog_file']]
    if stage in ('ct','cc'):
        from pyquakeloc.differential_versions import DIFFERENTIAL_FILES
        work=Path(config[stage]['work_dir'])
        return [work / name for name in DIFFERENTIAL_FILES[stage]]
    if stage == 'relocate':
        work=Path(config['relocate']['work_dir'])
        result = [work / 'hypoDD.reloc']
        if config.get('_experiment'):
            result += [work/name for name in ('dte.ct','event.dat','hypoDD.inp','differential_inputs.json') if (work/name).is_file()]
            if config['relocate']['cross_correlation']['enabled'] and (work/'dte.cc').is_file():result.append(work/'dte.cc')
        if Path(config['magnitude']['output_file']).exists():
            result.append(config['magnitude']['output_file'])
        return result
    if stage == 'bootstrap':
        return [Path(config['bootstrap']['output_dir']) / 'catalog_final_with_err.csv']
    raise ValueError(stage)


def verify(config, stage, _cache=None):
    cache = {} if _cache is None else _cache
    path = receipt_path(config, stage)
    if str(path) in cache:return cache[str(path)]
    if not path.exists():return False
    record = json.loads(path.read_text())
    if record.get('status') != 'complete':
        raise ValueError(f'{stage} input is {record.get("status", "unknown")}; run that version first.')
    # Inputs are verified against their own frozen settings, not the current
    # editor's settings for another experiment.
    saved = record.get('resolved_config')
    effective = saved if saved and config.get('_experiment', {}).get('stage') != stage else config
    if record.get('config_sha256') != config_digest(effective, stage):
        raise ValueError(f'{stage} parameters or implementation differ from this completed version. Select it as an input, or create a new output version.')
    for dependency in dependencies(effective, stage):
        if not verify(effective, dependency, cache):
            raise ValueError(f'Missing {dependency} receipt for {stage}.')
    for kind in ('inputs', 'outputs'):
        expected = record.get(kind, {})
        if snapshot(expected) != expected:
            raise ValueError(f'{stage} {kind} changed; select another valid version or recompute it.')
    if snapshot(inputs(effective, stage)) != record.get('inputs', {}):
        raise ValueError(f'{stage} input selection or file set changed.')
    cache[str(path)] = True
    return True


def dependencies(config, stage):
    if config.get('_experiment', {}).get('stage') == stage:
        return list(config['_experiment'].get('sources', {}))
    mapping = {'download': [], 'pick': ['download'], 'associate': ['pick'],
               'absolute': ['associate'], 'magnitude': ['absolute' if config['absolute']['enabled'] else 'associate'],
               'absolute_uncertainty': ['absolute'],
               'relocate': ['absolute' if config['absolute']['enabled'] else 'associate'],
               'bootstrap': ['relocate']}
    if stage == 'relocate' and config['magnitude']['enabled']:
        mapping[stage].append('magnitude')
    if stage == 'relocate' and config['absolute_uncertainty']['enabled']:
        mapping[stage].append('absolute_uncertainty')
    return [name for name in mapping[stage] if config[name]['enabled']]


def complete(config, stage, before, verified):
    hashes = snapshot(outputs(config, stage))
    from datetime import datetime, timezone
    record = {'status': 'complete', 'schema_version': 2, 'resolved_config': config,
              'completed_at': datetime.now(timezone.utc).isoformat(),
              'config_sha256': config_digest(config, stage),
              'inputs': {path: hashes.get(path, digest) for path, digest in before.items()},
              'original_inputs': before, 'outputs': hashes, 'verified_upstream': verified,
              'external_inputs_allowed': True}
    if stage=='relocate' and config.get('_experiment'):
        path=Path(config['relocate']['work_dir'])/'differential_inputs.json'
        if path.exists():record['differential_inputs']=json.loads(path.read_text())
    atomic_json(receipt_path(config, stage), record)
    # Quality annotation and relocation intentionally enrich the magnitude CSV.
    # Advance only this shared output's receipt, retaining its original digest.
    magnitude_path = str(config['magnitude']['output_file'])
    if stage in {'absolute_uncertainty', 'relocate'} and not config.get('_experiment') and Path(magnitude_path).is_file():
        for owner in ('magnitude', 'relocate'):
            if owner == stage:
                continue
            path = receipt_path(config, owner)
            if path.exists():
                old = json.loads(path.read_text())
                if old.get('status') == 'complete' and magnitude_path in old.get('outputs', {}):
                    old.setdefault('original_outputs', dict(old['outputs']))
                    old['outputs'][magnitude_path] = digest_file(magnitude_path)
                    if magnitude_path in old.get('inputs', {}):
                        old['inputs'][magnitude_path] = digest_file(magnitude_path)
                    old.setdefault('postprocessed_by', []).append(stage)
                    atomic_json(path, old)
