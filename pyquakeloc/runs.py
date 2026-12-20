"""Record runs in direct stage folders or an explicitly named run directory."""
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import json

from pyquakeloc.config import resolve, ConfigError
from pyquakeloc.contracts import atomic_json


def new_run_id():
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ') + '-' + uuid4().hex[:8]


def resolve_run(profile, overrides=None, run_id=None):
    """Load the actual saved configuration for a requested or latest run."""
    base_overrides = list(overrides or [])
    base = resolve(profile, base_overrides)
    if base['project'].get('run_id'):
        folder = Path(base['project']['output_dir'])
    elif run_id:
        folder = Path(resolve(profile, base_overrides + [f'project.run_id={run_id}'])['project']['output_dir'])
    else:
        latest = Path(base['project']['output_dir']) / 'latest_run.json'
        if not latest.is_file():
            raise ConfigError(f'No recorded run for this profile; run it first or provide --run-id: {latest}')
        record = json.loads(latest.read_text())
        saved_id = record.get('run_id')
        folder = latest.parent / saved_id if saved_id else latest.parent
        if folder.resolve() != latest.parent.resolve() and folder.resolve().parent != latest.parent.resolve():
            raise ConfigError('Latest run record contains an invalid directory')
    from pyquakeloc.runtime import load_resolved
    config = load_resolved(folder / 'resolved_config.yaml')
    if Path(config['project']['root']).resolve() != Path(base['project']['root']).resolve() and not base.get('versions',{}).get('enabled'):
        raise ConfigError('Saved run belongs to another source installation')
    if config['project']['name'] != base['project']['name']:
        raise ConfigError('The selected run belongs to another project; use its original basic configuration or output directory')
    return config


def record_run(config, status, **details):
    folder = Path(config['project']['output_dir'])
    run_id = config['project'].get('run_id')
    atomic_json(folder / 'run.json', {'run_id':run_id, 'status':status, **details})
    index_dir = folder.parent if run_id else folder
    atomic_json(index_dir / 'latest_run.json', {'run_id':run_id, 'status':status})
