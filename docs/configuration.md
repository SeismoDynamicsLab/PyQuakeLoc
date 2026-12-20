# Basic and advanced configuration

## Public configuration files

- `config/basic.yaml` describes data, study geometry, selected methods, optional stages, and results.
- `config/advanced.yaml` contains optional stage tuning.
- `config/velocity_model.yaml` defines the physical model shared by association and location.

Resolve each relative path from the file that contains it. This also applies to source paths in the velocity model. The resolved configuration records absolute paths used for execution.

Settings are applied in this order: internal defaults, basic settings, advanced tuning, and explicit `--set` overrides. Keep basic settings such as methods, time, bounds, and stage switches in the basic file. Duplicate keys, unknown settings, and inconsistent stage selections are reported during validation. Explicit native hypoDD controls govern the corresponding solver settings.

```bash
python -m pyquakeloc explain --parameter pick.minimum_p_probability
python -m pyquakeloc resolve --output results/effective.yaml
```

`explain` shows an effective value and its source. `resolve` writes a full configuration without running picking or location. Workflow runs save the same information automatically.

## Velocity model

```yaml
format: pyquakeloc.velocity_model.1d
version: 1
model: {id: my_region}
coordinates:
  depth_reference: mean_sea_level
  positive_direction: down
  depth_unit: km
  velocity_unit: km/s
p_velocity_nodes:
  - {depth_km: 0.0, vp_km_s: 5.0, vs_km_s: 2.9}
  - {depth_km: 10.0, vp_km_s: 6.0, vs_km_s: 3.5}
  - {depth_km: 40.0, vp_km_s: 7.0, vs_km_s: 4.0}
s_wave: {representation: velocity_nodes}
grid:
  spacing_km: 0.5
  maximum_horizontal_distance_km: 200.0
  maximum_depth_km: 40.0
sources: []
```

Use a model appropriate to your region. The example shows the schema. The MAA option represents S travel time as `T_S = 1.716 * T_P + 0.557 s`. The 0.557 s value is an intercept in travel time. `velocity_nodes` instead uses explicit Vs for each node. The shared travel-time cache depends on model contents, provenance, and grid settings. See [Velocity models](velocity_model.md) for the stage selections. GaMMA consumes an adjusted input arrival when needed for an affine intercept and exports the original observed arrival for downstream location.

## Native ph2dt and hypoDD controls

Use YAML literal blocks for the seven-column `relocate.hypodd.ph2dt` text and the complete `relocate.hypodd.control` text. See [Native ph2dt and hypoDD parameters](parameters.md#native-ph2dt-and-hypodd-parameters). An explicit `ISOLV` selects 1 for SVD or 2 for LSQR. If there is no explicit control block, the workflow derives it from `methods.relative_solver` and the cross-correlation switch. Paths and velocity layers are supplied automatically.

## Read parameters by stage

The advanced settings organize options by stage and by function, such as observations, search, weights, and execution resources. PyOcto and GaMMA have separate groups. The relative-location interface follows ph2dt (CT), cross-correlation (CC), and hypoDD relocation. PQL-AbsLoc is the display name for `absolute.engine: hypoinverse_style`; its tuning remains under `absolute.hypoinverse`.

Select input and output versions in **Run and logs**. Choose completed inputs, name new outputs, and preview before running. For bootstrap, set `bootstrap.iteration_timeout_s: Inf` for no per-trial time limit, or set a positive integer number of seconds. The default is 600 seconds per trial.
