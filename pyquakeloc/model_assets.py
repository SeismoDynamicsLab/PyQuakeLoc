"""Prepare an immutable, content-addressed table using the bundled model builder."""
from pathlib import Path
import hashlib
import json
import os
import tempfile

import yaml

from pyquakeloc.contracts import load_module


def _configure_asset(config, build=False, strict=False, kind=None):
    model = config['velocity_model']
    manifest_file = model.get('manifest_file')
    if not manifest_file:
        return config
    source = Path(manifest_file)
    from pyquakeloc.model_spec import read_spec
    manifest = read_spec(source,kind)
    nodes=manifest['p_velocity_nodes'];swave=manifest['s_wave'];grid=manifest['grid']
    # Hash the source files as well: an edited source must never reuse stale tables.
    digest = hashlib.sha256(source.read_bytes() + (b"\0"+kind.encode() if kind else b""))
    for item in manifest.get('sources', []):
        if 'path' in item:
            path = source.parent / item['path']
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if item.get('sha256') and item['sha256'] != actual:
                raise ValueError(f'Model source hash mismatch: {path}')
            digest.update(actual.encode())
    target = Path(config['project'].get('cache_dir', config['project']['output_dir'])) / 'models' / digest.hexdigest() / 'travel_times.pkl'
    nodes = manifest['p_velocity_nodes']
    vp = float(nodes[0]['vp_km_s'])
    swave = manifest['s_wave']
    vs = (vp / float(swave['scale']) if swave['representation'] == 'affine_p_travel_time'
          else float(nodes[0]['vs_km_s']))
    if strict and not model.get('allow_stage_overrides',False):
        import math
        expected={'surface_vp_km_s':vp,'surface_vs_km_s':vs,'vp_vs_ratio':vp/vs,
                  'travel_time_file':str(target),'source_profile_file':str(target)}
        for key,value in expected.items():
            supplied=model.get(key)
            matches=(math.isclose(float(supplied),value,rel_tol=1e-8) if isinstance(value,float) and supplied is not None else supplied==value)
            if supplied is not None and not matches:
                raise ValueError(f'velocity_model.{key} conflicts with manifest_file; remove the redundant value')
        for section in (config['associate']['pyocto']['receiver_elevation'],config['absolute']):
            for key,value in [('surface_vp_km_s',vp),('surface_vs_km_s',vs)]:
                if section.get(key) is not None and not math.isclose(float(section[key]),value,rel_tol=1e-8):
                    raise ValueError(f'{key} conflicts with the shared model; use velocity_model.allow_stage_overrides=true for an explicit experiment')
        custom=config['absolute'].get('travel_time_file')
        if custom is not None and custom!=str(target):
            raise ValueError('absolute.travel_time_file overrides the shared model; set allow_stage_overrides=true explicitly')
    model.update(type=manifest['model'].get('type','1d'),grid=manifest['grid'],
                 travel_time_file=str(target), source_profile_file=str(target),
                 surface_vp_km_s=vp, surface_vs_km_s=vs, vp_vs_ratio=vp/vs)
    elevation = config['associate']['pyocto']['receiver_elevation']
    for key,value in [('surface_vp_km_s',vp),('surface_vs_km_s',vs)]:
        if not model.get('allow_stage_overrides',False) or elevation.get(key) is None:
            elevation[key]=value
    if build:
        helper = load_module(config['project']['root'],
                             'engines/3_associate/velocity_models/build_1d_tt.py', 'package_model_builder')
        # The audited builder performs its full schema validation before compiling.
        # Normalize the public model without changing the original builder.
        import fcntl
        target.parent.mkdir(parents=True, exist_ok=True)
        with (target.parent / '.build.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            metadata = target.with_suffix('.pkl.metadata.json')
            valid = False
            if target.is_file() and metadata.is_file():
                saved = json.loads(metadata.read_text())
                valid = saved.get('artifact_sha256') == hashlib.sha256(target.read_bytes()).hexdigest()
            if not valid:
                with tempfile.TemporaryDirectory(dir=target.parent) as temporary:
                    normalized=Path(temporary)/'normalized_model.yaml'
                    for record in manifest.get('sources',[]):
                        if record.get('path'):record['path']=str((source.parent/record['path']).resolve())
                    normalized.write_text(yaml.safe_dump(manifest))
                    if model['type']=='0d':
                        from pyquakeloc.uniform_model import write_uniform_table
                        built,sidecar=write_uniform_table(manifest,Path(temporary)/target.name)
                    else:
                        built, sidecar = helper.build(normalized, Path(temporary) / target.name)
                    saved = json.loads(sidecar.read_text())
                    saved['artifact'] = str(target)
                    saved['manifest']=str(source)
                    saved['manifest_sha256']=hashlib.sha256(source.read_bytes()).hexdigest()
                    os.replace(built, target)
                    metadata.write_text(json.dumps(saved, indent=2) + '\n')
    return config


def configure_model(config, build=False, strict=False):
    """Resolve centralized 0D/1D definitions and independent stage choices."""
    from copy import deepcopy
    from pyquakeloc.model_spec import STAGES,read_spec
    _configure_asset(config,build=build,strict=strict)
    shared=config['velocity_model']
    if not shared.get('manifest_file'):return config
    stage_models={}
    for stage in STAGES:
        selection=shared.get('stage_types',{}).get(stage,'shared')
        if selection not in ('shared','0d','1d'):raise ValueError('Invalid model selection for '+stage)
        kind=shared['type'] if selection=='shared' else selection
        file=shared['manifest_file']
        if kind==shared['type']:
            asset={k:deepcopy(v) for k,v in shared.items() if k not in ('stage_models','stage_types')}
        else:
            scratch={'project':config['project'],'velocity_model':{'manifest_file':file},
                     'associate':{'pyocto':{'receiver_elevation':{}}},'absolute':{}}
            _configure_asset(scratch,build=build,kind=kind)
            asset=scratch['velocity_model']
        spec=read_spec(file,kind)
        asset['spec_sha256']=hashlib.sha256(Path(file).read_bytes()).hexdigest()
        asset['s_wave']=spec['s_wave']
        if config['region']['depth_range_km'][1]>spec['grid']['maximum_depth_km']:
            raise ValueError(stage+' model depth coverage must include region.depth_range_km')
        stage_models[stage]=asset
    shared['stage_models']=stage_models
    association=stage_models['associate']
    spec=read_spec(association['manifest_file'],association['type'])
    config['associate']['pyocto']['model_type']='0d' if association['type']=='0d' else '1d_fmm'
    config['associate']['pyocto']['receiver_elevation'].update(surface_vp_km_s=association['surface_vp_km_s'],surface_vs_km_s=association['surface_vs_km_s'])
    g=config['associate']['gamma']
    if association['type']=='0d':
        g.update(velocity_model='homogeneous',vp_km_s=association['surface_vp_km_s'],vs_km_s=association['surface_vs_km_s'])
    else:
        nodes=deepcopy(spec['p_velocity_nodes']);limit=spec['grid']['maximum_depth_km']
        if nodes[-1]['depth_km']<limit:nodes.append(dict(nodes[-1],depth_km=limit))
        sw=spec['s_wave']
        g.update(velocity_model='eikonal',eikonal={'z_km':[n['depth_km'] for n in nodes],
           'p_km_s':[n['vp_km_s'] for n in nodes],
           's_km_s':[n['vs_km_s'] if sw['representation']=='velocity_nodes' else n['vp_km_s']/sw['scale'] for n in nodes],
           'grid_spacing_km':spec['grid']['spacing_km']})
    absolute=stage_models['absolute']
    config['absolute']['travel_time_file']=absolute['travel_time_file']
    config['absolute']['surface_vp_km_s']=absolute['surface_vp_km_s']
    config['absolute']['surface_vs_km_s']=absolute['surface_vs_km_s']
    if config['absolute']['hypoinverse']['vp_vs_ratio'] is None:
        config['absolute']['hypoinverse']['vp_vs_ratio']=absolute['vp_vs_ratio']
    return config
