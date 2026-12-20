#!/usr/bin/env python3
"""Region-agnostic single-event absolute earthquake location."""

from __future__ import annotations

import csv
import struct
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

import numpy as np

KM_PER_DEG = 111.19


class TravelTimeDomainError(ValueError):
    """A trial hypocenter requires travel times outside the model."""


class FMMTravelTime:
    """PyOcto VelocityModel1D binary travel-time table."""

    def __init__(self, path, surface_vp, surface_vs):
        self.surface_vp = float(surface_vp)
        self.surface_vs = float(surface_vs)
        with open(path, "rb") as f:
            nx, nz, delta = struct.unpack("iid", f.read(16))
            count = nx * nz
            tp = np.fromfile(f, np.float64, count=count)
            ts = np.fromfile(f, np.float64, count=count)
        if tp.size != count or ts.size != count:
            raise ValueError(f"Incomplete FMM table: {path}")
        self.tp = tp.reshape(nx, nz).T
        self.ts = ts.reshape(nx, nz).T
        self.delta = float(delta)
        self.max_distance = (nx - 1) * self.delta
        self.max_depth = (nz - 1) * self.delta

    def _interp(self, grid, depth, distance):
        if (not np.isfinite([depth, distance]).all() or not 0 <= depth <= self.max_depth
                or not 0 <= distance <= self.max_distance):
            raise TravelTimeDomainError("Depth/distance outside the travel-time table")
        z, x = float(depth), float(distance)
        iz = min(int(z / self.delta), grid.shape[0] - 2)
        ix = min(int(x / self.delta), grid.shape[1] - 2)
        fz = z / self.delta - iz
        fx = x / self.delta - ix
        return (
            grid[iz, ix] * (1 - fz) * (1 - fx)
            + grid[iz + 1, ix] * fz * (1 - fx)
            + grid[iz, ix + 1] * (1 - fz) * fx
            + grid[iz + 1, ix + 1] * fz * fx
        )

    def time(self, depth, distance, phase, receiver_elevation_km=0.0):
        grid = self.tp if phase.upper() == "P" else self.ts
        value = self._interp(grid, depth, distance)
        if receiver_elevation_km == 0:
            return value
        eps = max(self.delta, 0.05)
        xm = max(distance - eps, 0.0)
        xp = min(distance + eps, self.max_distance)
        ray_p = (self._interp(grid, depth, xp) - self._interp(grid, depth, xm)) / (xp - xm)
        velocity = self.surface_vp if phase.upper() == "P" else self.surface_vs
        vertical_slowness = np.sqrt(max(velocity ** -2 - ray_p**2, 0.0))
        return value + receiver_elevation_km * vertical_slowness

    def partials(self, depth, distance, phase, receiver_elevation_km=0.0):
        eps = max(self.delta, 0.05)
        fun = lambda z, x: self.time(z, x, phase, receiver_elevation_km)
        value = fun(depth, distance)
        xm, xp = max(distance - eps, 0.0), min(distance + eps, self.max_distance)
        zm, zp = max(depth - eps, 0.0), min(depth + eps, self.max_depth)
        dtdx = (fun(depth, xp) - fun(depth, xm)) / (xp - xm)
        dtdz = (fun(zp, distance) - fun(zm, distance)) / (zp - zm)
        return value, dtdx, dtdz


class ScaledTravelTime:
    """Sensitivity wrapper for a uniform velocity scaling of an existing table."""

    def __init__(self, base, velocity_scale):
        if velocity_scale <= 0:
            raise ValueError("velocity_scale must be positive")
        self.base = base
        self.velocity_scale = float(velocity_scale)
        for name in ("delta", "max_distance", "max_depth", "surface_vp", "surface_vs"):
            setattr(self, name, getattr(base, name))

    def time(self, *args, **kwargs):
        return self.base.time(*args, **kwargs) / self.velocity_scale

    def partials(self, *args, **kwargs):
        return tuple(value / self.velocity_scale
                     for value in self.base.partials(*args, **kwargs))


def load_station_delays(path, min_events=0, max_mad_s=float("inf")):
    """Load fixed, independently calibrated station delays.

    Required columns are ``station,phase,delay_s``.  When ``n_events`` and
    ``mad_s`` are present, unreliable rows are excluded using the configured
    thresholds.  Delays are never estimated together with an event location.
    """
    if not path:
        return {}
    delays = {}
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            if row.get("n_events") and int(row["n_events"]) < min_events:
                continue
            if row.get("mad_s") and float(row["mad_s"]) > max_mad_s:
                continue
            delays[(row["station"], row["phase"].upper())] = float(row["delay_s"])
    return delays


@dataclass
class LocatorConfig:
    engine: str = "hypoinverse_style"
    hypoinverse_distance_start: int = 4
    hypoinverse_distance_cutoff_km: float = 50.0
    hypoinverse_distance_near_factor: float = 1.0
    hypoinverse_distance_far_factor: float = 3.0
    hypoinverse_residual_start: int = 4
    hypoinverse_rms_floor_s: float = 0.16
    hypoinverse_residual_near_factor: float = 1.5
    hypoinverse_residual_far_factor: float = 3.0
    hypoinverse_eigenvalue_cutoff: float = 0.012
    hypoinverse_damping: float = 0.9
    hypoinverse_reading_error_s: float = 0.15
    hypoinverse_error_coefficient: float = 1.0
    sigma_p: float = 0.10
    sigma_s: float = 0.25
    max_iterations: int = 20
    min_depth_km: float = 0.05
    max_depth_km: float | None = None
    multistart_mode: str = "adaptive"
    depth_quantiles: tuple[float, ...] = (0.1, 0.3, 0.5, 0.7, 0.9)
    horizontal_d2_factors: tuple[float, ...] = (0.15,)
    maximum_horizontal_offset_km: float = 3.0
    trigger_gap_deg: float = 120.0
    trigger_condition: float = 1000.0
    trigger_shift_km: float = 3.0
    trigger_rms_s: float = 0.30


class HypocenterLocator(ABC):
    def __init__(self, travel_time, config=None, station_delays=None):
        self.tt = travel_time
        self.cfg = config or LocatorConfig()
        self.delays = station_delays or {}
        if self.cfg.engine != "hypoinverse_style":
            raise ValueError("Only hypoinverse_style absolute location is supported")
        if self.cfg.sigma_p <= 0 or self.cfg.sigma_s <= 0:
            raise ValueError("Phase uncertainties must be positive")
        self.min_depth = float(self.cfg.min_depth_km)
        self.max_depth = (self.tt.max_depth - 0.05 if self.cfg.max_depth_km is None
                          else float(self.cfg.max_depth_km))
        if not (0 <= self.min_depth < self.max_depth <= self.tt.max_depth):
            raise ValueError("Depth bounds must lie within the travel-time table")


    @abstractmethod
    def _system(self, picks, lat, lon, depth, origin_correction, robust=True):
        """Build travel-time derivatives, residuals and observation weights."""

    @abstractmethod
    def _iterate_source(self, picks, lat, lon, depth, origin_correction):
        """Return the source solution from the retained location engine."""

    def _second_station_distance(self, picks, lat, lon):
        klon = KM_PER_DEG * np.cos(np.radians(lat))
        distances = {}
        for pick in picks:
            dx = (pick["slon"] - lon) * klon
            dy = (pick["slat"] - lat) * KM_PER_DEG
            distances[pick["station"]] = float(np.hypot(dx, dy))
        ordered = sorted(distances.values())
        return ordered[min(1, len(ordered) - 1)] if ordered else 0.0

    def locate(self, picks, latitude, longitude, depth, origin_correction=0.0):
        if len(picks) < 4:
            return None
        lat, lon, dep, ot = map(float, (latitude, longitude, depth, origin_correction))
        try:
            self._system(picks, lat, lon, dep, ot, robust=False)
        except TravelTimeDomainError:
            return None
        state = self._iterate_source(picks, lat, lon, dep, ot)
        if state is None:
            return None
        lat, lon, dep, ot, iteration, converged, stalled = state
        condition, effective_rank = np.inf, 0
        G, r, w, az = self._system(picks, lat, lon, dep, ot, robust=True)
        if np.count_nonzero(w > 0) < 4 or not np.all(np.isfinite(r)):
            return None
        rms = float(np.sqrt(np.average(r**2, weights=w)))
        # Compare starts using fixed phase scales, independent of each start's
        # residual/distance reweighting. Keep weighted RMS for diagnostics.
        fixed_weights = np.asarray([
            1.0 / (self.cfg.sigma_p if p["phase"] == "P" else self.cfg.sigma_s) ** 2
            for p in picks])
        selection_rms = float(np.sqrt(np.average(r**2, weights=fixed_weights)))
        phase = np.asarray([p["phase"] for p in picks])
        phase_rms = {}
        for name in ("P", "S"):
            mask = phase == name
            phase_rms[name] = (float(np.sqrt(np.average(r[mask] ** 2, weights=w[mask])))
                               if np.any(mask) and np.sum(w[mask]) > 0 else np.nan)
        weighted_rss = float(r @ (w * r))
        A = G * np.sqrt(w)[:, None]
        residual_variance = np.nan
        leverage = np.full(len(r), np.nan)
        max_phase_leverage = np.nan
        max_station_leverage = np.nan
        effective_observations = np.nan
        rank_deficient = False
        try:
            # HYPOINVERSE uses an absolute singular-value cutoff in source units.
            U, singular, Vt = np.linalg.svd(A, full_matrices=False)
            cutoff = self.cfg.hypoinverse_eigenvalue_cutoff
            retained = singular >= cutoff
            effective_rank = int(retained.sum())
            condition = (float(singular[0] / singular[-1])
                         if singular[-1] > 0 else np.inf)
            rank_deficient = effective_rank < A.shape[1]
            dof = max(np.count_nonzero(w > 0) - effective_rank, 1)
            residual_variance = weighted_rss / dof
            leverage = np.sum(U[:, retained] ** 2, axis=1)
            max_phase_leverage = float(np.max(leverage))
            station_leverage = {}
            for pick, value in zip(picks, leverage):
                station_leverage[pick["station"]] = (
                    station_leverage.get(pick["station"], 0.0) + float(value))
            max_station_leverage = float(max(station_leverage.values()))
            effective_observations = float(
                np.sum(w) ** 2 / max(float(np.sum(w ** 2)), 1e-12))
            from hypoinverse_core import source_covariance
            covariance = source_covariance(
                A, rms, self.cfg.hypoinverse_reading_error_s,
                self.cfg.hypoinverse_error_coefficient,
                self.cfg.hypoinverse_eigenvalue_cutoff)

            horizontal_rms = float(np.sqrt(
                max(covariance[0, 0], 0) + max(covariance[1, 1], 0)))
            depth_standard_error = float(np.sqrt(max(covariance[2, 2], 0)))
            origin_time_error = float(np.sqrt(max(covariance[3, 3], 0)))
            eigenvalues, eigenvectors = np.linalg.eigh(covariance[:2, :2])
            order = np.argsort(eigenvalues)[::-1]
            major = float(np.sqrt(max(eigenvalues[order[0]], 0)))
            minor = float(np.sqrt(max(eigenvalues[order[1]], 0)))
            vector = eigenvectors[:, order[0]]
            ellipse_azimuth = float(np.degrees(np.arctan2(vector[0], vector[1])) % 180)

            spatial_values, spatial_vectors = np.linalg.eigh(covariance[:3, :3])
            spatial_order = np.argsort(spatial_values)[::-1]
            axes = np.sqrt(np.maximum(spatial_values[spatial_order], 0))
            axes = np.minimum(axes, 99.)
            vectors = spatial_vectors[:, spatial_order]
            axis_azimuths, axis_dips = [], []
            for vector3 in vectors.T:
                horizontal = float(np.hypot(vector3[0], vector3[1]))
                axis_azimuths.append(float(
                    np.degrees(np.arctan2(vector3[0], vector3[1])) % 180))
                axis_dips.append(float(np.degrees(
                    np.arctan2(abs(vector3[2]), horizontal))))
            # HYPOINVERSE-style ERH/ERZ are the largest horizontal and
            # vertical projections of the three one-standard-error axes.
            erh = float(np.max(axes * np.hypot(vectors[0, :], vectors[1, :])))
            erz = float(np.max(axes * np.abs(vectors[2, :])))
        except np.linalg.LinAlgError:
            covariance = np.full((4, 4), np.nan)
            erh = erz = major = minor = ellipse_azimuth = np.nan
            horizontal_rms = depth_standard_error = origin_time_error = np.nan
            axes = np.full(3, np.nan)
            axis_azimuths = axis_dips = [np.nan] * 3
        ordered = np.sort(az)
        gap = float(np.max(np.diff(np.r_[ordered, ordered[0] + 360]))) if len(ordered) > 1 else 360.0
        flags = []
        if gap >= 180: flags.append("large_gap")
        if condition >= 1e4: flags.append("ill_conditioned")
        if rank_deficient: flags.append("rank_deficient")
        if stalled: flags.append("solver_stalled")
        if not converged and iteration + 1 >= self.cfg.max_iterations:
            flags.append("max_iterations")
        if rms > self.cfg.trigger_rms_s: flags.append("high_rms")
        boundary_tolerance = max(self.tt.delta / 2, 0.05)
        if (dep <= self.min_depth + boundary_tolerance
                or dep >= self.max_depth - boundary_tolerance):
            flags.append("depth_boundary")
        horizontal_shift = np.hypot(
            (lat - latitude) * KM_PER_DEG,
            (lon - longitude) * KM_PER_DEG * np.cos(np.radians(latitude)),
        )
        if horizontal_shift > self.cfg.trigger_shift_km:
            flags.append("large_shift")
        return dict(latitude=lat, longitude=lon, depth_model_km=dep,
                    origin_correction_s=ot, rms_s=rms, selection_rms_s=selection_rms,
                    rms_p_s=phase_rms["P"], rms_s_s=phase_rms["S"],
                    erh_km=erh, erz_km=erz,
                    horizontal_rms_km=horizontal_rms,
                    depth_standard_error_km=depth_standard_error,
                    origin_time_error_s=origin_time_error,
                    error_major_km=major, error_minor_km=minor,
                    error_azimuth_deg=ellipse_azimuth,
                    error_major_95_km=2.44774683068 * major,
                    error_minor_95_km=2.44774683068 * minor,
                    depth_error_95_km=1.95996398454 * depth_standard_error,
                    origin_time_error_95_s=1.95996398454 * origin_time_error,
                    ellipsoid_axis1_km=float(axes[0]),
                    ellipsoid_axis2_km=float(axes[1]),
                    ellipsoid_axis3_km=float(axes[2]),
                    ellipsoid_axis1_azimuth_deg=axis_azimuths[0],
                    ellipsoid_axis2_azimuth_deg=axis_azimuths[1],
                    ellipsoid_axis3_azimuth_deg=axis_azimuths[2],
                    ellipsoid_axis1_dip_deg=axis_dips[0],
                    ellipsoid_axis2_dip_deg=axis_dips[1],
                    ellipsoid_axis3_dip_deg=axis_dips[2],
                    ellipsoid_axis1_95_km=2.79548348292 * axes[0],
                    ellipsoid_axis2_95_km=2.79548348292 * axes[1],
                    ellipsoid_axis3_95_km=2.79548348292 * axes[2],
                    reduced_chi_square=residual_variance,
                    weighted_residual_sum=weighted_rss,
                    max_phase_leverage=max_phase_leverage,
                    max_station_leverage=max_station_leverage,
                    effective_observations=effective_observations,
                    nobs=len(r), n_p=sum(p["phase"] == "P" for p in picks),
                    n_s=sum(p["phase"] == "S" for p in picks),
                    n_stations=len({p["station"] for p in picks}), gap_deg=gap,
                    condition=condition, effective_rank=effective_rank,
                    iterations=iteration + 1, converged=converged,
                    sigma_p_used_s=self.cfg.sigma_p,
                    sigma_s_used_s=self.cfg.sigma_s,
                    horizontal_shift_from_initial_km=float(horizontal_shift),
                    quality_flags=";".join(flags) if flags else "ok")

    def _solution_key(self, solution):
        flags = set(solution["quality_flags"].split(";"))
        invalid = not solution["converged"] or bool(flags & {
            "rank_deficient", "solver_stalled", "depth_boundary", "ill_conditioned"})
        return invalid, solution["selection_rms_s"], solution["condition"]

    def locate_multistart(self, picks, latitude, longitude, depths, offsets_km=(0.0,)):
        solutions = []
        klon = KM_PER_DEG * np.cos(np.radians(latitude))
        for depth in depths:
            for dx in offsets_km:
                for dy in offsets_km:
                    solution = self.locate(picks, latitude + dy / KM_PER_DEG,
                                           longitude + dx / klon, depth)
                    if solution:
                        solutions.append(solution)
        if not solutions:
            return None, []
        solutions.sort(key=self._solution_key)
        best = dict(solutions[0])
        best["trial_solution_count"] = len(solutions)
        best["trial_depth_span_km"] = float(np.ptp([x["depth_model_km"] for x in solutions]))
        if best["trial_depth_span_km"] > 3:
            flags = [flag for flag in best["quality_flags"].split(";") if flag != "ok"]
            best["quality_flags"] = ";".join(dict.fromkeys([*flags, "depth_unstable"]))
        return best, solutions

    def locate_adaptive(self, picks, latitude, longitude, input_depth,
                        requested_depths=(), requested_offsets=(0.0,)):
        if requested_depths:
            depths = list(requested_depths)
        elif self.cfg.multistart_mode == "adaptive":
            span = self.max_depth - self.min_depth
            depths = [input_depth] + [self.min_depth + q * span
                                      for q in self.cfg.depth_quantiles]
        else:
            depths = [input_depth]
        depths = sorted({float(np.clip(value, self.min_depth, self.max_depth))
                         for value in depths})
        offsets = tuple(requested_offsets) or (0.0,)
        best, solutions = self.locate_multistart(
            picks, latitude, longitude, depths, offsets)
        if not best:
            return None, []
        flags = set(str(best.get("quality_flags", "")).split(";"))
        trigger = (
            best["gap_deg"] >= self.cfg.trigger_gap_deg
            or best["condition"] >= self.cfg.trigger_condition
            or best["horizontal_shift_from_initial_km"] >= self.cfg.trigger_shift_km
            or best["rms_s"] >= self.cfg.trigger_rms_s
            or "depth_boundary" in flags
            or "solver_stalled" in flags
            or "max_iterations" in flags
        )
        expanded = False
        if (self.cfg.multistart_mode == "adaptive" and trigger
                and set(map(float, offsets)) == {0.0}):
            d2 = self._second_station_distance(picks, latitude, longitude)
            scales = [min(self.cfg.maximum_horizontal_offset_km, factor * d2)
                      for factor in self.cfg.horizontal_d2_factors]
            scales = [scale for scale in scales if scale > 0.05]
            if scales:
                expanded_offsets = sorted({0.0, *scales, *(-scale for scale in scales)})
                _, extra = self.locate_multistart(
                    picks, latitude, longitude, depths, expanded_offsets)
                solutions.extend(extra)
                solutions.sort(key=self._solution_key)
                best = dict(solutions[0])
                expanded = True
        best["trial_solution_count"] = len(solutions)
        best["trial_depth_span_km"] = float(np.ptp(
            [value["depth_model_km"] for value in solutions]))
        if best["trial_depth_span_km"] > 3:
            flags = [flag for flag in best["quality_flags"].split(";") if flag != "ok"]
            best["quality_flags"] = ";".join(dict.fromkeys([*flags, "depth_unstable"]))
        best["adaptive_horizontal_triggered"] = expanded
        return best, solutions
