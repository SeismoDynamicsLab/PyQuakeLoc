# GaMMA 1.15.0 association and duplicate picks

Install the optional GaMMA requirements if using a manually built environment. The standard online setup includes the required dependency set:

```bash
python -m pip install -r requirements-gamma.txt
python -c "from importlib.metadata import version; print(version('GMMA'))"
python -m pyquakeloc run --associate-engine gamma --to absolute
```

Set `methods.association: gamma` or select GaMMA in the interface. Supply waveforms or compatible picks first. Use a separate output version when changing the associator. The pinned GaMMA source is v1.15.0 at commit `34e3f5be0669cfd2f3d62f917bb1bceeea40d17a`. The MIT license and artifact record are under `pyquakeloc/resources/gamma/`. Its package requirements include scikit-learn 1.7.

## Duplicate pick handling

```yaml
associate:
  gamma:
    min_station_support: 0.3
    output_deduplication:
      enabled: true
      tolerance_s: 0.3
      conflict_policy: best_residual
      refit: true
```

1. Retain candidate picks through association to preserve their GaMMA scores.
2. Group associated picks by event, physical `NET.STA`, and P or S. Original location and band identifiers remain available for tracing picks.
3. In a group with an arrival span within the tolerance, retain the largest `gamma_score`. Ties use `phase_score` and then the pick index. The tolerance limits the entire group span.
4. If several candidate groups remain outside the tolerance, `best_residual` chooses the smallest absolute travel-time residual against the original event. `reject_group` drops the conflicting group.
5. With refitting enabled, refit using the retained picks and recompute event quality and phase counts. The default keeps at most one P and one S per event and physical station.

`gamma_score` is a per-pick mixture-model density. The refit passes conventional `phase_score` weights. Disabling output deduplication permits duplicate assignments. Disabling refitting retains the original event coordinates.

## Velocity model and arrival times

The adapter derives the selected 0D or 1D model from the shared file. For affine S travel times, it subtracts the S-wave intercept and subtracts any station delay from the applicable inputs. The MAA example uses an intercept of 0.557 s and a scale of 1.716. Output assignments preserve the original observed arrival times. An unmatched correction receives zero delay.

## Audit files

- `gamma_model_input.csv` records model input arrivals and applied terms.
- `gamma_events_raw.csv` and `gamma_assignments_raw.csv` retain the original GaMMA output.
- `gamma_removed_assignments.csv` records discarded picks and reasons.
- `gamma_quality_summary.json` records the version, input hashes, and counts.
- `catalog_gamma.csv` and `assignments_gamma.csv` hold the final workflow-compatible outputs. Residuals are observed minus predicted arrival times in seconds.

The workflow calls the local adapters in `pyquakeloc/gamma_runner.py` and `pyquakeloc/gamma_quality.py`. Temporary CLI engine overrides still derive the model from the project's shared settings.
