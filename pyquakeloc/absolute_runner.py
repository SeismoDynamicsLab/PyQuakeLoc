#!/usr/bin/env python3
"""Report completed absolute-location tasks around the absolute-location engine."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys
import os

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pyquakeloc.absolute_worker import (ENGINE_NAME, load_engine,
    initialize_worker as initialize_absolute_worker,
    locate_event_worker as locate_absolute_worker)
from pyquakeloc.progress import emit


class ReportingPool(ProcessPoolExecutor):
    def __init__(self, *args, initializer=None, initargs=(), **kwargs):
        if (getattr(initializer, '__module__', None) == ENGINE_NAME
                and initializer.__name__ == 'initialize_worker'):
            initializer = initialize_absolute_worker
        super().__init__(*args, initializer=initializer, initargs=initargs, **kwargs)

    def map(self, function, *iterables, **kwargs):
        if (getattr(function, '__module__', None) == ENGINE_NAME
                and function.__name__ == 'locate_event_worker'):
            function = locate_absolute_worker
        total = len(iterables[0])
        emit('Absolute location', 0, total)
        for number, result in enumerate(super().map(function, *iterables, **kwargs), 1):
            emit('Absolute location', number, total)
            yield result


def main():
    engine = load_engine()
    # Count the exact task list constructed by the engine, including serial runs.
    original_make_picks = engine.make_picks
    original_locate = engine.locate_event
    count = [0, 0]
    parent_pid = os.getpid()
    def make_picks(*args, **kwargs):
        result = original_make_picks(*args, **kwargs)
        count[1] += 1
        return result
    def locate(*args, **kwargs):
        result = original_locate(*args, **kwargs)
        if os.getpid() == parent_pid:
            count[0] += 1
            emit('Absolute location', count[0], count[1])
        return result
    engine.make_picks = make_picks
    engine.locate_event = locate
    engine.ProcessPoolExecutor = ReportingPool
    emit('Preparing absolute-location tasks')
    engine.main()


if __name__ == '__main__':
    main()
