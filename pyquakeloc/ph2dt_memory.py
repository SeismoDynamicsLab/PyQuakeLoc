"""Bound legacy event-pair workspace without changing engine source files.

PyQuakeLoc runtime integration for Katie Biegel's relocDD-py ph2dt
(commit 323071ac720ee0e5423592ede50be87bb8944db1).
Upstream engine files are not edited; workspace allocations are adapted at runtime.
See docs/code_sources.md.
"""
from __future__ import annotations

import inspect
from pathlib import Path

import numpy as np


def pairing_allocation(counts):
    """Estimate major adapted arrays plus a 512 MiB runtime allowance, not RSS."""
    events = int(counts['events'])
    stations = int(counts.get('stations', 0))
    if events < 0 or stations < 0:
        raise ValueError('Event and station counts must be nonnegative')
    return {
        'event_pair_flags_bytes': events * events,
        'phase_reader_bytes': (events + 1) * 2 * stations * 48,
        'pair_workspace_bytes': 2 * stations * 128,
        'event_metadata_allowance_bytes': (events + 1) * 128,
        'runtime_allowance_bytes': 512 * 1024 ** 2,
    }


def pairing_budget(counts, maximum_gb=8.0):
    requested = sum(pairing_allocation(counts).values())
    if requested > maximum_gb * 1024 ** 3:
        raise ValueError(
            f'Adapted ph2dt allocation budget is about {requested / 1024 ** 3:.2f} GiB '
            '(major arrays plus 0.50 GiB runtime allowance; not measured peak RAM); '
            'split the catalog or raise relocate.maximum_pairing_allocation_gb')
    return requested


class PairArrays:
    """Redirect only the oversized per-pair arrays and the 0/1/9 flag matrix."""

    def __init__(self, base, oversized, capacity, events):
        self.base = base
        self.oversized = oversized
        self.capacity = capacity
        self.events = events

    def __getattr__(self, name):
        return getattr(self.base, name)

    def empty(self, shape, *args, **kwargs):
        dtype = kwargs.get('dtype', args[0] if args else float)
        if np.isscalar(shape) and shape == self.oversized and np.dtype(dtype).kind == 'U':
            shape = self.capacity
        return self.base.empty(shape, *args, **kwargs)

    def zeros(self, shape, *args, **kwargs):
        dtype = kwargs.get('dtype', args[0] if args else float)
        if np.isscalar(shape) and shape == self.oversized and np.dtype(dtype).kind == 'f':
            shape = self.capacity
        return self.base.zeros(shape, *args, **kwargs)

    def ones(self, shape, *args, **kwargs):
        if not np.isscalar(shape) and tuple(shape) == (self.events, self.events):
            if args:
                args = ('uint8', *args[1:])
            else:
                kwargs['dtype'] = 'uint8'
        return self.base.ones(shape, *args, **kwargs)


def install():
    """Install adapters inside the dedicated, single-threaded ph2dt subprocess."""
    from ph2dt import ph2dt_subfunc
    from methodTypes.eventPair import ph2dt_ev

    if getattr(ph2dt_ev.catalog_tofile, '_bounded_workspace', False):
        return
    original_reader = ph2dt_subfunc.readphase
    reader_signature = inspect.signature(original_reader)

    def readphase(*args, **kwargs):
        bound = reader_signature.bind(*args, **kwargs)
        with Path(bound.arguments['phasefile']).open() as stream:
            events = sum(line.lstrip().startswith('#') for line in stream)
        bound.arguments['MAXEV'] = events + 1
        return original_reader(*bound.args, **bound.kwargs)

    original_catalog = ph2dt_ev.catalog_tofile
    catalog_signature = inspect.signature(original_catalog)

    def catalog_tofile(*args, **kwargs):
        values = catalog_signature.bind(*args, **kwargs).arguments
        events = int(values['nev'])
        oversized = 2 * int(values['npha']) * events
        capacity = max(1, int(np.max(values['nobs_ct'], initial=0)))
        values['log'].write(
            f'PyQuakeLoc allocation adapter: pair buffer {oversized} -> {capacity}; '
            'event-pair flags uint8; original engine source unchanged.\n')
        # Each event-i observation yields at most one match, then the inner loop breaks.
        original_np = ph2dt_ev.np
        ph2dt_ev.np = PairArrays(original_np, oversized, capacity, events)
        try:
            return original_catalog(*args, **kwargs)
        finally:
            ph2dt_ev.np = original_np

    catalog_tofile._bounded_workspace = True
    ph2dt_subfunc.readphase = readphase
    ph2dt_ev.catalog_tofile = catalog_tofile
