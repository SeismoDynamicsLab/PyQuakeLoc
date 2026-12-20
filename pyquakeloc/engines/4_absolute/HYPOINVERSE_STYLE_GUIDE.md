# Absolute location: hypoinverse_style

This is the sole absolute-location engine in PyQuakeLoc 1.2 as of 2026-11-10.
The former `current` solver and its dedicated configuration have been removed.
The implementation follows selected HYPOINVERSE 1.40 routines for source
iteration, distance/residual weighting, coordinate geometry and source errors.
It runs in Python and does not require a Fortran executable.

## Run from the package root

```bash
python -m pyquakeloc validate --check-paths
python -m pyquakeloc run --from absolute --to absolute
```

Provide an existing association catalog, phase assignments and daily station
metadata through the normal configuration. The shared velocity model and station
corrections are inherited. The default travel-time backend is the shared FMM table.
Optional homogeneous-layer and gradient CRT backends remain available through
`absolute.hypoinverse.layer_model_file` and `gradient_table_file`; specify at most
one. These are travel-time backends, not alternative location engines.

## Parameters

`absolute.hypoinverse` contains the distance and residual taper controls,
absolute singular-value cutoff, damping, reading error and error coefficient.
`sigma_p_s` and `sigma_s_s` are fixed phase uncertainty scales. Multi-start search,
station corrections, P-only/S-downweighted variants and uncertainty diagnostics
remain available. See `docs/parameters.md` for every public setting.

The independent runner supports `--engine hypoinverse_style` (also the default):

```bash
python pyquakeloc/engines/4_absolute/run_absolute.py --help
```

This is a Python implementation of selected routines, not the complete native
HYPOINVERSE program. Native command files, archive formats and all native features
are not implemented, and bitwise agreement with the full Fortran executable is
not guaranteed. Historical demo catalogs retain their original numerical values.
