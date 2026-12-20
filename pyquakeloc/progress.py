"""Optional progress telemetry; numerical engines never depend on this module."""
from __future__ import annotations

from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import threading
import time


def emit(phase, completed=None, total=None, detail=''):
    """Append one bounded record atomically across inherited child processes."""
    path = os.environ.get('PYQUAKELOC_PROGRESS_FILE')
    if not path:
        return
    event = dict(phase=str(phase)[:120], completed=completed, total=total,
                 detail=str(detail)[:200])
    try:
        data = (json.dumps(event, ensure_ascii=True) + '\n').encode()
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, data)
        finally:
            os.close(fd)
    except (OSError, TypeError, ValueError):
        # A failed display must never interrupt scientific computation.
        pass


class TerminalProgress:
    """Render measured units, or an indeterminate bar when totals are unknown."""
    def __init__(self, label, stream=None):
        self.stream = stream if stream is not None else sys.stdout
        mode = os.environ.get('PYQUAKELOC_PROGRESS', 'auto').lower()
        self.enabled = mode != 'off'
        self.live = mode == 'always' or (mode == 'auto' and self.stream.isatty()
                                       and os.environ.get('TERM') != 'dumb')
        self.phase = label
        self.completed = self.total = None
        self.detail = ''
        self.started = time.monotonic()
        self.last = -math.inf
        self.tick = 0
        self.width = 0

    def update(self, event):
        phase = event.get('phase')
        if not isinstance(phase, str):
            return
        n, total = event.get('completed'), event.get('total')
        if not (isinstance(n, (int, float)) and isinstance(total, (int, float))
                and math.isfinite(n) and math.isfinite(total) and 0 <= n <= total and total > 0):
            n = total = None
        self.phase, self.completed, self.total = phase, n, total
        self.detail = str(event.get('detail', ''))[:200]

    def line(self, status=None):
        elapsed = time.monotonic() - self.started
        size = 18
        if self.total is not None:
            count = int(size * self.completed / self.total)
            bar = '#' * count + '-' * (size-count)
            units = f'{self.completed:g}/{self.total:g} ({int(100*self.completed/self.total)}%)'
        else:
            offset = self.tick % (size-3)
            bar = '-'*offset + '===' + '-'*(size-offset-3)
            units = 'working'
        suffix = f' | {status}' if status else ''
        detail = f' | {self.detail}' if self.detail else ''
        return f'  {self.phase} [{bar}] {units} | {elapsed:.0f}s{detail}{suffix}'

    def draw(self, status=None):
        if not self.enabled:
            return
        now = time.monotonic()
        if status is None and now-self.last < (0.15 if self.live else 1):
            return
        self.tick += 1
        line = self.line(status)
        if self.live:
            if self.stream.isatty():
                available = max(20, shutil.get_terminal_size((100, 24)).columns-1)
                line = line[:available]
            self.stream.write('\r' + line + ' '*max(0, self.width-len(line)))
            self.width = len(line)
            if status:
                self.stream.write('\n')
        else:
            self.stream.write(line+'\n')
        self.stream.flush()
        self.last = now


class EventReader:
    def __init__(self, handle):
        self.handle = handle
        self.pending = ''

    def read(self, display):
        # Records can be observed between the kernel write and a full line read.
        self.pending += self.handle.read()
        lines = self.pending.split('\n')
        self.pending = lines.pop()
        for line in lines:
            try:
                display.update(json.loads(line))
            except (ValueError, TypeError, AttributeError):
                continue


class LogObserver:
    """Read existing engine messages without redirecting or changing their work."""
    def __init__(self, event_sink=emit):
        self.event_sink = event_sink
        self.days = 0
        self.pending = ''
        self.last_event = None

    def feed(self, text):
        self.pending += text
        lines = re.split(r'[\r\n]', self.pending)
        self.pending = lines.pop()[-8192:]
        for line in lines:
            event = None
            match = re.search(r'([^\r\n]*?):\s*\d+%\|.*?\|\s*(\d+)/(\d+)', line)
            if match:
                event = (match[1].strip()[-70:], int(match[2]), int(match[3]), '')
            match = re.search(r'magnitude:\s*(\d+)/(\d+) events', line)
            if match:
                event = ('Magnitude events', int(match[1]), int(match[2]), '')
            match = re.search(r'RELOCATION OF CLUSTER:\s*(\d+)', line)
            if match:
                event = ('Relative inversion', None, None, 'cluster '+match[1])
            match = re.search(r'\bIT\s+(\d+)\s+(\d+)\s+EV\b', line)
            if match:
                event = ('Relative inversion', None, None, 'iteration '+match[1])
            if 'writing out results' in line.lower():
                event = ('Writing inversion results', None, None, '')
            if 'wrote ' in line and 'SAC files; station success=' in line:
                self.days += 1
                total_days = int(os.environ.get('PYQUAKELOC_TOTAL_DAYS', '0'))
                event = ('Waveform days', self.days, total_days, '')
            if event and event != self.last_event:
                self.event_sink(*event)
                self.last_event = event


@contextmanager
def observe_log(path):
    """Relay nested engine progress while keeping the complete log on disk."""
    stopped = threading.Event()
    def watch():
        observer = LogObserver()
        with Path(path).open('r', encoding='utf-8', errors='replace', newline='') as handle:
            while True:
                observer.feed(handle.read())
                if stopped.wait(.2):
                    observer.feed(handle.read())
                    observer.feed('\n')
                    break
    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stopped.set()
        thread.join()
