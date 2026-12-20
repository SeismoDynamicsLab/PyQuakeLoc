# pyquakeloc 1-D velocity-model format

The editable source of a velocity model is a YAML manifest with format
`pyquakeloc.velocity_model.1d`, not the generated PyOcto/FMM binary. The binary is a cache and
must be reproducible from the manifest.

Required conventions:

- Depth is in kilometres, positive downward from mean sea level.
- Velocity is in kilometres per second.
- Travel-time tables represent the physical model below mean sea level. Receiver elevations
  are handled by PyOcto's `surface_p_velocity` and `surface_s_velocity` extrapolation.
- P nodes start at 0 km and increase strictly in depth. Interpolation is declared explicitly.
- S is either supplied at the same nodes (`velocity_nodes`) or declared as an affine P-time
  relation (`Ts = scale * Tp + offset_s`). The latter preserves Hypoinverse models such as LAS
  without pretending that the constant time intercept is a physical Vs profile.
- Grid spacing, horizontal range, and maximum depth are recorded. Generated tables have a
  `.metadata.json` sidecar containing hashes of both manifest and artifact.
- Every external source records authority, local path, and SHA-256. Native formats such as
  Hypoinverse CRT are import formats; they are not the internal contract.

Build a table from the included editable template with:

```bash
python 3_associate/velocity_models/build_1d_tt.py \
  3_associate/velocity_models/template_1d.model.yaml \
  --output 3_associate/velocity_models/my_region.pkl
```

For `velocity_nodes`, add `vs_km_s` to every P node and set:

```yaml
s_wave:
  representation: velocity_nodes
```
