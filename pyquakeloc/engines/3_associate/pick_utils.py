"""Shared pick-quality helpers for association backends."""

from __future__ import annotations

import pandas as pd


def deduplicate_physical_station_picks(frame: pd.DataFrame, *, station_column: str,
                                       phase_column: str, time_column: str,
                                       score_column: str | None,
                                       tolerance_s: float) -> pd.DataFrame:
    """Keep the highest-score pick in each near-simultaneous station/phase group.

    Channel bands remain distinct in the waveform and picker outputs, but HH/EH
    observations at one physical NET.STA are not counted twice by an associator.
    """
    if frame.empty or tolerance_s <= 0:
        return frame.copy()
    work = frame.copy()
    work["_physical_station"] = work[station_column].astype(str).map(
        lambda value: ".".join(value.split(".")[:2]))
    work["_dedup_time"] = pd.to_datetime(work[time_column], utc=True, errors="coerce")
    if score_column and score_column in work:
        work["_dedup_score"] = pd.to_numeric(work[score_column], errors="coerce").fillna(0.0)
    else:
        work["_dedup_score"] = 0.0
    keep = []
    for _, group in work.groupby(["_physical_station", phase_column], sort=False):
        group = group.sort_values("_dedup_time")
        cluster = []
        previous = None
        for index, timestamp in group["_dedup_time"].items():
            if previous is not None and (timestamp - previous).total_seconds() > tolerance_s:
                keep.append(work.loc[cluster, "_dedup_score"].idxmax())
                cluster = []
            cluster.append(index)
            previous = timestamp
        if cluster:
            keep.append(work.loc[cluster, "_dedup_score"].idxmax())
    return (work.loc[sorted(set(keep))]
            .drop(columns=["_physical_station", "_dedup_time", "_dedup_score"])
            .reset_index(drop=True))
