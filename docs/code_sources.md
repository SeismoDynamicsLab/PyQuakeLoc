# Code sources and integration boundaries

This document describes the active PyQuakeLoc v1.0 call chain. A method citation,
a third-party implementation and a PyQuakeLoc integration adapter are distinct.
Retained historical import receipts do not describe every current file.

## Active relative-location workflow

| Operation | Implementation and exact source | Local integration |
| --- | --- | --- |
| Event pairing and catalog differential times (`dt.ct`) | Katie Biegel's [relocDD-py](https://github.com/katie-biegel/relocDD-py), commit `323071ac720ee0e5423592ede50be87bb8944db1`; `pyquakeloc/engines/5_relocate/ph2dt/`, event-pair routines in `methodTypes/eventPair/`, and supporting utilities | `ph2dt_runner.py` invokes `run.py` with ph2dt enabled and its legacy hypoDD solve disabled. `ph2dt_memory.py` installs bounded workspace adapters at runtime; this is a local adaptation, not pristine upstream execution. |
| Waveform cross-correlation and `dt.cc` | Existing PyQuakeLoc cross-correlation stage under `pyquakeloc/engines/5_relocate/dd/cc.py` | Uses the selected upstream event/pick products and waveform data. It is separate from the Zhu hypoDD solver. |
| Relative location, LSQR and SVD | Weiqiang Zhu's [PyPI `hypodd` 0.2.1](https://pypi.org/project/hypodd/0.2.1/), published by [zhuwq0](https://pypi.org/user/zhuwq0/); installed under `pyquakeloc/engines/5_relocate/hypoDD/` | `hypodd_adapter.py` and `hypodd_runner.py` invoke this installed solver. `hypodd_compat.py` supplies runtime weighting guards; see below. |
| Bootstrap | PyQuakeLoc `bootstrap_adapter.py`, using its existing within-event-pair observation resampling rule | Resamples CT and CC observation rows separately, with replacement within each retained pair, and reruns the same Zhu solver. This is observation resampling, not residual resampling and not the legacy relocDD-py bootstrap entry point. |

The installed solver is based on Zhu's upstream wheel. This revision fixes event metadata alignment and residual export after filtering, and adds a PyQuakeLoc-specific LSQR stability policy for weak depth constraints. `pyquakeloc/engines/5_relocate/UPSTREAM_HYPODD.json` records both upstream hashes and local hashes for changed numerical files.

The upstream solver describes its iteration driver as a reimplementation of
Fortran `hypoDD.f` and its SVD routine as a reimplementation of `lsfit_svd.f`.
The double-difference method reference is Waldhauser and Ellsworth (2000),
[doi:10.1785/0120000006](https://doi.org/10.1785/0120000006).
Available metadata does not establish whether Zhu consulted relocDD-py;
PyQuakeLoc does not claim either a confirmed derivation or complete independence.
The wheel metadata supplies no license field; this receipt does not assign a
license to that solver or transfer relocDD-py's license to it.

### PyQuakeLoc runtime adaptations

- `ph2dt_memory.py`: redirects oversized event-pair work arrays and provides an
  allocation-budget estimate. It does not edit the upstream ph2dt files.
- `hypodd_compat.py`: normalizes nonpositive disabled residual/distance cutoffs
  to `-999`, guards empty observation types and zero-MAD residual reweighting,
  and rejects nonfinite weighting data. These guards affect runtime behavior. Details are in
  [hypoDD weighting compatibility](hypodd_weighting.md).
- `bootstrap_adapter.py`: observation resampling, repeated solver invocation,
  per-trial logs, timeout handling and result aggregation are PyQuakeLoc glue.
- `UPSTREAM_RELOCDD.json` is the historical relocDD-py import receipt. In
  particular, its old `hypoDD/*` hashes do not identify the active Zhu solver.
  Legacy relocDD-py solver/support files may remain in the tree; their presence
  does not mean they are used for the current LSQR/SVD solve.

## Other stages and dependencies

| Stage or component | Source and role |
| --- | --- |
| Waveform download, metadata and signal handling | PyQuakeLoc orchestration uses [ObsPy](https://github.com/obspy/obspy) and configured FDSN services. Downloading data from a service does not make that service the software author. |
| Phase picking | [SeisBench](https://github.com/seisbench/seisbench) supplies model APIs; [PhaseNet](https://github.com/AI4EPS/PhaseNet) is by Zhu and Beroza (2019), [doi:10.1093/gji/ggy423](https://doi.org/10.1093/gji/ggy423); OBSTransformer uses the SeisBench implementation and its [published model reference](https://doi.org/10.1093/gji/ggae049). Setup downloads PhaseNet `stead` version 2 and OBSTransformer `obst2024` version 1. URLs and hashes are recorded in `data/model_weights/manifest.json`. |
| PyOcto association | [PyOcto](https://github.com/yetinam/pyocto), through the installed Python dependency and PyQuakeLoc adapter. |
| GaMMA association | [AI4EPS/GaMMA](https://github.com/AI4EPS/GaMMA), GMMA 1.15.0, commit `34e3f5be0669cfd2f3d62f917bb1bceeea40d17a`; release provenance and MIT license in `pyquakeloc/resources/gamma/`. |
| Absolute location | Owner-authored PQL-AbsLoc, with internal selector `hypoinverse_style`, under `pyquakeloc/engines/4_absolute/`. It follows a HYPOINVERSE-style approach; it is not the original Fortran HYPOINVERSE executable. See [USGS HYPOINVERSE](https://pubs.usgs.gov/of/2002/0171/). |
| Magnitude and quality stages | Existing PyQuakeLoc engine modules and adapters; signal/response operations use their imported numerical and seismological dependencies. These stages are not part of Zhu's hypoDD distribution. |
| Interfaces and workflow management | PyQuakeLoc configuration, stage/version selection, terminal and graphical launcher code. LOC-FLOW and QuakeFlow are workflow references, not authors of all external code. |

Dependency constraints are in `requirements*.txt` and `launcher/requirements.txt`.
Installed dependency versions are environment-specific; they are not all pinned
to one upstream commit. Existing third-party copyright/license notices remain
in place. `source_files.sha256.json` identifies the files in this release.
`engine_provenance.json` and `third_party_checksums.json` describe earlier
packaging audits; consult the active-module receipts above for the current
relative solver, rather than treating historical ledgers as current provenance.

## Downloaded relocation engines

The release contains a file manifest and line edits in `launcher/component_lock.json`.
Setup verifies the original source files, applies these edits locally and checks
the results against the release hashes. Filtering corrections keep event metadata
aligned and export residuals with the retained station indices across clusters.
For LSQR, PyQuakeLoc floors the depth column scale at 0.01 s/km times the
time-column scale and limits each event's depth adjustment to 5 km per iteration
by scaling its four adjustments together. This local numerical policy can change
the solution. It is separate from the output corrections and is not an upstream default.
