#!/usr/bin/env python3
"""Run the audited picker with a timed event loop around SeisBench's public API.

Some environments fail to wake an idle selector after thread-pool completion.
The periodic timer only wakes that loop; the model, preprocessing, aggregation,
original process_day function, and serialized pick format are unchanged.
"""
from __future__ import annotations
import argparse
import asyncio
import os
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pyquakeloc.contracts import load_module
from pyquakeloc.runtime import load_resolved


def classify_with_heartbeat(model, stream, interval, **kwargs):
    def loop_factory():
        loop=asyncio.new_event_loop()
        def heartbeat():
            loop.call_later(interval,heartbeat)
        loop.call_soon(heartbeat)
        return loop
    # A scheduled callback survives Runner's task cancellation and executor
    # shutdown; an ordinary heartbeat task would itself be cancelled too early.
    with asyncio.Runner(loop_factory=loop_factory) as runner:
        return runner.run(model.classify_async(stream, **kwargs))


class ModelCallAdapter:
    def __init__(self, model, interval):
        self.model=model
        self.interval=interval

    def classify(self, stream, **kwargs):
        return classify_with_heartbeat(self.model, stream, self.interval, **kwargs)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',required=True)
    args=parser.parse_args()
    config=load_resolved(args.config)
    settings=config['pick']['seisbench']
    interval=float(settings.get('event_loop_heartbeat_s',.05))
    if interval<=0:
        raise ValueError('event_loop_heartbeat_s must be positive')
    os.environ['SEISBENCH_CACHE_ROOT']=settings['cache_dir']
    os.environ.setdefault('MPLCONFIGDIR',str(Path(settings['cache_dir'])/'matplotlib'))
    original=load_module(config['project']['root'],'engines/2_pick/run_seisbench.py','original_seisbench_picker')
    model=ModelCallAdapter(original.load_model(settings),interval)
    print(f'[seisbench-runner] event loop timer={interval}s; original model and daily processing',flush=True)
    from pyquakeloc.progress import emit
    import math
    for day in original.utc_days(config['region']['start_time'],config['region']['end_time']):
        day_text = day.strftime('%Y%m%d')
        groups = original.discover_trace_groups(Path(config['pick']['input_dir']) / day_text,
                                               config['pick']['sac_glob'])
        total = len(groups) * math.ceil(24 / float(settings['chunk_hours']))
        completed = [0]
        classify_group = original.classify_group
        read_group = original.read_group_chunk
        def advance():
            completed[0] += 1
            emit('Picking station windows', completed[0], total, day_text)
        def observed_classify(*args, **kwargs):
            result = classify_group(*args, **kwargs)
            advance()
            return result
        def observed_read(*args, **kwargs):
            result = read_group(*args, **kwargs)
            if not result:
                advance()
            return result
        original.classify_group = observed_classify
        original.read_group_chunk = observed_read
        emit('Picking station windows', 0, total, day_text)
        try:
            original.process_day(model, day, config)
            if completed[0] == 0:
                emit('Picking day reused', 1, 1, day_text)
        finally:
            original.classify_group = classify_group
            original.read_group_chunk = read_group


if __name__=='__main__':
    main()
