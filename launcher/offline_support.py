"""Validate portable wheel collections before changing a selected environment."""
from pathlib import Path
import hashlib
import json
import platform
import sys


def sha256(file):
    digest=hashlib.sha256()
    with Path(file).open('rb') as stream:
        for chunk in iter(lambda:stream.read(4*1024*1024),b''):digest.update(chunk)
    return digest.hexdigest()


def bundled_folder(root):
    folder=Path(root)/'data/offline'
    return folder if (folder/'manifest.json').is_file() else None


def validate_bundle(folder,emit=lambda row:None,stop=None):
    folder=Path(folder);record=folder/'manifest.json'
    if not record.is_file():return None
    manifest=json.loads(record.read_text())
    if manifest.get('format')!='pyquakeloc.offline.1':raise ValueError('Unsupported offline package format.')
    if manifest.get('python')!='3.12' or manifest.get('platform')!='linux_x86_64':
        raise ValueError('This offline collection does not match Python 3.12 / Linux x86_64.')
    if not sys.platform.startswith('linux') or platform.machine().lower() not in ['x86_64','amd64']:
        raise ValueError('This offline collection is for Linux x86_64.')
    files=manifest.get('files',{})
    if not files:raise ValueError('The offline package contains no dependency wheels.')
    emit('Checking '+str(len(files))+' offline dependency files...')
    for name,data in files.items():
        if stop and stop.is_set():raise RuntimeError('Offline verification cancelled.')
        relative=Path(name)
        if relative.name!=name or not name.endswith('.whl'):raise ValueError('Invalid offline wheel filename.')
        file=folder/name
        if not file.is_file() or file.stat().st_size!=data['size'] or sha256(file)!=data['sha256']:
            raise ValueError('Offline package is missing or damaged: '+name)
    lock=folder/'requirements.lock'
    if not lock.is_file() or sha256(lock)!=manifest.get('requirements_sha256'):
        raise ValueError('The offline dependency lock file is missing or damaged.')
    emit('Offline dependency integrity verified.')
    return manifest
