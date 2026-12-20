# hypoDD weighting compatibility

PyQuakeLoc uses an integration wrapper around the installed Python hypoDD solver. The same wrapper is used by graphical, terminal and command-line workflows and by bootstrap trials.

## Disabled thresholds

The native-format configuration accepts nonpositive disable values for `WRCC`, `WDCC`, `WRCT` and `WDCT`, including `-9`. Before solving, PyQuakeLoc translates them to the Python implementation's `-999` sentinel. The generated `hypoDD.inp` records these effective values. Optional trailing weighting-row labels accepted by the installed parser are preserved. Phase weights, iteration counts and damping are not translated. Direct invocation through `pyquakeloc/hypodd_runner.py` also applies this translation at the weighting boundary.

## Zero MAD

For a residual threshold of 1 or greater, the solver derives its cutoff from the residual median absolute deviation (MAD). When that deviation is exactly zero, the cutoff cannot define a residual weighting scale. PyQuakeLoc skips residual reweighting for that observation type in that iteration. Prior phase/quality weights and distance weighting remain active. An empty observation type is handled in the same way. CC and CT are evaluated independently; positive absolute cutoffs below 1 and positive MAD cases retain the original weighting calculation.

This fallback avoids division by zero without inventing a residual floor. It does not establish that a small or degenerate cluster has reliable locations. Check station geometry, differential observations, rejected events and bootstrap coverage before interpreting such clusters. Unexpected non-finite input values or resulting weights stop the run with an explicit error rather than enter the matrix solver.

The solver log records the fallback and reports its counts on completion. The wrapper and entry point are included in relocation and bootstrap implementation fingerprints. Existing outputs remain available as history; corrected runs must use a new output version. Existing CT and CC versions can be selected again because their generation is unchanged.

## Relocation stability

The LSQR solver retains damping when the weighted RMS travel-time derivative with respect to depth is below 0.01 s/km. A 5 km limit on a single depth update rescales the complete event step and is logged. These are numerical safeguards and do not assert a physical depth range. SVD uses the corrected metadata and residual export and keeps its numerical solver.
