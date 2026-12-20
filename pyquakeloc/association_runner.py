"""Supply station correction inputs to the audited PyOcto daily driver."""
from pathlib import Path
import argparse
import os

import numpy as np
import pandas as pd

from pyquakeloc.contracts import load_module
from pyquakeloc.runtime import load_resolved


def apply_corrections(stations, path):
    terms = pd.read_csv(path)
    required = {'station', 'phase', 'delay_s'}
    if not required <= set(terms):
        raise ValueError('Station corrections require station,phase,delay_s')
    if terms.duplicated(['station', 'phase']).any():
        raise ValueError('Duplicate station/phase correction')
    if not terms.phase.isin(['P', 'S']).all() or not np.isfinite(terms.delay_s).all():
        raise ValueError('Invalid station correction')
    result = stations.copy()
    physical = result.id.map(lambda s: '.'.join(s.split('.')[:2]))
    for phase, column in [('P', 'p_residual'), ('S', 's_residual')]:
        lookup = terms.loc[terms.phase.eq(phase)].set_index('station').delay_s
        result[column] = physical.map(lookup).fillna(0.)
    return result


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('date')
    args = parser.parse_args()
    config = load_resolved(args.config)
    root = Path(config['project']['root'])
    module = load_module(root, 'engines/3_associate/asso.py', 'corrected_station_association')
    stage = config['associate']
    from pyquakeloc.model_spec import stage_model
    model=stage_model(config,'associate')
    if model.get('type')=='0d':
        # Supply a local factory at the driver boundary; upstream code is untouched.
        from types import SimpleNamespace
        original=module.pyocto
        proxy=SimpleNamespace(**vars(original));proxy.associator=SimpleNamespace(**vars(original.associator))
        def uniform_factory(**kwargs):
            return original.VelocityModel0D(p_velocity=model['surface_vp_km_s'],s_velocity=model['surface_vs_km_s'],
                tolerance=kwargs['tolerance'],association_cutoff_distance=kwargs.get('association_cutoff_distance'),
                location_cutoff_distance=kwargs.get('location_cutoff_distance'))
        proxy.associator.VelocityModel1D=uniform_factory;module.pyocto=proxy
    stations=None
    if stage.get('station_delays_file'):
        if stage['station_source']!='sac':raise ValueError('Station-correction runner currently requires SAC station metadata')
        stations=module.load_stations('sac',sac_dir=Path(os.environ['SEISLOC_WAVEFORM_DIR'])/args.date)
        stations=apply_corrections(stations,stage['station_delays_file'])
    module.process_one_date(args.date,station_df_cache=stations)


if __name__ == '__main__':
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    main()
