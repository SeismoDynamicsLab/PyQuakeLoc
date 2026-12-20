"""User-facing progress, input checks and concise result exports."""
from __future__ import annotations
from pathlib import Path
import os
import signal
import subprocess
import time
import shutil


def check_local_inputs(config):
    """Fail early instead of silently downloading in local-data mode."""
    from pyquakeloc.contracts import dates
    if not config['download']['enabled']:
        folder = Path(config['download']['output_dir'])
        if not folder.is_dir():
            raise ValueError(f'Local waveform directory does not exist: {folder}. Set inputs.waveform_dir in basic.yaml.')
        for date in dates(config):
            day = folder / date
            if not day.is_dir() or not next(day.glob(config['pick']['sac_glob']), None):
                raise ValueError(f'No matching SAC files for {date}: {day}; check the UTC interval and pick.sac_glob.')
    if not config['pick']['enabled'] and config['associate']['enabled']:
        for date in dates(config):
            p = Path(config['associate']['picks_dir']) / date / 'picks.csv'
            if not p.is_file():
                raise ValueError(f'Reused picks are missing: {p}. Existing picks must use YYYYMMDD/picks.csv.')


def run_with_progress(command, *, cwd, env, output, label, started):
    from uuid import uuid4
    from pyquakeloc.progress import TerminalProgress, EventReader, LogObserver
    folder = Path(output.name).parent.parent / '.progress'
    folder.mkdir(parents=True, exist_ok=True)
    event_path = folder / (uuid4().hex + '.jsonl')
    event_path.touch()
    child_env = dict(env, PYQUAKELOC_PROGRESS_FILE=str(event_path), PYTHONUNBUFFERED='1')
    display = TerminalProgress(label)
    process = None
    status = 'failed'
    with event_path.open(encoding='utf-8') as events, open(output.name, encoding='utf-8', errors='replace', newline='') as log:
        log.seek(0, 2)
        reader = EventReader(events)
        def direct_event(phase, completed=None, total=None, detail=''):
            display.update(dict(phase=phase, completed=completed, total=total, detail=detail))
        observer = LogObserver(direct_event)
        try:
            display.draw()
            process = subprocess.Popen(command, cwd=cwd, env=child_env, stdout=output,
                                       stderr=subprocess.STDOUT, start_new_session=True)
            while process.poll() is None:
                # Direct engines write to this log; nested adapters emit records.
                observer.feed(log.read())
                reader.read(display)
                display.draw()
                try:
                    process.wait(timeout=.2)
                except subprocess.TimeoutExpired:
                    pass
            observer.feed(log.read()+'\n')
            reader.read(display)
            if process.returncode:
                raise subprocess.CalledProcessError(process.returncode, command)
            status = 'command finished; validating outputs'
        except BaseException:
            if process is not None and process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
            raise
        finally:
            display.draw(status)


def export_catalogs(config):
    """Expose three catalogs while preserving complete native products in stage directories."""
    import pandas as pd
    from pyquakeloc.contracts import csv_atomic
    from pyquakeloc import provenance
    folder = Path(config['project']['output_dir'])
    folder.mkdir(parents=True, exist_ok=True)
    products = {}
    for name, enabled, src in [
        ('association', config['associate']['enabled'], Path(config['associate']['output_dir']) / 'catalog_merged.csv'),
        ('absolute', config['absolute']['enabled'], Path(config['absolute']['output_file']))]:
        if src.is_file():
            dst = folder / f'{name}.csv'
            shutil.copyfile(src, dst)
            products[name] = str(dst)
    merged = Path(config['magnitude']['output_file'])
    if merged.is_file():
        dst = folder / 'catalog.csv'
        shutil.copyfile(merged, dst)
        products['combined'] = str(dst)
    reloc = Path(config['relocate']['work_dir']) / 'hypoDD.reloc'
    if config['relocate']['enabled'] and reloc.is_file():
        from pyquakeloc.relocation_output import read_locations
        from pyquakeloc.catalog_io import solver_event_ids
        relative = solver_event_ids(config, read_locations(config, reloc.parent), reverse=True)
        if merged.is_file() and 'id' in relative:
            frame = pd.read_csv(merged)
            if 'id' in frame:
                # The merged catalog carries magnitude and absolute-reference columns.
                relative = frame[frame['id'].isin(relative['id'])].copy()
        csv_atomic(relative, folder / 'relative.csv')
        products['relative'] = str(folder / 'relative.csv')
    bootstrap = Path(config['bootstrap']['output_dir']) / 'catalog_final_with_err.csv'
    if config['bootstrap']['enabled'] and bootstrap.is_file():
        shutil.copyfile(bootstrap, folder / 'catalog_with_uncertainty.csv')
        products['uncertainty'] = str(folder / 'catalog_with_uncertainty.csv')
    return products


from contextlib import contextmanager


@contextmanager
def activity(label):
    """Show an indeterminate bar while the amount of work is unknown."""
    from threading import Event, Thread
    from pyquakeloc.progress import TerminalProgress
    stopped = Event()
    display = TerminalProgress(label)
    display.draw()
    def update():
        while not stopped.wait(.2):
            display.draw()
    thread = Thread(target=update, daemon=True)
    thread.start()
    status = 'failed'
    try:
        yield
        status = 'done'
    finally:
        stopped.set()
        thread.join()
        display.draw(status)
