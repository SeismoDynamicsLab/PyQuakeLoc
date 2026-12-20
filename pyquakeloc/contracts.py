"""File contracts and provenance for the integration layer; no solver patches."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path


from functools import lru_cache


@lru_cache(maxsize=65536)
def _digest_unchanged(path, device, inode, size, modified_ns, changed_ns):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def digest_file(path):
    """Reuse a checksum only while file identity and all change metadata agree."""
    path = Path(path).resolve()
    st = path.stat()
    return _digest_unchanged(str(path), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')
    temporary.replace(path)


def fingerprint(path, pattern=None):
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f'Required pipeline input is absent: {path}')
    if path.is_file():
        return {'path': str(path), 'sha256': digest_file(path)}
    files = sorted(path.rglob(pattern or '*'))
    return {'path': str(path), 'files': {
        str(p.relative_to(path)): digest_file(p) for p in files
        if p.is_file() and '__pycache__' not in p.parts and not p.name.endswith('.tmp')}}


def load_module(root, relative, name):
    path = Path(root) / relative
    for directory in (path.parent, Path(root)):
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def run_logged(command, *, cwd, env=None, log, timeout=None):
    """Keep complete child output on disk and propagate errors to the pipeline."""
    log = Path(log)
    log.parent.mkdir(parents=True, exist_ok=True)
    print('[adapter]', ' '.join(map(str, command)), flush=True)
    with log.open('w', encoding='utf-8') as handle:
        from pyquakeloc.progress import observe_log
        with observe_log(log):
            subprocess.run(list(map(str, command)), cwd=cwd, env=env, stdout=handle,
                           stderr=subprocess.STDOUT, check=True, timeout=timeout)


def csv_atomic(frame, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    frame.to_csv(temporary, index=False)
    temporary.replace(path)


def dates(config):
    from datetime import datetime, timedelta
    current = datetime.fromisoformat(config['region']['start_time'].replace('Z', '+00:00'))
    end = datetime.fromisoformat(config['region']['end_time'].replace('Z', '+00:00'))
    while current < end:
        yield current.strftime('%Y%m%d')
        current += timedelta(days=1)


def waveform_files(config, *, directory=None, pattern='*.sac'):
    """A download manifest defines the active files; never glob stale downloads."""
    root = Path(directory or config['download']['output_dir'])
    for date in dates(config):
        day = root / date
        manifest = day / 'download_manifest.json'
        if manifest.exists():
            data = json.loads(manifest.read_text(encoding='utf-8'))
            if data.get('status') != 'complete':
                raise ValueError(f'Download day is incomplete: {manifest}')
            for name, expected in data.get('gap_metadata', {}).items():
                metadata = day / name
                if not metadata.is_file() or digest_file(metadata) != expected:
                    raise ValueError(f'Gap metadata differs from its manifest: {metadata}')
            names = data['files']
            for name, expected in sorted(names.items()):
                path = day / name
                if not path.is_file() or digest_file(path) != expected:
                    raise ValueError(f'Download file differs from its manifest: {path}')
                if path.match(pattern):
                    yield path
        else:
            if not day.is_dir():
                raise FileNotFoundError(f'Missing waveform day: {day}')
            yield from sorted(day.glob(pattern))


def waveform_view(config, destination, *, directory=None, aliases=None):
    """Construct an isolated input view; never change source SAC files.

    Aliased copies need matching SAC identities for the existing CC validator.
    """
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    from uuid import uuid4
    view = destination / uuid4().hex
    view.mkdir()
    for date in dates(config):
        (view / date).mkdir()
    for source in waveform_files(config, directory=directory):
        name = source.name
        if aliases:
            parts = name.split('.')
            if len(parts) < 6:
                raise ValueError(f'Unsupported daily SAC filename: {source}')
            physical = '.'.join(parts[1:3])
            if physical not in aliases:
                continue
            network, station = aliases[physical].split('.')
            parts[1:3] = [network, station]
            name = '.'.join(parts)
        target = view / source.parent.name / name
        if aliases and name != source.name:
            import shutil
            from obspy.io.sac import SACTrace
            shutil.copyfile(source, target)
            header = SACTrace.read(str(source), headonly=True)
            header.knetwk, header.kstnm = network, station
            header.write(str(target), headonly=True)
        else:
            target.symlink_to(source.resolve())
    return view
