"""Shared, non-graphical operations for the graphical and terminal launchers."""
from __future__ import annotations
import copy
import csv
import json
import math
from pathlib import Path
import re
import tempfile
from launcher.core import assign, lookup, resolve_path
from launcher.output_location import output_problem, results_directory


def fields(mapping, prefix=''):
    for key, value in (mapping or {}).items():
        path = f'{prefix}.{key}' if prefix else key
        if isinstance(value, dict):
            yield from fields(value, path)
        else:
            yield path, value


def changes(bundle, basic, advanced):
    result = []
    for document, before, after in [('basic', bundle.basic, basic), ('advanced', bundle.advanced, advanced)]:
        old = dict(fields(before))
        for path, value in fields(after):
            if path not in old or old[path] != value:
                result.append((document, path, old.get(path), value))
    return result


def set_control(text, solver=None, use_cc=None):
    """Change only the native ISOLV / IDAT columns, retaining weighting rows."""
    from pyquakeloc.config.weighting import parse_hypodd
    parse_hypodd(text)
    lines = text.splitlines()
    indices = [i for i, row in enumerate(lines) if row.strip() and not row.lstrip().startswith('*')]
    for row, column, value in [(2, 1, {'svd': '1', 'lsqr': '2'}.get(solver)),
                               (0, 0, None if use_cc is None else ('3' if use_cc else '2'))]:
        if value is None:
            continue
        index = indices[row]
        spans = list(re.finditer(r'\S+', lines[index]))
        token = spans[column]
        lines[index] = lines[index][:token.start()] + value + lines[index][token.end():]
    return '\n'.join(lines) + '\n'


def set_parameter(basic, advanced, document, path, value):
    """Apply edits and keep the basic method and native control consistent."""
    target = basic if document == 'basic' else advanced
    if target is None:
        raise ValueError('This project has no advanced.yaml')
    # Prepare coupled changes before writing either value.
    control = None
    if document == 'basic' and path in ('methods.relative_solver', 'stages.cross_correlation'):
        if path == 'methods.relative_solver' and value not in ('lsqr', 'svd'):
            raise ValueError('methods.relative_solver must be lsqr or svd')
        if path == 'stages.cross_correlation' and not isinstance(value, bool):
            raise ValueError('stages.cross_correlation must be true or false')
        if advanced and advanced.get('relocate', {}).get('hypodd', {}).get('control'):
            control = set_control(advanced['relocate']['hypodd']['control'],
                                  solver=value if path.endswith('relative_solver') else None,
                                  use_cc=value if path.endswith('cross_correlation') else None)
    if document == 'advanced' and path == 'relocate.hypodd.control':
        from pyquakeloc.config.weighting import parse_hypodd
        parsed = parse_hypodd(value)
        basic['methods']['relative_solver'] = 'svd' if parsed['ISOLV'] == 1 else 'lsqr'
        basic['stages']['cross_correlation'] = parsed['IDAT'] in (1, 3)
    assign(target, path, value)
    if control is not None:
        advanced['relocate']['hypodd']['control'] = control


def edit_value(text, original):
    """Parse an explicitly edited value, retaining strings and checking types."""
    import yaml
    if isinstance(original, str) and '\n' not in original:
        return text
    value = yaml.safe_load(text)
    if original is not None:
        # Round-trip YAML values subclass Python containers and scalars.
        # Validate their data types rather than the parser's wrapper classes.
        expected = next((kind for kind in (bool, int, float, list, dict, str)
                         if isinstance(original, kind)), type(original))
        valid = isinstance(value, expected)
        if expected in (int, float):
            valid = isinstance(value, (int, float) if expected is float else int) and not isinstance(value, bool)
        if not valid:
            raise ValueError(f'Expected {expected.__name__}; received {type(value).__name__}')
    return value


def change_summary(before,after,limit=90):
    """Keep multiline control blocks out of the review page's summary rows."""
    if any(isinstance(v,str) and '\n' in v for v in (before,after)):
        old=len(str(before).splitlines());new=len(str(after).splitlines())
        return f'Text block changed ({old} -> {new} lines).'
    def brief(value):
        text=' '.join(str(value).split())
        return text if len(text)<=limit else text[:limit-3]+'...'
    return brief(before)+' -> '+brief(after)


def issue_field(message, basic, advanced):
    aliases = {'download.provider':'download.provider',
               'magnitude.response_file': 'inputs.response_file',
               'magnitude.response_download.provider': 'inputs.response_provider',
               'absolute.station_delays.file': 'velocity_model.station_delays_file',
               'associate.station_delays_file': 'velocity_model.station_delays_file',
               'velocity_model.manifest_file': 'velocity_model.file',
               'associate.station_file': 'inputs.station_file'}
    for source, target in aliases.items():
        if source in message:
            return 'basic', target
    candidates = [(d, p) for d, mapping in [('basic', basic), ('advanced', advanced)] for p, _ in fields(mapping)]
    for document, path in sorted(candidates, key=lambda item: len(item[1]), reverse=True):
        if path in message:
            return document, path
    return None, None


def inspect_project(bundle, basic, advanced, *, check_inputs=True):
    """Validate unsaved edits without building models or modifying the project."""
    from pyquakeloc.cli import validated
    issues = []
    control = (advanced or {}).get('relocate', {}).get('hypodd', {}).get('control')
    if control:
        try:
            from pyquakeloc.config.weighting import parse_hypodd
            parsed = parse_hypodd(control)
            solver = 'svd' if parsed['ISOLV'] == 1 else 'lsqr'
            use_cc = parsed['IDAT'] in (1, 3)
            if solver != basic['methods']['relative_solver'] or use_cc != basic['stages']['cross_correlation']:
                issues.append(dict(level='error', document='advanced', path='relocate.hypodd.control', message='Basic solver / cross-correlation settings disagree with native ISOLV / IDAT. Edit the basic method or native control to synchronize them.'))
        except (ValueError, KeyError, TypeError):
            pass  # Native syntax errors are reported by the normal validator.
    with tempfile.TemporaryDirectory(prefix='pyquakeloc-check-') as folder:
        config = bundle.export(Path(folder) / 'config', basic, advanced)
        try:
            validated(str(config), [], check_inputs)
        except (ValueError, OSError, KeyError, TypeError) as exc:
            for line in str(exc).splitlines():
                line = line.strip().removeprefix('- ').strip()
                if line and line != 'Invalid configuration:':
                    document, path = issue_field(line, basic, advanced)
                    issues.append(dict(level='error', document=document, path=path, message=line))
    if check_inputs:
        problem=output_problem(results_directory(basic,bundle.path.parent))
        if problem:
            issues.append(dict(level='error',document='basic',path='project.output_dir',message=problem))
        if basic['inputs']['mode'] == 'local':
            folder = resolve_path(basic['inputs']['waveform_dir'], bundle.path.parent)
            if not folder or not folder.is_dir():
                issues.append(dict(level='error', document='basic', path='inputs.waveform_dir', message=f'Waveform directory does not exist: {folder}'))
            else:
                # Check the requested daily files using the same SAC pattern as the pipeline.
                try:
                    from datetime import datetime, timedelta
                    start = datetime.fromisoformat(str(basic['region']['start_time']).replace('Z', '+00:00'))
                    end = datetime.fromisoformat(str(basic['region']['end_time']).replace('Z', '+00:00'))
                    pattern = (advanced or {}).get('pick', {}).get('sac_glob', '*.[HE]H?.sac')
                    missing = []
                    day = start
                    while day < end:
                        stamp = day.strftime('%Y%m%d')
                        if not next((folder / stamp).glob(pattern), None):
                            missing.append(stamp)
                        day += timedelta(days=1)
                    if missing:
                        issues.append(dict(level='error', document='basic', path='inputs.waveform_dir', message=f'No matching daily SAC input for {len(missing)} day(s): {", ".join(missing[:8])}. Pattern: {pattern}'))
                except (ValueError, TypeError):
                    pass  # The configuration validator reports invalid time settings.
        for key in ('station_file', 'picks_dir', 'model_cache_dir'):
            value = basic['inputs'].get(key)
            if value:
                path = resolve_path(value, bundle.path.parent)
                if not path.exists():
                    issues.append(dict(level='error', document='basic', path='inputs.' + key, message=f'Input does not exist: {path}'))
        picks = basic['inputs'].get('picks_dir')
        if picks:
            try:
                from datetime import datetime, timedelta
                folder = resolve_path(picks, bundle.path.parent)
                day = datetime.fromisoformat(str(basic['region']['start_time']).replace('Z', '+00:00'))
                end = datetime.fromisoformat(str(basic['region']['end_time']).replace('Z', '+00:00'))
                missing = []
                while day < end:
                    stamp = day.strftime('%Y%m%d')
                    if not (folder / stamp / 'picks.csv').is_file():missing.append(stamp)
                    day += timedelta(days=1)
                if missing:issues.append(dict(level='error', document='basic', path='inputs.picks_dir', message='Missing reused YYYYMMDD/picks.csv: ' + ', '.join(missing[:8])))
            except (TypeError, ValueError):pass
    if basic.get('region', {}).get('center') == {'latitude': 0.0, 'longitude': 0.0}:
        issues.append(dict(level='suggestion', document='basic', path='region.center.latitude', message='The template center is 0, 0; confirm the study region and regional velocity model.'))
    return issues


def result_summary(bundle, basic):
    """Read existing exports only; never export catalogs or create result files."""
    output = resolve_path(basic['project']['output_dir'], bundle.path.parent)
    run_id = basic['project'].get('run_id')
    run_folder = results_directory(basic,bundle.path.parent)
    if run_folder is None:
        raise ValueError('Choose a results folder in Output location.')
    latest = output / 'latest_run.json'
    record_path = run_folder / 'run.json'
    status = 'not_run'
    record = {}
    versioned = basic.get('versions',{}).get('enabled',True)
    try:
        if record_path.is_file() and (run_id or versioned or not latest.is_file()):
            status = json.loads(record_path.read_text()).get('status', 'unknown')
        elif latest.is_file():
            loaded = json.loads(latest.read_text())
            if not isinstance(loaded, dict):
                raise ValueError('Invalid latest run record')
            record = loaded
            if record.get('run_id') == run_id:
                status = record.get('status', 'unknown')
        if not isinstance(status, str):
            raise ValueError('Invalid run status')
    except (ValueError, OSError, TypeError, AttributeError):
        status = 'invalid_run_record'
    if versioned:
        from pyquakeloc.versions import STAGES,entries
        catalogs=[];fake={'project':{'output_dir':str(run_folder)}}
        for stage in STAGES:
            for row in entries(fake,stage):
                cfg=row['record'].get('resolved_config',{});path=None
                if stage=='associate' and cfg:path=Path(cfg['associate']['output_dir'])/'catalog_merged.csv'
                elif stage=='absolute' and cfg:path=Path(cfg['absolute']['output_file'])
                elif stage=='magnitude' and cfg:path=Path(cfg['magnitude']['output_file'])
                elif stage=='absolute_uncertainty' and cfg:path=Path(cfg['absolute_uncertainty']['output_catalog_file'])
                elif stage=='relocate' and cfg:path=Path(cfg['magnitude']['output_file'])
                elif stage=='bootstrap' and cfg:path=Path(cfg['bootstrap']['output_dir'])/'catalog_final_with_err.csv'
                if path and path.is_file():
                    with path.open(newline='',encoding='utf-8-sig') as stream:
                        reader=csv.DictReader(stream);rows=[r for r in reader if any(r.values())]
                    total=len(rows);count=total;kind='events'
                    if stage in ('relocate','bootstrap') and 'location_source' in (reader.fieldnames or []):
                        count=sum(r.get('location_source')=='relative' for r in rows);kind='relocated'
                    elif stage=='magnitude' and 'mag' in (reader.fieldnames or []):
                        count=0;kind='valid magnitudes'
                        for r in rows:
                            try:count+=math.isfinite(float(r.get('mag','')))
                            except (ValueError,TypeError):pass
                    catalogs.append(dict(stage=stage+'/'+row['name'],events=count,total_events=total,
                                         count_kind=kind,path=str(path),
                                         description=version_description(fake,stage,row['name'])))
        if status == 'not_run' and catalogs:
            status = 'saved_results'
        return dict(output=str(run_folder),run_folder=str(run_folder),status=status,catalogs=catalogs)
    folder = run_folder
    if not run_id and record.get('run_id'):
        try:
            candidate = (output / record['run_id']).resolve()
            if candidate.parent != output.resolve():
                raise ValueError('Invalid latest run path')
            folder, status = candidate, record.get('status', 'unknown')
        except (ValueError, TypeError):
            status = 'invalid_run_record'
    catalogs = []
    for name, filename in [('association', 'association.csv'), ('absolute', 'absolute.csv'),
                           ('relative', 'relative.csv'), ('combined', 'catalog.csv'),
                           ('uncertainty', 'catalog_with_uncertainty.csv')]:
        path = folder / filename
        if path.is_file():
            try:
                with path.open(newline='', encoding='utf-8-sig') as stream:
                    reader = csv.reader(stream)
                    next(reader, None)
                    events = sum(1 for row in reader if row)
                catalogs.append(dict(stage=name, events=events, path=str(path)))
            except (OSError, csv.Error) as exc:
                catalogs.append(dict(stage=name, events=None, path=str(path), error=str(exc)))
    return dict(output=str(output), run_folder=str(folder), status=status, catalogs=catalogs)


def version_description(config, stage, name):
    """Explain a saved input without loading waveforms or validating their hashes."""
    if name in ('auto', 'latest'):
        return 'Follow this run; otherwise use a compatible completed input.'
    try:
        folder=Path(config['project']['output_dir'])
        if stage in ('ct','cc'):
            row=json.loads((folder/'05_relocate'/name/'version.json').read_text())
            parts=['absolute/'+str(row.get('absolute_version','?'))]
            if row.get('ct_version'):parts.append('CT '+row['ct_version'])
            return ' | '.join(parts)
        from pyquakeloc.versions import receipt
        row=json.loads(receipt(config,stage,name).read_text());saved=row.get('resolved_config',{});exp=saved.get('_experiment',{})
        parts=[]
        if stage=='pick':parts.append(saved['pick'].get('seisbench',{}).get('model','picker'))
        if stage=='associate':parts.append(saved['associate']['engine'])
        if stage=='absolute':parts.append(saved['absolute']['engine'])
        if stage=='relocate':parts.append('SVD' if saved['relocate']['hypodd']['solution']['isolv']==1 else 'LSQR')
        if exp.get('note'):parts.append(exp['note'])
        if exp.get('sources'):parts.append('inputs: '+', '.join(k+'/'+v for k,v in exp['sources'].items()))
        if saved.get('region'):parts.append(str(saved['region']['start_time'])[:10])
        return ' | '.join(parts) or row.get('status','unknown')
    except (OSError,ValueError,KeyError,TypeError):
        return 'Details unavailable; use Check before running.'


def failure_details(stage_log, started_at=None):
    """Prefer the native solver cause over a nested subprocess traceback."""
    if not stage_log:
        return None
    stage_log=Path(stage_log)
    candidates=[stage_log.parent/name for name in ('hypodd.log','ph2dt.log','cross_correlation.log')]
    candidates.append(stage_log)
    reasons=[('SVD did not converge','SVD did not converge; inspect native controls and data conditioning.'),
             ('No module named','A required Python module could not be imported.'),
             ('MemoryError','The computation ran out of memory.'),
             ('No FDSN services could be discovered','The FDSN data service could not be reached.'),
             ('No data available for request','No data matched the requested date, region and channels.')]
    for path in candidates:
        if not path.is_file():continue
        if started_at is not None and path.stat().st_mtime<started_at:continue
        try:
            with path.open('rb') as handle:
                handle.seek(max(0,path.stat().st_size-16000));text=handle.read().decode('utf-8',errors='replace')
        except OSError:continue
        if 'Traceback (most recent call last):' in text:text=text[text.rfind('Traceback (most recent call last):'):]
        for marker,hint in reasons:
            if marker in text:return {'message':hint,'log':str(path),'tail':text}
    return None
