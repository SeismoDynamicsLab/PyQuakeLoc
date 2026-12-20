"""Prepare pinned upstream files in a writable PyQuakeLoc installation."""
from pathlib import Path
import argparse
import fcntl
import hashlib
import io
import http.client
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / 'pyquakeloc/engines/5_relocate'
WEIGHTS = ROOT / 'data/model_weights'
LOCK = json.loads((ROOT / 'launcher/component_lock.json').read_text())
MODELS = json.loads((WEIGHTS / 'manifest.json').read_text())['files']
SERVERS = ('https://hifis-storage.desy.de/Helmholtz/HelmholtzAI/SeisBench/',
           'https://seisbench.gfz.de/mirror/')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def valid(path, expected):
    return path.is_file() and digest(path.read_bytes()) == expected


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name, path)


def model_urls(key):
    # SeisBench can publish the same version under a bare name on the server.
    # Keep the local version suffix and require the pinned digest for every URL.
    stem, sep, version = key.rpartition('.v')
    names = (key, stem) if sep and version.isdigit() else (key,)
    return [server + name for server in SERVERS for name in names]


def fetch(urls, expected=None):
    errors = []
    for url in urls:
        for attempt in range(2):
            print('Downloading', url, flush=True)
            try:
                with urllib.request.urlopen(url, timeout=30) as response:
                    data = response.read(32 * 1024 * 1024)
                if expected and digest(data) != expected:
                    raise ValueError('SHA-256 mismatch')
                if not expected and not zipfile.is_zipfile(io.BytesIO(data)):
                    raise ValueError('Expected a ZIP archive')
                return data
            except urllib.error.HTTPError as error:
                errors.append(f'{url}: {error}')
                if error.code in (403, 404, 410):
                    break
            except (OSError, ValueError, EOFError, http.client.HTTPException) as error:
                errors.append(f'{url}: {error}')
    raise RuntimeError('Download failed. Retry setup. ' + ' | '.join(errors))


def wheel():
    receipt = json.loads((ENGINE / 'UPSTREAM_HYPODD.json').read_text())
    with tempfile.TemporaryDirectory() as tmp:
        req = Path(tmp) / 'requirements.txt'
        req.write_text('hypodd==0.2.1 --hash=sha256:' + receipt['artifact_sha256'] + '\n')
        subprocess.run([sys.executable, '-I', '-m', 'pip', 'download', '--no-deps',
                        '--only-binary=:all:', '--require-hashes', '--disable-pip-version-check',
                        '--timeout', '30', '--retries', '2', '--dest', tmp,
                        '--index-url', os.getenv('PQL_COMPONENT_INDEX','https://pypi.org/simple'),
                        '-r', str(req)], check=True)
        data = next(Path(tmp).glob('*.whl')).read_bytes()
        if digest(data) != receipt['artifact_sha256']:
            raise ValueError('Unexpected hypoDD wheel')
        return data


def prepare_group(group, rows):
    print('Preparing', group, flush=True)
    if group == 'hypodd':
        data = wheel()
    else:
        commit = json.loads((ENGINE / 'UPSTREAM_RELOCDD.json').read_text())['commit']
        data = fetch(['https://codeload.github.com/katie-biegel/relocDD-py/zip/' + commit,
                      'https://github.com/katie-biegel/relocDD-py/archive/' + commit + '.zip'])
    staged = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        prefix = '' if group == 'hypodd' else archive.namelist()[0].split('/')[0] + '/'
        for key, record in rows.items():
            raw = archive.read(prefix + record['source'])
            if digest(raw) != record['original']:
                raise ValueError('Unexpected upstream source: ' + key)
            lines = raw.splitlines(True)
            for first, end, replacement in reversed(record['edits']):
                lines[first:end] = [replacement.encode()]
            patched = b''.join(lines)
            if digest(patched) != record['installed']:
                raise ValueError('Integration check failed: ' + key)
            staged[ENGINE / key] = patched
    for path, content in staged.items():
        save(path, content)


def ensure(check=False):
    for group, rows in LOCK.items():
        missing = [k for k, r in rows.items() if not valid(ENGINE / k, r['installed'])]
        if missing:
            if check:
                raise RuntimeError(f'Missing or changed {group}: {missing[0]}. Run bash setup_online.sh without --verify-only.')
            prepare_group(group, rows)
    for key, expected in MODELS.items():
        if not valid(WEIGHTS / key, expected):
            if check:
                raise RuntimeError('Missing or changed model: ' + key + '. Run online setup.')
            cache = Path(os.environ.get('SEISBENCH_CACHE_ROOT') or Path.home() / '.seisbench')
            cached = cache / key
            if valid(cached, expected):
                print('Reusing verified SeisBench cache:', key, flush=True)
                save(WEIGHTS / key, cached.read_bytes())
            else:
                save(WEIGHTS / key, fetch(model_urls(key), expected))
    if not check:
        ensure(check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if args.check:
        ensure(True)
    else:
        with (ROOT / 'launcher/.components.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            ensure()
    print('Verified ph2dt, hypoDD, PhaseNet and OBSTransformer.', flush=True)
