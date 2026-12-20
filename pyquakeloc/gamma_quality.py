"""Auditable station/phase selection after GaMMA, outside upstream source."""
from __future__ import annotations
import numpy as np
import pandas as pd


def select_unique_phases(links, tolerance_s=.3, conflict_policy='best_residual'):
    """Bound every duplicate group by its full time span, then resolve conflicts."""
    if not np.isfinite(tolerance_s) or tolerance_s <= 0:
        raise ValueError('Gamma output deduplication tolerance_s must be positive')
    if conflict_policy not in ('best_residual', 'reject_group'):
        raise ValueError('Gamma conflict_policy must be best_residual or reject_group')
    if links.empty:
        return links.copy(), links.assign(reason=pd.Series(dtype=str))
    work=links.copy()
    work['physical_station']=work.station_id.map(lambda s: '.'.join(str(s).split('.')[:2]))
    keep=[];removed=[]
    for _, group in work.groupby(['event_index','physical_station','phase_type'],sort=False):
        clusters=[];members=[];first=None
        for index,row in group.sort_values(['phase_time','pick_index'],kind='stable').iterrows():
            if first is not None and (row.phase_time-first).total_seconds()>tolerance_s:
                clusters.append(members);members=[];first=None
            if first is None:first=row.phase_time
            members.append(index)
        if members:clusters.append(members)
        winners=[]
        for members in clusters:
            candidate=work.loc[members].sort_values(
                ['gamma_score','phase_score','pick_index'],ascending=[False,False,True],kind='stable')
            winners.append(candidate.index[0])
            removed.extend((i,'near_duplicate_lower_score') for i in candidate.index[1:])
        if len(winners)>1:
            if conflict_policy=='reject_group':
                removed.extend((i,'phase_conflict_rejected') for i in winners)
                continue
            candidate=work.loc[winners].assign(_abs_residual=lambda x:x.residual.abs()).sort_values(
                ['_abs_residual','gamma_score','phase_score','pick_index'],ascending=[True,False,False,True],kind='stable')
            winners=[candidate.index[0]]
            removed.extend((i,'phase_conflict_larger_residual') for i in candidate.index[1:])
        keep.extend(winners)
    selected=work.loc[keep].sort_values(['event_index','pick_index'],kind='stable').copy()
    rejected=work.loc[[i for i,_ in removed]].copy()
    rejected['reason']=[reason for _,reason in removed]
    assert not selected.duplicated(['event_index','physical_station','phase_type']).any()
    return selected,rejected
