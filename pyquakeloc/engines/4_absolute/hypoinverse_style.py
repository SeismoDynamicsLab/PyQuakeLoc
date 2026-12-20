"""Python implementation of selected HYPOINVERSE 1.40 location routines.

HYLOC iteration/weighting, UTMCAL geometry and HYSOL error conventions.
See HYPOINVERSE_STYLE_GUIDE.md for unsupported native features.
"""
import numpy as np
from locator import HypocenterLocator, LocatorConfig, TravelTimeDomainError, KM_PER_DEG
from hypoinverse_core import source_svd, utm_offsets


def cosine_taper(values, near, far):
    if not 0 <= near < far:
        raise ValueError("Require 0 <= taper near < far")
    fraction = np.clip((np.asarray(values) - near) / (far - near), 0, 1)
    return 0.5 * (1 + np.cos(np.pi * fraction))


class HypoinverseStyleLocator(HypocenterLocator):
    def __init__(self, travel_time, config=None, station_delays=None):
        config = config or LocatorConfig(engine="hypoinverse_style")
        super().__init__(travel_time, config, station_delays)
        if (config.hypoinverse_eigenvalue_cutoff <= 0 or config.hypoinverse_damping <= 0
                or config.hypoinverse_reading_error_s < 0 or config.hypoinverse_error_coefficient < 0):
            raise ValueError("Invalid HYPOINVERSE solver/error parameters")
        self._minimum_iterations = max(config.hypoinverse_distance_start,
                                       config.hypoinverse_residual_start)
        if self._minimum_iterations < 1 or config.max_iterations < self._minimum_iterations:
            raise ValueError("max_iterations must reach DIS and RMS activation")
        for prefix in ("distance", "residual"):
            near = getattr(config, f"hypoinverse_{prefix}_near_factor")
            far = getattr(config, f"hypoinverse_{prefix}_far_factor")
            if not np.isfinite([near, far]).all() or not 0 <= near < far:
                raise ValueError(f"Invalid {prefix} taper factors")
        if not (config.hypoinverse_distance_cutoff_km > 0
                and config.hypoinverse_rms_floor_s > 0):
            raise ValueError("DIS and RMS floors must be positive")
        self._iteration = 1


    def _system(self, picks, lat, lon, depth, origin_correction, robust=True):
        dx,dy=utm_offsets(lat,lon,np.array([p["slat"] for p in picks]),
                         np.array([p["slon"] for p in picks]))
        distances=np.hypot(dx,dy)
        if (not np.isfinite(distances).all() or not np.isfinite(depth)
                or depth < 0 or depth > self.tt.max_depth
                or np.any(distances > self.tt.max_distance)):
            raise TravelTimeDomainError("Hypocenter/station distance outside travel-time table")
        az=np.trunc(np.degrees(np.arctan2(dx,dy)))
        angles=np.radians(az)
        values=np.array([self.tt.partials(depth,d,p["phase"],p.get("receiver_elevation_km",0.))
                         for p,d in zip(picks,distances)])
        if getattr(self.tt, "backend", "") == "hytrt_gradient":
            # HYLOC assigns P travel time to integer MTCAL (centiseconds)
            # before applying POS to S arrivals.
            ratios=np.array([self.tt.ratio if p["phase"]=="S" else 1. for p in picks])
            values[:,0]=np.trunc(values[:,0]/ratios*100)*.01*ratios
        elif getattr(self.tt, "backend", "") == "hytrh_homogeneous":
            values[:,0]=np.trunc(values[:,0]*100)*.01
        G=np.column_stack([-values[:,1]*np.sin(angles),-values[:,1]*np.cos(angles),
                           values[:,2],np.ones(len(picks))])
        r=np.array([p["obs_tt"]-origin_correction-v[0]-
                    self.delays.get((p["station"],p["phase"]),0.)
                    for p,v in zip(picks,values)])
        w=np.array([1/(self.cfg.sigma_p if p["phase"]=="P" else self.cfg.sigma_s)**2
                    for p in picks])
        for i, pick in enumerate(picks):
            phase_sigma = self.cfg.sigma_p if pick["phase"] == "P" else self.cfg.sigma_s
            # A supplied sigma is multiplied by the configured phase scale.
            # For S this preserves the persistent s_downweighted variant.
            supplied_sigma = pick.get("uncertainty_s")
            if supplied_sigma is not None:
                reference = pick.get("reference_sigma_s", phase_sigma)
                w[i] *= (reference / supplied_sigma) ** 2
            w[i] *= pick.get("weight", 1.0) ** 2
            code = pick.get("weight_code")
            if code is not None:
                w[i] *= ([1., .75, .5, .25][int(code)] if code < 4 else 0.) ** 2
        if self._iteration >= self.cfg.hypoinverse_distance_start:
            station_distances = {}
            for pick, distance in zip(picks, distances):
                station_distances[pick["station"]] = distance
            ordered = sorted(set(distance for distance, weight in zip(distances, w)
                                 if weight > 0))
            if not ordered:
                return G, r, w, az
            d2 = ordered[min(1, len(ordered) - 1)]
            scale = max(d2, self.cfg.hypoinverse_distance_cutoff_km)
            w *= cosine_taper(distances, scale * self.cfg.hypoinverse_distance_near_factor,
                              scale * self.cfg.hypoinverse_distance_far_factor) ** 2
        if robust and self._iteration >= self.cfg.hypoinverse_residual_start and w.sum() > 0:
            for _ in range(2):  # HYLOC NRES=2
                if w.sum() <= 0:
                    break
                rmswt = np.sqrt(np.average(r ** 2, weights=w))
                scale = max(rmswt, self.cfg.hypoinverse_rms_floor_s)
                w *= cosine_taper(np.abs(r), scale * self.cfg.hypoinverse_residual_near_factor,
                                  scale * self.cfg.hypoinverse_residual_far_factor) ** 2
        if w.sum() > 0:
            # HYLOC normalizes the amplitude weights to mean 1 among nonzeros.
            w *= (np.count_nonzero(w > 0) / np.sqrt(w).sum()) ** 2
        return G, r, w, az % 360

    def _iterate_source(self,picks,lat,lon,dep,ot):
        # HYLOC default CON/DAM controls, with an explicit numerical safety cap.
        dep = 7. if dep == 0 else dep
        free=False
        best_rms=old_rms=length=10000.
        update=np.zeros(4)
        backups=0
        for itr in range(1,self.cfg.max_iterations+102):
            self._iteration=itr
            G,r,w,_=self._system(picks,lat,lon,dep,ot)
            if np.count_nonzero(np.sqrt(w)>.1)<4:
                return None
            rms=float(np.sqrt(np.average(r*r,weights=w)))
            done=(itr>max(self.cfg.hypoinverse_distance_start,
                          self.cfg.hypoinverse_residual_start) and (
                ((abs(old_rms-rms)<.001 or length<.04) and free) or
                (itr>self.cfg.max_iterations and rms<best_rms+.02)))
            if done:
                return lat,lon,dep,ot,itr-1,itr<=self.cfg.max_iterations,False
            if rms>best_rms+.02:
                backups+=1
                old_rms=rms
                best_rms=min(best_rms,rms)
                update*=(-.6 if backups==1 else .4)
                length*=.6 if backups==1 else .4
            else:
                columns=[0,1,2,3] if free else [0,1,3]
                A=G[:,columns]*np.sqrt(w)[:,None]
                damping=self.cfg.hypoinverse_damping*(.5 if itr>int(self.cfg.max_iterations*.6) else 1)
                step,_,_=source_svd(A,r*np.sqrt(w),self.cfg.hypoinverse_eigenvalue_cutoff,damping)
                update=np.zeros(4)
                update[columns]=step
                if dep+update[2]<0:
                    factor=-.5*dep/update[2]
                    update*=factor
                if abs(update[2])>30:
                    update[2]*=30/(abs(update[2])+30)
                old_rms=rms
                best_rms=min(best_rms,rms)
                backups=0
                length=float(np.linalg.norm(update[:3]))
                if length>50:
                    update*=50/length
                    length=float(np.linalg.norm(update[:3]))
            newdep=dep+update[2]
            if not self.min_depth<=newdep<=self.max_depth:
                # PyQuakeLoc's explicitly requested depth bounds remain binding.
                newdep=float(np.clip(newdep,self.min_depth,self.max_depth))
            ot+=update[3]
            lat+=update[1]/KM_PER_DEG
            lon+=update[0]/(KM_PER_DEG*np.cos(np.radians(lat)))
            dep=newdep
            if length<7:
                free=True
        return lat,lon,dep,ot,itr-1,False,True

    def locate(self, picks, latitude, longitude, depth, origin_correction=0.0):
        if len(picks) < 5 or len({p["station"] for p in picks}) < 4:
            return None
        seen = set()
        for p in picks:
            key = (p["station"], p["phase"])
            if key in seen:
                raise ValueError(f"Duplicate station/phase: {key}")
            seen.add(key)
            code = p.get("weight_code")
            if code is not None and (int(code) != code or not 0 <= code <= 9):
                raise ValueError("weight_code must be an integer in 0..9")
            if p["phase"] not in {"P", "S"}:
                raise ValueError("Only P and S phases are supported")
            for name in ("slat", "slon", "obs_tt"):
                if not np.isfinite(p[name]):
                    raise ValueError(f"Non-finite {name}")
            if not np.isfinite(p.get("weight", 1.0)) or not 0 <= p.get("weight", 1.0) <= 1:
                raise ValueError("pick weight must be finite and in [0, 1]")
            if p.get("uncertainty_s") is not None and (
                    not np.isfinite(p["uncertainty_s"]) or p["uncertainty_s"] <= 0):
                raise ValueError("uncertainty_s must be finite and positive")
        try:
            result = super().locate(picks, latitude, longitude, depth, origin_correction)
        except TravelTimeDomainError:
            return None
        if result is None:
            return None
        _, r, base_w, _ = self._system(picks, result["latitude"], result["longitude"],
                                       result["depth_model_km"], result["origin_correction_s"],
                                       robust=False)
        _, _, final_w, _ = self._system(picks, result["latitude"], result["longitude"],
                                        result["depth_model_km"], result["origin_correction_s"])
        result["rms_before_residual_weighting_s"] = float(np.sqrt(np.average(r*r, weights=base_w)))
        result["rms_unweighted_s"] = float(np.sqrt(np.mean(r*r)))
        result["n_used"] = int(np.count_nonzero(final_w > 0))
        result["n_rejected"] = len(picks) - result["n_used"]
        result["location_engine"] = "hypoinverse_style"
        # Fixed score across all starts; no location-dependent or residual weights.
        fixed_w = np.array([p.get("weight", 1.0) /
                            p.get("uncertainty_s", self.cfg.sigma_p if p["phase"] == "P"
                                  else self.cfg.sigma_s) ** 2 for p in picks])
        result["selection_rms_s"] = float(np.sqrt(np.average(r*r, weights=fixed_w)))
        if result["n_used"] <= 4:
            result["converged"] = False
            result["quality_flags"] += ";insufficient_redundancy"
        return result

    def _solution_key(self, solution):
        flags = set(solution["quality_flags"].split(";"))
        invalid = (not solution["converged"] or bool(flags & {
            "rank_deficient", "solver_stalled", "depth_boundary", "ill_conditioned"}))
        return invalid, solution["selection_rms_s"], solution["condition"]


def make_locator(travel_time, config=None, station_delays=None):
    config = config or LocatorConfig()
    if config.engine != "hypoinverse_style":
        raise ValueError("Only hypoinverse_style absolute location is supported")
    return HypoinverseStyleLocator(travel_time, config, station_delays)
