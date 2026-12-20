"""Exercise the actual absolute-location pool using fresh spawn processes."""
from pathlib import Path
import argparse
import json
import math
import multiprocessing as mp
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def verify(folder):
    import yaml
    from pyquakeloc.absolute_worker import load_engine
    from pyquakeloc.absolute_runner import ReportingPool
    from pyquakeloc.uniform_model import write_uniform_table
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    spec = {'model': {'id': 'spawn-verification'}, 'homogeneous': {'vp_km_s': 6., 'vs_km_s': 3.5},
            'grid': {'spacing_km': .5, 'maximum_depth_km': 20., 'maximum_horizontal_distance_km': 80.}}
    table, _ = write_uniform_table(spec, folder/'verification-table.bin')
    picks = []
    for i in range(8):
        angle = i*math.pi/4
        x, y = (10+i)*math.cos(angle), (10+i)*math.sin(angle)
        for phase, speed in [('P', 6.), ('S', 3.5)]:
            picks.append(dict(station='XX.S'+str(i), phase=phase, slat=y/111.19, slon=x/111.19,
                              receiver_elevation_km=0., obs_tt=math.sqrt(x*x+y*y+25)/speed))
    tasks = [(dict(idx=i, date=20200101, time='2020-01-01T00:00:00Z',
                   latitude=0., longitude=0., depth_km=5.), picks) for i in (1, 2)]
    saved_config = os.environ.get('SEISLOC_CONFIG')
    checks = {}
    try:
        for kind, backend in [('1d', 'fmm'), ('0d', 'uniform_0d')]:
            path = folder/(kind+'-resolved.yaml')
            path.write_text(yaml.safe_dump({'project': {}, 'velocity_model': dict(type=kind,
                surface_vp_km_s=6., surface_vs_km_s=3.5, grid=spec['grid'])}))
            os.environ['SEISLOC_CONFIG'] = str(path)
            engine = load_engine()
            args = engine.parser().parse_args(['--catalog', str(folder/'unused-catalog'),
                '--assignments', str(folder/'unused-assignments'), '--stations-root', str(folder),
                '--output', str(folder/'unused-output'), '--travel-time', str(table),
                '--surface-vp', '6', '--surface-vs', '3.5', '--max-real-depth-km', '20',
                '--station-jackknife', 'off', '--velocity-scale-factors', '', '--multistart-mode', 'fixed'])
            serial = [engine.locate_event(task, engine.build_context(args)) for task in tasks]
            with ReportingPool(max_workers=2, mp_context=mp.get_context('spawn'),
                               initializer=engine.initialize_worker, initargs=(vars(args),)) as pool:
                parallel = list(pool.map(engine.locate_event_worker, tasks))
            for expected, actual in zip(serial, parallel):
                if actual is None or actual['travel_time_backend'] != backend:
                    raise RuntimeError('Spawned absolute worker used an unexpected travel-time model.')
                for key in ('latitude', 'longitude', 'depth_km', 'origin_correction_s', 'rms_s'):
                    if not math.isfinite(actual[key]) or not math.isclose(actual[key], expected[key], abs_tol=1e-10, rel_tol=1e-10):
                        raise RuntimeError('Spawn and serial absolute results disagree: '+key)
            checks[kind] = {'spawn_workers': 2, 'events': 2, 'backend': backend, 'serial_matches': True}
    finally:
        if saved_config is None:os.environ.pop('SEISLOC_CONFIG', None)
        else:os.environ['SEISLOC_CONFIG'] = saved_config
    report = {'checks': checks, 'passed': True, 'scope': 'Synthetic process/import/model parity smoke test; not a location accuracy assessment.'}
    (folder/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    print('Absolute location spawn workers passed.', flush=True)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    verify(parser.parse_args().output)
