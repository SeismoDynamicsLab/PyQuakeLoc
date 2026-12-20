# Velocity models

Define the physical model in `config/velocity_model.yaml`. Open it with **Basic settings → Velocity model → Edit velocity model** in the graphical launcher or the **Velocity model** page in the terminal.

## Shared and stage-specific selections

The same model file holds both definitions:

- **0D** uses `homogeneous.vp_km_s` and `homogeneous.vs_km_s`, with Vp > Vs > 0.
- **1D** uses `p_velocity_nodes` and the S-wave representation in `s_wave`.

Set `model.type` to `1d` or `0d` for the shared default. On the association, absolute-location, and relative-location pages, **Velocity model** selects `shared` to follow that default or `0d` or `1d` to choose a definition explicitly. For example:

```yaml
velocity_model:
  file: velocity_model.yaml
  station_delays_file: null
  station_delay_version: none
  stages:
    associate: 0d
    absolute: 1d
    relocate: 1d
```

Choose a new downstream version after changing that stage's model. Compatible upstream versions can still be selected and reused.

## File format

The following is a structural example. Use physical values appropriate to the study area.

```yaml
format: pyquakeloc.velocity_model
version: 1
model:
  id: regional_model
  type: 1d
coordinates:
  depth_reference: mean_sea_level
  positive_direction: down
  depth_unit: km
  velocity_unit: km/s
homogeneous:
  vp_km_s: 6.0
  vs_km_s: 3.5
p_velocity_nodes:
  - {depth_km: 0.0, vp_km_s: 5.0, vs_km_s: 2.89}
  - {depth_km: 5.0, vp_km_s: 5.8, vs_km_s: 3.35}
  - {depth_km: 20.0, vp_km_s: 6.5, vs_km_s: 3.76}
s_wave:
  representation: velocity_nodes
grid:
  spacing_km: 0.5
  maximum_horizontal_distance_km: 150.0
  maximum_depth_km: 40.0
sources: []
```

The legacy identifier `pyquakeloc.velocity_model.1d` can still be read. A file without `model.type` defaults to 1D. Save valid fixed Vp and Vs before selecting 0D.

## S-wave travel times in 1D

With `velocity_nodes`, set Vs at every node and ensure Vp > Vs > 0. Use at least two nodes. Start at zero depth, then list nodes in strictly increasing order.

If the model provides an affine relationship to P travel time, enter:

```yaml
s_wave:
  representation: affine_p_travel_time
  scale: 1.716
  offset_s: 0.557
```

This computes `T_S = scale * T_P + offset_s`. The scale is dimensionless and the offset is in seconds. The 0D option uses its fixed Vs independently.

| Stage | 0D implementation | 1D implementation |
|---|---|---|
| PyOcto | Native `VelocityModel0D` | Native `VelocityModel1D` with the FMM travel-time table |
| GaMMA | Fixed P and S speeds | Eikonal travel times derived from shared nodes |
| PQL-AbsLoc | Analytical travel times and derivatives with receiver elevation | Selected travel-time table and location algorithm |
| Relative location | Native `NLAY=1`, fixed Vp and Vp/Vs | Layered model derived from the travel-time table |

The 0D sampling file records inputs in the common workflow format. PyOcto, GaMMA, and PQL-AbsLoc use their 0D calculations directly. LSQR and SVD can both use a single-layer model. See the [PyOcto model guide](https://pyocto.readthedocs.io/en/stable/pages/velocity_models.html) and [GaMMA documentation](https://ai4eps.github.io/GaMMA/).

## Depth, coverage, and station corrections

Use mean sea level as the depth datum. Depth is positive downward in km, while velocity is in km/s. The 1D `grid.spacing_km` controls travel-time discretization. PyOcto's search-node sizes and the event search radius are separate parameters. Ensure model and grid coverage include the solution depth range and pertinent event-to-station distances. Grid spacing has no effect on analytical 0D travel times.

Supply optional station travel-time corrections separately in `basic.yaml` through `velocity_model.station_delays_file`. See the [CSV format](user_guide.md#station-correction-file). The optional `sources` entries can save model provenance, source paths relative to the model YAML, and SHA-256 checksums.
