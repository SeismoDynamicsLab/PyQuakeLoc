#!/usr/bin/env python3
"""Summarize absolute-location uncertainty without using an external catalog."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


HORIZONTAL_95_FACTOR = 2.44774683068  # sqrt(chi2.ppf(0.95, df=2))
MARGINAL_95_FACTOR = 1.95996398454


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", required=True)
    p.add_argument("--output-catalog", required=True)
    p.add_argument("--summary-json", required=True)
    p.add_argument("--metrics-csv", required=True)
    p.add_argument("--grade-rms-s", default="0.15,0.30,0.50")
    p.add_argument("--grade-horizontal-km", default="1.0,2.5,5.0")
    p.add_argument("--grade-depth-km", default="2.0,5.0,10.0")
    p.add_argument("--grade-gap-deg", default="120,180,270")
    p.add_argument("--grade-minimum-observations", default="12,8,4")
    p.add_argument("--jackknife-sigma-multiplier", type=float,
                   default=MARGINAL_95_FACTOR)
    return p


def triples(value: str, cast=float) -> tuple:
    values = tuple(cast(item.strip()) for item in value.split(",") if item.strip())
    if len(values) != 3:
        raise ValueError("Quality-grade thresholds require exactly three values")
    return values


def numeric(frame: pd.DataFrame, name: str, default=np.nan) -> pd.Series:
    if name not in frame:
        return pd.Series(default, index=frame.index, dtype=float)
    return pd.to_numeric(frame[name], errors="coerce")


def finite_max(*values: pd.Series) -> pd.Series:
    matrix = np.column_stack([value.to_numpy(float) for value in values])
    valid = np.isfinite(matrix)
    result = np.full(len(matrix), np.nan)
    rows = valid.any(axis=1)
    result[rows] = np.max(np.where(valid[rows], matrix[rows], -np.inf), axis=1)
    return pd.Series(result, index=values[0].index)


def add_uncertainty_columns(frame: pd.DataFrame, jackknife_multiplier: float) -> pd.DataFrame:
    result = frame.copy()
    major = numeric(result, "error_major_km")
    depth_sigma = numeric(result, "depth_standard_error_km")
    depth_sigma = depth_sigma.where(depth_sigma.notna(), numeric(result, "erz_km"))
    result["formal_horizontal_95_km"] = numeric(
        result, "error_major_95_km").where(
            numeric(result, "error_major_95_km").notna(),
            HORIZONTAL_95_FACTOR * major)
    result["formal_depth_95_km"] = numeric(result, "depth_error_95_km").where(
        numeric(result, "depth_error_95_km").notna(),
        MARGINAL_95_FACTOR * depth_sigma)
    result["jackknife_horizontal_95_km"] = (
        jackknife_multiplier * numeric(result, "jackknife_sigma_h_km"))
    result["jackknife_depth_95_km"] = (
        jackknife_multiplier * numeric(result, "jackknife_sigma_z_km"))

    # Model perturbations and station deletion are sensitivity tests, not
    # Gaussian confidence intervals.  The envelope deliberately preserves
    # that distinction and takes the largest available displacement instead
    # of adding unlike quantities in quadrature.
    result["uncertainty_envelope_h_km"] = finite_max(
        result["formal_horizontal_95_km"],
        result["jackknife_horizontal_95_km"],
        numeric(result, "velocity_sensitivity_h_km"))
    result["uncertainty_envelope_z_km"] = finite_max(
        result["formal_depth_95_km"],
        result["jackknife_depth_95_km"],
        numeric(result, "velocity_sensitivity_z_km"))
    result["uncertainty_component_count"] = np.column_stack([
        np.isfinite(result["formal_horizontal_95_km"])
        & np.isfinite(result["formal_depth_95_km"]),
        np.isfinite(numeric(result, "velocity_sensitivity_h_km"))
        & np.isfinite(numeric(result, "velocity_sensitivity_z_km")),
        np.isfinite(result["jackknife_horizontal_95_km"])
        & np.isfinite(result["jackknife_depth_95_km"]),
    ]).sum(axis=1)
    result["formal_uncertainty_available"] = (
        np.isfinite(result["formal_horizontal_95_km"])
        & np.isfinite(result["formal_depth_95_km"]))
    result["velocity_sensitivity_available"] = (
        np.isfinite(numeric(result, "velocity_sensitivity_h_km"))
        & np.isfinite(numeric(result, "velocity_sensitivity_z_km")))
    result["jackknife_available"] = (
        np.isfinite(result["jackknife_horizontal_95_km"])
        & np.isfinite(result["jackknife_depth_95_km"]))
    return result


def assign_quality_grades(frame: pd.DataFrame, *, rms, horizontal, depth, gap,
                          minimum_observations) -> pd.DataFrame:
    result = frame.copy()
    rms_value = numeric(result, "rms_s")
    gap_value = numeric(result, "gap_deg", 360.0).fillna(360.0)
    nobs = numeric(result, "nobs", 0).fillna(0)
    converged = (result["converged"].astype(str).str.lower().isin({"true", "1"})
                 if "converged" in result else pd.Series(False, index=result.index))
    h = numeric(result, "uncertainty_envelope_h_km")
    z = numeric(result, "uncertainty_envelope_z_km")
    flags = result.get("quality_flags", pd.Series("", index=result.index)).fillna("").astype(str)
    severe = flags.str.contains(
        r"(?:^|;)(?:rank_deficient|depth_boundary|ill_conditioned|solver_stalled)(?:;|$)",
        regex=True)
    grades = np.full(len(result), "D", dtype=object)
    for label, index in zip(("C", "B", "A"), (2, 1, 0)):
        passed = (
            converged & ~severe
            & (rms_value <= rms[index])
            & (h <= horizontal[index])
            & (z <= depth[index])
            & (gap_value <= gap[index])
            & (nobs >= minimum_observations[index])
        )
        grades[passed] = label
    result["absolute_quality_grade"] = grades

    reasons = []
    for i in result.index:
        failed = []
        if not bool(converged.loc[i]): failed.append("not_converged")
        if bool(severe.loc[i]): failed.append("severe_flag")
        if rms_value.loc[i] > rms[1]: failed.append("high_rms")
        if gap_value.loc[i] > gap[1]: failed.append("large_gap")
        if h.loc[i] > horizontal[1]: failed.append("horizontal_uncertainty")
        if z.loc[i] > depth[1]: failed.append("depth_uncertainty")
        if nobs.loc[i] < minimum_observations[1]: failed.append("few_observations")
        if not np.isfinite(h.loc[i]) or not np.isfinite(z.loc[i]):
            failed.append("missing_uncertainty")
        reasons.append(";".join(failed) if failed else "ok")
    result["absolute_quality_reasons"] = reasons
    result["absolute_location_usable"] = result["absolute_quality_grade"].isin(["A", "B"])
    return result


def metric_rows(frame: pd.DataFrame) -> list[dict]:
    rows = []
    for column in (
        "rms_s", "erh_km", "erz_km", "formal_horizontal_95_km",
        "formal_depth_95_km", "jackknife_horizontal_95_km",
        "jackknife_depth_95_km", "velocity_sensitivity_h_km",
        "velocity_sensitivity_z_km", "uncertainty_envelope_h_km",
        "uncertainty_envelope_z_km", "gap_deg", "condition",
        "max_station_leverage",
    ):
        values = numeric(frame, column).dropna()
        if values.empty:
            continue
        rows.append({
            "metric": column, "count": int(len(values)),
            "median": float(values.median()), "p90": float(values.quantile(0.90)),
            "p95": float(values.quantile(0.95)), "maximum": float(values.max()),
        })
    return rows


def build_summary(frame: pd.DataFrame, thresholds: dict) -> dict:
    flags = (frame.get("quality_flags", pd.Series("", index=frame.index))
             .fillna("").astype(str).str.split(";").explode())
    flags = flags[~flags.isin(["", "ok"])]
    converged = (frame["converged"].astype(str).str.lower().isin({"true", "1"})
                 if "converged" in frame else pd.Series(False, index=frame.index))
    return {
        "event_count": int(len(frame)),
        "unique_event_count": int(frame["idx"].nunique()) if "idx" in frame else None,
        "duplicate_event_ids": int(frame["idx"].duplicated().sum()) if "idx" in frame else None,
        "converged_count": int(converged.sum()),
        "formal_uncertainty_coverage": float(frame["formal_uncertainty_available"].mean()),
        "velocity_sensitivity_coverage": float(frame["velocity_sensitivity_available"].mean()),
        "jackknife_coverage": float(frame["jackknife_available"].mean()),
        "quality_grade_counts": {
            str(k): int(v) for k, v in frame["absolute_quality_grade"].value_counts().items()},
        "usable_count": int(frame["absolute_location_usable"].sum()),
        "quality_flag_counts": {str(k): int(v) for k, v in flags.value_counts().items()},
        "thresholds": thresholds,
        "interpretation": {
            "formal": "linearized statistical uncertainty conditional on picks, weights, and velocity model",
            "jackknife": "sensitivity to deleting one station; not an independent confidence interval",
            "velocity": "maximum displacement under configured velocity-scale perturbations",
            "envelope": "maximum available formal-95%, jackknife-scaled, and velocity-sensitivity component",
        },
    }


def main() -> None:
    args = parser().parse_args()
    frame = pd.read_csv(args.input)
    if frame.empty:
        raise ValueError("Absolute-location catalog is empty")
    rms = triples(args.grade_rms_s)
    horizontal = triples(args.grade_horizontal_km)
    depth = triples(args.grade_depth_km)
    gap = triples(args.grade_gap_deg)
    minimum_observations = triples(args.grade_minimum_observations, int)
    thresholds = {
        "rms_s": rms, "horizontal_km": horizontal, "depth_km": depth,
        "gap_deg": gap, "minimum_observations": minimum_observations,
    }
    result = add_uncertainty_columns(frame, args.jackknife_sigma_multiplier)
    result = assign_quality_grades(
        result, rms=rms, horizontal=horizontal, depth=depth, gap=gap,
        minimum_observations=minimum_observations)
    output = Path(args.output_catalog)
    output.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(output, index=False)
    metrics = pd.DataFrame(metric_rows(result))
    metrics_path = Path(args.metrics_csv)
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics.to_csv(metrics_path, index=False)
    summary = build_summary(result, thresholds)
    summary_path = Path(args.summary_json)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"Analyzed {len(result)} absolute locations: "
        f"usable={summary['usable_count']}, grades={summary['quality_grade_counts']} -> {output}")


if __name__ == "__main__":
    main()
