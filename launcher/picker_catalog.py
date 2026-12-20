"""Selectable SeisBench weight metadata. Fetching a catalogue does not load a model."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pyquakeloc.picker_models import PICKER_WEIGHTS

BENCHMARK_WEIGHTS = {
    'stead': 'STEAD benchmark of earthquake and noise waveforms.',
    'ethz': 'Swiss Seismological Service recordings from the ETHZ dataset.',
    'geofon': 'GEOFON benchmark of predominantly teleseismic recordings.',
    'instance': 'INSTANCE benchmark of earthquakes and noise recorded in Italy.',
    'iquique': 'Iquique earthquake sequence in northern Chile.',
    'lendb': 'LenDB benchmark of local earthquake and noise recordings.',
    'neic': 'USGS NEIC benchmark emphasizing teleseismic phases.',
    'scedc': 'Southern California Earthquake Data Center recordings.',
}
WEIGHT_NOTES = {
    'PhaseNet': {
        **BENCHMARK_WEIGHTS,
        'original': 'Original PhaseNet weights released by its authors.',
        'obs': 'PickBlue PhaseNet weights trained for ocean-bottom seismometers.',
        'aq2009': 'L’Aquila aftershock sequence in central Italy.',
        'diting': 'DiTing benchmark of earthquake recordings from China.',
        'jma': 'PhaseNet weights trained on the Japan Meteorological Agency unified catalog.',
        'jma_wc': 'Wider PhaseNet architecture trained on the JMA unified catalog.',
        'phasenet_sn': None,
        'pisdl': 'PISDL weights trained for induced seismicity.',
        'volpick': 'VolPick weights trained for volcanic seismicity.',
    },
    'EQTransformer': {
        **BENCHMARK_WEIGHTS,
        'original': 'Original EQTransformer weights released by its authors.',
        'original_nonconservative': 'Non-conservative variant of the original EQTransformer.',
        'obs': 'PickBlue EQTransformer weights trained for ocean-bottom seismometers.',
    },
    'OBSTransformer': {
        'obst2024': 'Niksejel and Zhang (2024) weights for ocean-bottom seismometers.',
    },
}
BUNDLED = {('PhaseNet', 'stead'), ('OBSTransformer', 'obst2024')}


def weight_choices(model, remote=None):
    """Return model-specific choices with short descriptions for the UI."""
    if model not in PICKER_WEIGHTS:
        return {}
    default = PICKER_WEIGHTS[model]
    known = WEIGHT_NOTES[model]
    weights = known if remote is None else {
        **remote, **{name: known[name] for owner, name in BUNDLED if owner == model},
    }
    entries = {'auto': f'Use {default}, the PyQuakeLoc default for {model}.'}
    for name in sorted(weights):
        note = known.get(name) or weights[name] or 'Listed by SeisBench without a training description.'
        note = ' '.join(note.split())
        if len(note) > 145:
            note = note[:142].rsplit(' ', 1)[0] + '…'
        if (model, name) in BUNDLED:
            note += ' Downloaded during setup.'
        entries[name] = note
    return entries


def fetch_catalog(model):
    """Read the official SeisBench directory in a bounded process, with the official mirror as fallback."""
    if model not in PICKER_WEIGHTS:
        raise ValueError(f'Unsupported picker: {model}')
    worker = Path(__file__).resolve()
    for repository in ('primary', 'backup'):
        with TemporaryDirectory(prefix='pyquakeloc-picker-catalog-') as directory:
            env = dict(os.environ, SEISBENCH_CACHE_ROOT=directory)
            try:
                proc = subprocess.run([sys.executable, '-I', str(worker), model, repository],
                                      capture_output=True, text=True, env=env, timeout=22)
                output = proc.stdout
            except subprocess.TimeoutExpired as error:
                output = (error.stdout or b'').decode(errors='replace')
        rows = {}
        for line in output.splitlines():
            try:
                rows.update(json.loads(line))
            except (ValueError, TypeError):
                continue
        if rows:
            return rows
    raise RuntimeError('SeisBench catalog unavailable. You can choose a listed weight or enter its name.')


def list_metadata(files):
    from packaging.version import InvalidVersion, Version

    metadata = {}
    for filename in files:
        name, marker, suffix = filename.partition('.json')
        if not name or not marker or (suffix and not suffix.startswith('.v')):
            continue
        try:
            version = Version(suffix[2:] if suffix else '0')
        except InvalidVersion:
            continue
        if name not in metadata or version > metadata[name][0]:
            metadata[name] = (version, filename)
    return {name: filename for name, (_, filename) in metadata.items()}


def fetch_descriptions(directory_url, metadata, known):
    from concurrent.futures import ThreadPoolExecutor
    from urllib.parse import quote
    import requests

    def read(entry):
        name, filename = entry
        try:
            response = requests.get(directory_url.rstrip('/') + '/' + quote(filename), timeout=(4, 6))
            response.raise_for_status()
            docstring = response.json().get('docstring')
        except (requests.RequestException, ValueError, AttributeError):
            docstring = None
        return name, docstring if isinstance(docstring, str) else None

    missing = [(name, filename) for name, filename in metadata.items() if not known.get(name)]
    with ThreadPoolExecutor(max_workers=6) as pool:
        yield from pool.map(read, missing)


if __name__ == '__main__':
    from urllib.parse import urljoin
    import seisbench
    from seisbench.util import ls_webdav

    model, repository = sys.argv[1:]
    if repository == 'backup':
        seisbench.use_backup_repository()
    directory_url = urljoin(seisbench.remote_model_root, model.lower())
    metadata = list_metadata(ls_webdav(directory_url))
    print(json.dumps(dict.fromkeys(metadata)), flush=True)
    for name, description in fetch_descriptions(directory_url, metadata, WEIGHT_NOTES[model]):
        print(json.dumps({name: description}), flush=True)
