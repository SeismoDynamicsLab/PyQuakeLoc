"""Importable absolute-location worker entry points for spawn and fork processes."""
from pathlib import Path
import os

from pyquakeloc.contracts import load_module

ENGINE_NAME = 'original_absolute_runner'
_ENGINE = None


def load_engine():
    """Load the unchanged engine and apply the same travel-time choice per process."""
    global _ENGINE
    root = Path(__file__).resolve().parent
    engine = load_module(root, 'engines/4_absolute/run_absolute.py', ENGINE_NAME)
    config_path = os.environ.get('SEISLOC_CONFIG')
    if config_path:
        from pyquakeloc.runtime import load_resolved
        from pyquakeloc.model_spec import stage_model
        model = stage_model(load_resolved(config_path), 'absolute')
        if model.get('type') == '0d':
            from pyquakeloc.uniform_model import UniformTravelTime
            def uniform_travel_time(args):
                return UniformTravelTime(model['surface_vp_km_s'], model['surface_vs_km_s'],
                                         model['grid']['maximum_depth_km'],
                                         model['grid']['maximum_horizontal_distance_km'])
            engine.make_travel_time = uniform_travel_time
    _ENGINE = engine
    return engine


def initialize_worker(args_dict):
    # A spawned process imports this real module before unpickling any task.
    # Recreate its engine/context locally rather than passing dynamic functions.
    engine = load_engine()
    engine.initialize_worker(args_dict)


def locate_event_worker(task):
    if _ENGINE is None:
        raise RuntimeError('Absolute worker context was not initialized.')
    return _ENGINE.locate_event_worker(task)
