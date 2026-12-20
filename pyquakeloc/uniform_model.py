"""Analytic uniform-medium travel times with mean-sea-level receiver depths."""
import math
import json
import struct
from pathlib import Path


class UniformTravelTime:
    def __init__(self,vp,vs,max_depth,max_distance):
        self.surface_vp=float(vp);self.surface_vs=float(vs)
        if not 0<self.surface_vs<self.surface_vp:raise ValueError('Require Vp > Vs > 0')
        self.max_depth=float(max_depth);self.max_distance=float(max_distance);self.delta=0.
        self.backend='uniform_0d'

    def partials(self,depth,distance,phase,receiver_elevation_km=0.):
        if not all(math.isfinite(v) for v in (depth,distance,receiver_elevation_km)) or not 0<=depth<=self.max_depth or not 0<=distance<=self.max_distance:
            from locator import TravelTimeDomainError
            raise TravelTimeDomainError('Outside uniform-model bounds')
        if phase.upper() not in ('P','S'):raise ValueError('Expected P or S')
        v=self.surface_vp if phase.upper()=='P' else self.surface_vs
        vertical=depth+receiver_elevation_km;length=math.hypot(distance,vertical)
        return (length/v, distance/(v*length) if length else 0., vertical/(v*length) if length else 0.)

    def time(self,*args,**kwargs):return self.partials(*args,**kwargs)[0]


def write_uniform_table(spec,path):
    """Write exact grid samples for artifact contracts; solvers use analytic 0D."""
    import numpy as np
    path=Path(path);grid=spec['grid'];step=float(grid['spacing_km'])
    nx=math.ceil(grid['maximum_horizontal_distance_km']/step)+1;nz=math.ceil(grid['maximum_depth_km']/step)+1
    radius=np.hypot(np.arange(nx)[:,None]*step,np.arange(nz)[None,:]*step)
    h=spec['homogeneous']
    with path.open('wb') as out:
        out.write(struct.pack('iid',nx,nz,step))
        for speed in (h['vp_km_s'],h['vs_km_s']):(radius/speed).astype(np.float64).tofile(out)
    sidecar=path.with_suffix(path.suffix+'.metadata.json')
    import hashlib
    sidecar.write_text(json.dumps({'model_id':spec['model']['id'],'model_type':'0d','artifact_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'grid':grid},indent=2)+'\n')
    return path,sidecar
