"""Weighting compatibility guards; runtime checks for the locally prepared solver.

PyQuakeLoc runtime guards around Weiqiang Zhu's hypodd 0.2.1.
These runtime checks supplement the installation-time numerical fixes.
See docs/hypodd_weighting.md and docs/code_sources.md.
"""
from __future__ import annotations

import functools
import numpy as np


def cutoff(value):
    """Translate native nonpositive disable values to the Python sentinel."""
    value = float(value)
    if not np.isfinite(value):
        raise ValueError('hypoDD weighting cutoffs must be finite')
    return -999 if value <= 0 else value


def normalize_input(lines):
    """Normalize only WRCC/WDCC/WRCT/WDCT in v1/v2 weighting rows."""
    lines = list(lines)
    rows = [i for i, line in enumerate(lines) if not line.strip().startswith('*')]
    if rows and lines[rows[0]].strip().startswith('hypoDD'):
        rows = rows[1:]
    controls = [i for i in rows[9:] if lines[i].strip()]
    if len(controls) < 3:
        raise ValueError('hypoDD input is missing solution controls')
    nset = int(lines[controls[2]].split()[-1])
    if len(controls) < 3 + nset:
        raise ValueError('hypoDD input has fewer weighting rows than NSET')
    for row in controls[3:3 + nset]:
        parts = lines[row].split()
        if len(parts) < 10:
            raise ValueError('hypoDD weighting rows require at least 10 columns')
        changed = False
        for col in (3, 4, 7, 8):
            value = cutoff(parts[col])
            if value == -999 and parts[col] != '-999':
                parts[col] = '-999'
                changed = True
        if changed:
            lines[row] = '  ' + ' '.join(parts)
    return lines


def install(solver):
    """Guard the solver's imported weighting function, for SVD and LSQR."""
    if getattr(solver.weighting, '_pyquakeloc_guard', False):
        return solver.weighting.statistics
    original = solver.weighting
    statistics = {'normalized_cutoffs': 0, 'zero_mad_cc': 0, 'zero_mad_ct': 0,
                  'empty_cc': 0, 'empty_ct': 0}

    @functools.wraps(original)
    def weighting(ndt, mbad_cusps, idata, maxres_cross, maxres_net, maxdcc, maxdct,
                  minwght, wt_ccp, wt_ccs, wt_ctp, wt_cts,
                  dt_c1, dt_c2, dt_idx, dt_qual, dt_res, dt_offs, dt_wt):
        for name, values in [('quality', dt_qual), ('residual', dt_res), ('offset', dt_offs)]:
            if not np.isfinite(values[:ndt]).all():
                raise ValueError(f'hypoDD received non-finite {name} values before weighting')
        raw = (maxres_cross, maxres_net, maxdcc, maxdct)
        controls = list(map(cutoff, raw))
        statistics['normalized_cutoffs'] += sum(a != b for a, b in zip(raw, controls))
        for col, kind, enabled in [(0, 'cc', idata in (1, 3)),
                                   (1, 'ct', idata in (2, 3))]:
            if not enabled or controls[col] < 1:
                continue
            residuals = dt_res[:ndt]
            if idata == 3:
                idx = dt_idx[:ndt]
                residuals = residuals[idx <= 2] if kind == 'cc' else residuals[idx >= 3]
            reason = 'empty' if not len(residuals) else 'zero_mad' if np.median(
                np.abs(residuals - np.median(residuals))) == 0 else None
            if reason:
                controls[col] = -999
                key = reason + '_' + kind
                if statistics[key] == 0:
                    print(f'[hypoDD compatibility] {kind.upper()} {reason}: skipping only '
                          'residual reweighting for this iteration.', flush=True)
                statistics[key] += 1
        result = original(ndt, mbad_cusps, idata, *controls, minwght,
                          wt_ccp, wt_ccs, wt_ctp, wt_cts, dt_c1, dt_c2,
                          dt_idx, dt_qual, dt_res, dt_offs, dt_wt)
        if not np.isfinite(dt_wt[:ndt]).all():
            raise ValueError('hypoDD produced non-finite weights; check weighting cutoffs and input residuals')
        return result

    weighting._pyquakeloc_guard = True
    weighting.statistics = statistics
    solver.weighting = weighting
    return statistics
