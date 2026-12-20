"""HYTRH homogeneous-layer travel times, translated from USGS HYPOINVERSE 1.40.

Source: hytrh.for (HYTRH/HYTID/HYDID), downloaded from the USGS release.
Layer velocities must strictly increase. This model intentionally ignores station
elevation, matching HYTRH; it is not the HYPOELLIPSE elevation-aware model.
"""
import numpy as np


class HomogeneousLayerTravelTime:
    def __init__(self, depths, vp, vs, max_depth=60.0, max_distance=500.0):
        self.depths = np.asarray(depths, float)
        self.vp, self.vs = np.asarray(vp, float), np.asarray(vs, float)
        if (len(self.depths) < 1 or self.vp.shape != self.depths.shape
                or self.vs.shape != self.depths.shape or self.depths[0] != 0
                or not np.isfinite(np.r_[self.depths, self.vp, self.vs]).all()
                or np.any(np.diff(self.depths) <= 0)
                or np.any(np.diff(self.vp) <= 0) or np.any(np.diff(self.vs) <= 0)
                or np.any(self.vs <= 0) or np.any(self.vp <= self.vs)):
            raise ValueError("Require increasing layer tops starting at 0 and increasing positive Vp > Vs")
        self.max_depth, self.max_distance = float(max_depth), float(max_distance)
        self.delta = 0.0  # analytic derivatives, no grid spacing
        self.surface_vp, self.surface_vs = self.vp[0], self.vs[0]
        self.thickness = np.diff(self.depths)
        self.backend = "hytrh_homogeneous"

    @classmethod
    def from_file(cls, path, **kwargs):
        # Explicit layer-top format avoids reinterpreting gradient nodes as layers.
        table = np.loadtxt(path, comments="#", ndmin=2)
        if table.shape[1] != 3:
            raise ValueError("Layer model requires three columns: top_depth_km vp_km_s vs_km_s")
        return cls(table[:, 0], table[:, 1], table[:, 2], **kwargs)

    def _intercepts(self, j, k, v):
        if k == 0:
            return 0.0, 0.0
        q = np.sqrt(v[k]**2 - v[:k]**2)
        factor = np.where(np.arange(k) >= j, 2., 1.)
        tint = np.sum(factor*self.thickness[:k]*q/(v[:k]*v[k]))
        dint = np.sum(factor*self.thickness[:k]*v[:k]/q)
        return tint, dint

    def partials(self, depth, distance, phase, receiver_elevation_km=0.0):
        if (not np.isfinite([depth, distance]).all() or depth < 0
                or depth > self.max_depth or distance < 0 or distance > self.max_distance):
            from locator import TravelTimeDomainError
            raise TravelTimeDomainError("Outside homogeneous-model bounds")
        if phase.upper() not in {"P", "S"}:
            raise ValueError("Expected P or S")
        v = self.vp if phase.upper() == "P" else self.vs
        z, dx = float(depth), float(distance)
        j = int(np.searchsorted(self.depths, z, side="right") - 1)
        tk = z - self.depths[j]
        tmin, kbest = np.inf, None
        xov = np.inf
        for k in range(j+1, len(v)):
            tint, dint = self._intercepts(j, k, v)
            q = np.sqrt(v[k]**2-v[j]**2)
            tint -= tk*q/(v[k]*v[j])
            dint -= tk*v[j]/q
            if k == j+1:
                same, _ = self._intercepts(j, j, v)
                xov = v[k]*v[j]*(tint-same)/(v[k]-v[j])
            trial = tint + dx/v[k]
            if trial <= tmin and dint <= dx:
                tmin, kbest = trial, k

        def refracted():
            return (float(tmin), 1./v[kbest],
                    -np.sqrt(v[kbest]**2-v[j]**2)/(v[kbest]*v[j]))

        if kbest is not None and dx >= xov:
            return refracted()
        if j == 0:
            radius = np.hypot(z, dx)
            direct = radius/v[0]
            if kbest is not None and direct >= tmin:
                return refracted()
            return float(direct), (dx/(v[0]*radius) if radius else 0.), (z/(v[0]*radius) if radius else 0.)

        # Retain the ray-shooting tolerances and stabilizers of HYTRH.
        tk2 = tk*tk+0.000001
        big, little = dx, dx*tk/z
        def emergence(x):
            return x/np.sqrt(x*x+tk2)
        def horizontal(u):
            return tk*u/np.sqrt(1.000001-u*u) + np.sum(
                self.thickness[:j]*u/np.sqrt(v[j]**2/v[:j]**2-u*u))
        ub, ul = emergence(big), emergence(little)
        dbig, dlittle = horizontal(ub), horizontal(ul)
        u = None
        for iteration in range(1, 26):
            span = dbig-dlittle
            if span < .02:
                break
            trial = little+(dx-dlittle)*(big-little)/span
            candidate = emergence(trial)
            dtrial = horizontal(candidate)
            error = dx-dtrial
            if abs(error) <= .02 or (iteration > 10 and candidate > .9999):
                u = candidate
                break
            if error < 0:
                big, dbig = trial, dtrial
            else:
                little, dlittle = trial, dtrial
        if u is None:
            u = emergence(.5*(big+little))
        if u > .9999:
            tint, _ = self._intercepts(j, j, v)
            direct = tint + dx/v[j]
            if kbest is not None and direct >= tmin:
                return refracted()
            return float(direct), 1./v[j], 0.
        sr = np.sqrt(1-u*u)
        q = np.sqrt(v[j]**2/v[:j]**2-u*u)
        direct = tk/(v[j]*sr)+np.sum(self.thickness[:j]*v[j]/(v[:j]**2*q))
        if kbest is not None and direct >= tmin:
            return refracted()
        vtk = self.thickness[:j]/(v[:j]**2*q**3)
        alpha = tk/sr**3 + np.sum(vtk*v[j]**2)
        beta = tk*u/(v[j]*sr**3) + np.sum(vtk*v[j]*u)
        dr = beta/alpha
        dz = (1-v[j]*u*dr)/(v[j]*sr)
        return float(direct), float(dr), float(dz)

    def time(self, *args, **kwargs):
        return self.partials(*args, **kwargs)[0]


def source_svd(A, b, eig_tol=.012, damping=.9):
    """HYSOL update: absolute cutoff and 1/(singular + .006), no column scaling."""
    U, singular, vt = np.linalg.svd(A, full_matrices=False)
    retained = singular > eig_tol
    factors = np.where(retained, 1/(singular+.006), 0.)
    return damping * (vt.T @ (factors*(U.T @ b))), singular, int(retained.sum())


def source_covariance(A, rms, reading_error=.15, error_coefficient=1., eig_tol=.012):
    """HYSOL covariance, in the caller's parameter ordering."""
    _, singular, vt = np.linalg.svd(A, full_matrices=False)
    variance = reading_error**2 + error_coefficient*rms**2
    return variance * ((vt.T/(singular**2+eig_tol**2)) @ vt)

class GradientTableTravelTime:
    """HYCRT/HYTRT fixed-width reduced-time table and quadratic interpolation."""
    def __init__(self, path, vp_vs_ratio=1.78, max_depth=None, max_distance=500.):
        from functools import lru_cache
        with open(path) as f:
            header = f.readline().rstrip("\n")
            count = int(header[20:22])
            self.redv = float(header[22:30])
            self.depths = np.array([float(fld) for fld in self._fields(f.readline(), 5)])[:count]
            velocities = np.array([float(fld) for fld in self._fields(f.readline(), 5)])[:count]
            line = f.readline()
            self.dd1, self.nd1, self.dd2, self.nd2 = (
                float(line[:7]), int(line[7:10]), float(line[10:17]), int(line[17:20]))
            line = f.readline()
            self.dz1, self.nz1, self.dz2, self.nz2 = (
                float(line[:7]), int(line[7:10]), float(line[10:17]), int(line[17:20]))
            nd, nz = self.nd1+self.nd2+1, self.nz1+self.nz2+1
            rows=[]
            for _ in range(nz):
                f.readline()  # depth, velocity, horizontal-ray emergence distance
                values=[]
                while len(values) < nd:
                    line=f.readline()
                    if not line:
                        raise ValueError("Incomplete CRT travel-time table")
                    values.extend(int(s) for s in self._fields(line, 6))
                if len(values) != nd:
                    raise ValueError("Invalid CRT row width")
                rows.append(values)
        self.table=np.array(rows, float)
        self.surface_vp=velocities[0]
        self.surface_vs=self.surface_vp/vp_vs_ratio
        self.ratio=vp_vs_ratio
        self.max_depth=float(max_depth or (self.nz1*self.dz1+self.nz2*self.dz2))
        self.max_distance=float(max_distance)
        self.delta=0.
        self.backend="hytrt_gradient"
        self._at_depth=lru_cache(maxsize=256)(self._at_depth)

    @staticmethod
    def _fields(line, width):
        line=line.rstrip("\n")
        return [line[i:i+width] for i in range(0,len(line),width) if line[i:i+width].strip()]

    @staticmethod
    def _index(value, step1, n1, step2, n2, lower_uses_second=True):
        boundary=n1*step1
        if ((not n1 or not step1 or value > boundary)
                and step2 and n2 and lower_uses_second):
            t=(value-boundary)/step2
            i=max(n1+2,min(int(n1+t+1.5001),n1+n2))
            return i-1,t-(i-n1-1),step2
        i=max(2,min(int(value/step1+1.5),n1))
        return i-1,value/step1-(i-1),step1

    @staticmethod
    def _coeff(x, inside):
        if inside:
            return np.array([x*.5*(x-1),1-x*x,x*.5*(x+1)]),np.array([x-.5,-2*x,x+.5])
        return np.array([0.,1-x,x]),np.array([0.,-1.,1.])

    def _at_depth(self, depth):
        # HYTRT tests GD2 (distance grid) for the lower depth branch.
        i,x,h=self._index(depth,self.dz1,self.nz1,self.dz2,self.nz2,
                           bool(self.nd2 and self.dd2))
        c,d=self._coeff(x,depth <= self.nz1*self.dz1+self.nz2*self.dz2)
        times=(c@self.table[i-1:i+2]+32000)/2000.
        deriv=d@self.table[i-1:i+2]/(2000*h)
        indices=np.arange(self.table.shape[1])
        distance=np.where(indices <= self.nd1,indices*self.dd1,
                          self.nd1*self.dd1+(indices-self.nd1)*self.dd2)
        return times+distance*self.redv,deriv

    def partials(self, depth, distance, phase, receiver_elevation_km=0.):
        from locator import TravelTimeDomainError
        if not np.isfinite([depth,distance]).all() or not (
                0 <= depth <= self.max_depth and 0 <= distance <= self.max_distance):
            raise TravelTimeDomainError("Outside configured CRT domain")
        if phase.upper() not in {"P","S"}:
            raise ValueError("Expected P or S")
        times,dz=self._at_depth(float(depth))
        j,x,h=self._index(distance,self.dd1,self.nd1,self.dd2,self.nd2)
        c,d=self._coeff(x,distance <= self.nd1*self.dd1+self.nd2*self.dd2)
        ratio=1. if phase.upper()=="P" else self.ratio
        return (float(c@times[j-1:j+2])*ratio,
                max(float(d@times[j-1:j+2]/h),0.)*ratio,
                float(c@dz[j-1:j+2])*ratio)

    def time(self,*args,**kwargs):
        return self.partials(*args,**kwargs)[0]


def utm_offsets(lat, lon, station_lat, station_lon):
    """UTMCAL constants and series, east/north km in signed-longitude convention."""
    a,esq=6378206.4,.00676866
    rad=.0174532
    olat,alat=np.asarray(lat)*rad,np.asarray(station_lat)*rad
    slat,clat,tlat=np.sin(alat),np.cos(alat),np.tan(alat)
    eps=esq/(1-esq)
    bn=a/np.sqrt(1-esq*slat*slat)
    t,c=tlat*tlat,eps*clat*clat
    aa=(np.asarray(station_lon)-lon)*rad*clat
    def meridian(deg,r):
        return 111132.0894*deg-16216.94*np.sin(2*r)+17.21*np.sin(4*r)-.02*np.sin(6*r)
    x=bn*(aa+(1-t+c)*aa**3/6+(5-18*t+t*t+72*c-58*eps)*aa**5/120)
    y=(meridian(station_lat,alat)-meridian(lat,olat)+bn*tlat*(
        aa**2/2+(5-t+9*c+4*c*c)*aa**4/24+(61-58*t+t*t+600*c-330*eps)*aa**6/720))
    return x/1000,y/1000

