"""Physical model specification and per-stage selection, independent of solvers."""
from copy import deepcopy
import math
from pathlib import Path
import yaml

FORMATS=('pyquakeloc.velocity_model','pyquakeloc.velocity_model.1d')
STAGES=('associate','absolute','relocate')


def normalize_spec(spec,kind=None):
    spec=deepcopy(spec)
    if spec.get('format') not in FORMATS or spec.get('version')!=1:
        raise ValueError('Unsupported velocity-model format/version')
    expected=dict(depth_reference='mean_sea_level',positive_direction='down',depth_unit='km',velocity_unit='km/s')
    if spec.get('coordinates')!=expected:raise ValueError('Use positive-down mean-sea-level depths, km and km/s')
    if not str(spec.get('model',{}).get('id','')).strip():raise ValueError('Enter a velocity-model ID')
    kind=kind or spec['model'].get('type','1d')
    spec['model']['type']=kind
    if kind not in ('0d','1d'):raise ValueError('model.type must be 0d or 1d')
    grid=spec.get('grid',{})
    for key in ('spacing_km','maximum_horizontal_distance_km','maximum_depth_km'):
        v=grid.get(key)
        if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<=0:
            raise ValueError('grid.'+key+' must be finite and positive')
    if kind=='0d':
        h=spec.get('homogeneous',{});vp=h.get('vp_km_s');vs=h.get('vs_km_s')
        if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in (vp,vs)) or not 0<vs<vp:
            raise ValueError('0D model requires finite Vp > Vs > 0 in homogeneous')
        spec['p_velocity_nodes']=[dict(depth_km=z,vp_km_s=vp,vs_km_s=vs) for z in (0.,float(grid['maximum_depth_km']))]
        spec['s_wave']={'representation':'velocity_nodes'}
    else:
        nodes=spec.get('p_velocity_nodes',[])
        if len(nodes)<2 or nodes[0].get('depth_km')!=0:
            raise ValueError('1D model requires at least two nodes, starting at depth 0 km')
        for n in nodes:
            for key in ('depth_km','vp_km_s'):
                if isinstance(n.get(key),bool) or not isinstance(n.get(key),(int,float)) or not math.isfinite(n[key]):raise ValueError('Velocity-node depths and speeds must be finite numbers')
            if n['vp_km_s']<=0:raise ValueError('Vp must be positive')
        if any(a['depth_km']>=b['depth_km'] for a,b in zip(nodes,nodes[1:])):raise ValueError('Velocity-node depths must strictly increase')
        sw=spec.get('s_wave',{});mode=sw.get('representation')
        if mode=='velocity_nodes':
            for n in nodes:
                vs=n.get('vs_km_s')
                if not isinstance(vs,(int,float)) or isinstance(vs,bool) or not math.isfinite(vs) or not 0<vs<n['vp_km_s']:raise ValueError('Every node requires Vp > Vs > 0')
        elif mode=='affine_p_travel_time':
            scale,offset=sw.get('scale'),sw.get('offset_s')
            if any(not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v) for v in (scale,offset)) or scale<=1 or offset<0:raise ValueError('Affine S relation requires scale > 1 and offset_s >= 0')
        else:raise ValueError('Unknown S-wave representation')
        if grid['maximum_depth_km']<nodes[-1]['depth_km']:raise ValueError('Travel-time coverage must include all velocity nodes')
    # The original table builder accepts the historic 1D format and normalized nodes.
    spec['format']='pyquakeloc.velocity_model.1d'
    return spec


def read_spec(path,kind=None):
    return normalize_spec(yaml.safe_load(Path(path).read_text()),kind)


def stage_model(config,stage):
    model=config['velocity_model']
    return model.get('stage_models',{}).get(stage,model)
