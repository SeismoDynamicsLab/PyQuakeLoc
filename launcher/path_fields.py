"""Shared path-field classification for terminal and graphical editors."""
from pathlib import Path
import os


def path_kind(path):
    key = path.rsplit('.', 1)[-1]
    if key.endswith('_dir') or key == 'root':
        return 'directory'
    if key.endswith(('_file', '_path')) or path in ('velocity_model.file', 'advanced', 'runtime.python') or key in ('catalog_input', 'assignments_input', 'ph2dt_input', 'relocation_input', 'run_input_template'):
        return 'file'
    return None


def output_path(path):
    key = path.rsplit('.', 1)[-1]
    return key.startswith('output_') or key in ('work_dir', 'cache_dir')


def initial_path(value, folder):
    if value is None or str(value).strip() in ('', 'null', 'auto'):
        return Path(folder)
    path = Path(os.path.expandvars(os.path.expanduser(str(value))))
    return path if path.is_absolute() else Path(folder)/path
