"""Verify bundled waveform and weight assets without launching processing."""
from pathlib import Path
import json
from pyquakeloc.contracts import digest_file
from pyquakeloc.user_io import activity


def verify_demo():
    package = Path(__file__).resolve().parent.parent
    demo = package / 'data/demo'
    if not (demo / 'waveform_manifest.json').is_file():
        return {'ok': False, 'demo_included': False,
                'message': 'This is the program-only distribution. Configure your own data in config/basic.yaml; bundled demo verification is unavailable.'}
    waves = json.loads((demo / 'waveform_manifest.json').read_text())
    weights = json.loads((demo / 'model_weights_manifest.json').read_text())
    errors = []
    def check(path, expected):
        if not path.is_file():
            errors.append(f'Missing asset: {path}')
        elif digest_file(path) != expected:
            errors.append(f'Changed asset: {path}')
    print(f'Checking {len(waves["files"])} bundled waveforms and model weights...', flush=True)
    with activity('Demo verification'):
        for name, expected in waves['files'].items():
            check(demo / 'waveforms' / waves['date'] / name, expected)
        for name, item in weights['files'].items():
            check(demo / 'model_cache' / name, item['sha256'])
        manifest = json.loads((package / 'pyquakeloc/numerical_files.sha256.json').read_text())
        for name, expected in manifest.items():
            check(package / 'pyquakeloc/engines' / name, expected)
    return {'ok': not errors, 'waveforms': len(waves['files']), 'model_weight_files': len(weights['files']),
            'numerical_files': len(manifest), 'errors': errors}
