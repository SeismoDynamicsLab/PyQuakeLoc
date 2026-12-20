"""Environment diagnostics and portable result summaries."""
from pathlib import Path
import json
import subprocess
import sys

from pyquakeloc.contracts import atomic_json
from pyquakeloc.pipeline import STAGES


def doctor(config):
    from pyquakeloc.config import path_errors
    packages = ['numpy', 'pandas', 'scipy', 'yaml', 'jsonschema', 'obspy', 'pyproj']
    if config['associate']['enabled']:
        packages += ['pyocto', 'pyrocko'] if config['associate']['engine'] == 'pyocto' else ['gamma']
    if config['relocate']['enabled'] or config['bootstrap']['enabled']:
        packages += ['utm']
    script = ('import importlib.util,json,sys; '
              'print(json.dumps({"python":sys.executable,"version":sys.version,'
              '"modules":{m:importlib.util.find_spec(m) is not None for m in ' + repr(packages) + '}}))')
    checks = {}
    def check(name, command):
        try:
            result = subprocess.run(command + ['-c', script], capture_output=True, text=True, timeout=60)
            if result.returncode:
                checks[name] = {'error': result.stderr[-3000:]}
            else:
                checks[name] = json.loads(result.stdout.strip().splitlines()[-1])
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            checks[name] = {'error': str(exc)}
    check('runtime', [config['runtime']['python']])
    if config['pick']['enabled']:
        if config['pick']['engine'] == 'seisbench':
            packages[:] = ['seisbench', 'torch', 'obspy']
            # Rebuild the script for the picker interpreter/environment.
            script = ('import importlib.util,json,sys;print(json.dumps({"python":sys.executable,'
                      '"modules":{m:importlib.util.find_spec(m) is not None for m in ' + repr(packages) + '}}))')
            env = config['runtime'].get('seisbench_environment')
            check('picker', ['conda', 'run', '--no-capture-output', '-n', env, 'python'] if env
                  else [config['runtime']['python']])
        else:
            checks['picker'] = {'note': 'PhaseNet is external; verify its checkpoint and TensorFlow environment separately.'}
    errors = path_errors(config)
    ok = not errors and all('error' not in item and all(item.get('modules', {}).values())
                            for item in checks.values())
    return {'ok': ok, 'checks': checks, 'path_errors': errors,
            'note': 'Imports and paths only; waveform coverage and response epochs are checked when running. Model weights may require first-use network access.'}


def report(config):
    import pandas as pd
    from pyquakeloc.provenance import receipt_path
    stages = {}
    for stage in STAGES:
        receipt = receipt_path(config, stage)
        saved = json.loads(receipt.read_text()) if receipt.is_file() else {}
        stages[stage] = {'enabled': config[stage]['enabled'],
                         'status': saved.get('status', 'not_run'),
                         'receipt': str(receipt)}
    catalogs = {}
    for name, path in (
        ('association', Path(config['associate']['output_dir']) / 'catalog_merged.csv'),
        ('absolute', Path(config['absolute']['output_file'])),
        ('relocated', Path(config['magnitude']['output_file'])),
        ('final', Path(config['bootstrap']['output_dir']) / 'catalog_final_with_err.csv')):
        if not path.is_file():
            continue
        frame = pd.read_csv(path)
        row = {'path': str(path), 'events': len(frame)}
        for field in ('location_source', 'quality_grade', 'uncertainty_status'):
            if field in frame:
                row[field] = frame[field].fillna('missing').value_counts().to_dict()
        if 'converged' in frame:
            row['converged'] = int(frame.converged.astype(str).str.lower().eq('true').sum())
        if 'mag' in frame:
            row['valid_magnitudes'] = int(pd.to_numeric(frame.mag, errors='coerce').notna().sum())
        catalogs[name] = row
    from pyquakeloc.user_io import export_catalogs
    exports = export_catalogs(config)
    result = {'exports': exports, 'project': config['project']['name'], 'stages': stages, 'catalogs': catalogs,
              'warning': 'Completed stages and bootstrap precision do not establish absolute location accuracy. Inspect convergence, quality flags and independent references.'}
    output = Path(config['project']['output_dir']) / 'report.json'
    atomic_json(output, result)
    lines = [f"PyQuakeLoc {config['project']['name']}", f"Run: {config['project']['output_dir']}", '']
    lines.extend(f"{name}: {value['status']}" for name, value in stages.items())
    lines.append('')
    lines.extend(f'{name}: {path}' for name, path in exports.items())
    (output.parent / 'summary.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'Results: {output.parent}', flush=True)
    return result
