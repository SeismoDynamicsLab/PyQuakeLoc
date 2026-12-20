"""Local terminal zoom preferences, separate from scientific configurations."""
from __future__ import annotations
import asyncio
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

SCALES = [('1.0', '100%'), ('1.25', '125%'), ('1.5', '150%'),
          ('1.75', '175% (default)'), ('2.0', '200%'), ('2.25', '225%')]
DEFAULT = '1.75'


def preference_path():
    return Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config')).expanduser() / 'pyquakeloc/terminal_zoom'


def saved_scale():
    try:
        value = preference_path().read_text().strip()
        return value if value in dict(SCALES) else DEFAULT
    except OSError:
        return DEFAULT


def save_scale(value):
    if value not in dict(SCALES):
        raise ValueError('Choose one of the listed terminal scales.')
    path = preference_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.terminal-zoom-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            stream.write(value + '\n')
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def is_ssh():
    return any(os.environ.get(key) for key in ('SSH_CONNECTION', 'SSH_CLIENT', 'SSH_TTY'))


def can_open_window():
    return not is_ssh() and bool(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')) and bool(shutil.which('gnome-terminal'))


async def open_window(package, config, scale, session):
    if scale not in dict(SCALES) or not can_open_window():
        raise ValueError('A local GNOME desktop is required to open a resized terminal.')
    package, config = Path(package).resolve(), Path(config).resolve()
    if not config.is_file():
        raise ValueError('The saved project configuration is missing. Save or reopen the project first.')
    env = dict(os.environ, PYQUAKELOC_TERMINAL_ZOOM=scale,
               PYQUAKELOC_TUI_SESSION=json.dumps(dict(session, config=str(config))))
    command = ['gnome-terminal', '--window', '--zoom=' + scale, '--maximize',
               '--working-directory=' + str(package), '--', sys.executable,
               '-E', '-s', '-u', '-m', 'pyquakeloc', 'interactive', '--config', str(config)]
    process = await asyncio.create_subprocess_exec(*command, env=env,
                  stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        _, stderr = await asyncio.wait_for(process.communicate(), timeout=10)
    except asyncio.TimeoutError as exc:
        if process.returncode is None:
            try:process.kill()
            except ProcessLookupError:pass
        await process.communicate()
        raise RuntimeError('The desktop terminal did not respond. The current window is still open.') from exc
    except asyncio.CancelledError:
        if process.returncode is None:
            try:process.kill()
            except ProcessLookupError:pass
        await process.communicate()
        raise
    if process.returncode:
        raise RuntimeError('Cannot open the desktop terminal: ' + (stderr.decode(errors='replace').strip() or str(process.returncode)))


def take_session(config):
    raw = os.environ.pop('PYQUAKELOC_TUI_SESSION', '')
    try:
        value = json.loads(raw)
        if isinstance(value, dict) and Path(value.get('config', '')).resolve() == Path(config).resolve():
            return value
    except (ValueError, TypeError, OSError):
        pass
    return {}
