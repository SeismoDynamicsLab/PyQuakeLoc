# Sources and local adaptations

The active implementation and integration boundaries are documented in
[Code sources](docs/code_sources.md). Source attribution describes actual
code use; it is separate from a scientific method citation.

- ph2dt and event pairing: Katie Biegel's relocDD-py, commit
  `323071ac720ee0e5423592ede50be87bb8944db1`, with PyQuakeLoc runtime workspace
  adapters. Its historical receipt and retained GPLv3 license are in
  `pyquakeloc/engines/5_relocate/UPSTREAM_RELOCDD.json` and
  `LICENSE.relocDD-py.txt` in the same directory.
- Active LSQR/SVD relative solver: Weiqiang Zhu's PyPI `hypodd` 0.2.1.
  Three files prepared at installation include local changes to metadata alignment, residual export
  and LSQR depth updates. The receipt records upstream and modified hashes in
  `pyquakeloc/engines/5_relocate/UPSTREAM_HYPODD.json`, with original wheel
  metadata alongside it. PyQuakeLoc applies runtime weighting guards in
  `hypodd_compat.py`; this build also includes documented local solver fixes.
- Bootstrap: PyQuakeLoc within-pair CT/CC observation resampling, invoking
  the same Zhu solver. The old relocDD-py solver and bootstrap are not the
  active relative solver/driver.
- GaMMA: official GMMA 1.15.0, commit
  `34e3f5be0669cfd2f3d62f917bb1bceeea40d17a`, MIT license, provenance and license
  in `pyquakeloc/resources/gamma/`.
- PQL-AbsLoc is owner-authored HYPOINVERSE-style code, not the original
  Fortran HYPOINVERSE executable. Its internal selector is `hypoinverse_style`.

SeisBench, PhaseNet, OBSTransformer, PyOcto, Pyrocko, ObsPy and other dependencies
retain their respective authorship, licenses and citation terms. PhaseNet
`stead` v2 and OBSTransformer `obst2024` v1 weights download during setup; their versions
and hashes are in `data/model_weights/manifest.json`. Waveforms and precomputed
catalogs are not bundled. LOC-FLOW and QuakeFlow are workflow references.

Earlier layout/localization audits are recorded in `engine_provenance.json`
and `third_party_checksums.json`. These are historical records, not a claim
that every current solver file came from relocDD-py. The original relocDD-py
receipt is preserved without rewriting its historical hashes or import policy.
The release omits local cache logs and the machine-specific backup path.
Current whole-release file hashes are in `source_files.sha256.json`.

Existing license and copyright notices are retained. The repository [MIT license](LICENSE) applies to original PyQuakeLoc contributions. Third-party software, models and data retain their own terms.
Zhu's wheel METADATA does not specify a license; no license is inferred here.
