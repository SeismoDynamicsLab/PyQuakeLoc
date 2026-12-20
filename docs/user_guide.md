# User guide

## 1. Prepare an environment

Use Python 3.12 and follow the [installation guide](installation.md) to create or reuse an environment. The online installer prepares the complete workflow and verifies both interfaces. Users managing dependencies themselves can find supported ranges in the requirements files and versions used for previous checks in `requirements-tested.txt`. Use `requirements-seisbench.txt` for the base workflow and SeisBench, and `requirements-gamma.txt` when adding GaMMA to a manually managed environment.

A single verified Python environment can run every stage. To use a separate Conda environment for SeisBench, set `runtime.seisbench_environment` in the advanced configuration or pass `--set runtime.seisbench_environment=seisbench` for an individual run.

## 2. Configure the inputs

Open `config/basic.yaml` and keep the format identifier `pyquakeloc.project.1.2`.

| Setting | How to use it |
|---|---|
| `project.name` | Use letters, digits, dots, underscores, or hyphens for the project identifier. |
| `project.output_dir` | Choose the result root. A Run ID is optional. |
| `inputs.mode` | Use `local` for existing waveforms or `fdsn` to download or reuse data. |
| `inputs.waveform_dir` | Enter the waveform root for local input. FDSN mode can leave it empty and use the managed download directory. |
| `inputs.station_file` | Set `null` for SAC header coordinates or provide a station table. |
| `inputs.response_file` | Provide a matching local StationXML file for magnitude estimation, or leave it empty to download responses automatically. |
| `inputs.picks_dir` | Set `null` to run picking or provide a compatible picks directory to reuse. |
| `inputs.model_cache_dir` | Optionally provide an existing SeisBench weights cache. |

Relative paths are resolved from the YAML containing them. For example, `../data/waveforms` in `config/basic.yaml` points to `data/waveforms` at the package root. Absolute paths, tilde expansion, and environment variables are also supported.

### SAC and pick files

```text
waveforms/
└── 20260624/
    ├── 20260624.NC.STA..HHZ.sac
    ├── 20260624.NC.STA..HHN.sac
    └── 20260624.NC.STA..HHE.sac
```

Use correct UTC start times, sample rates, network and station identifiers, and channel codes. When using SAC coordinates, `STLA` and `STLO` are in degrees and `STEL` is in meters. A `station.dat` row has the format `NET.STA latitude longitude [elevation_m]`. Set `associate.station_bands` to match the waveform channel prefixes, such as HH or EH.

For reusable picks, provide a root containing `YYYYMMDD/picks.csv`. Map other picker outputs to the existing schema, including `station_id`, `begin_time`, `phase_index`, `phase_time`, `phase_score`, and `phase_type`. Association groups candidate picks into events.

### Time and geometry

Use UTC midnight boundaries. Start time is inclusive and end time is exclusive. For one day, use `2026-06-24T00:00:00Z` through `2026-06-25T00:00:00Z`. Enter latitude and longitude in degrees, and distances and depths in kilometers. `search_radius_km` limits events spatially, while `station_radius_km` controls station and waveform acquisition.

### FDSN download

Set `inputs.mode: fdsn`, then specify the provider, networks, and channels:

```yaml
download:
  provider: NCEDC
  networks: [NC, BK]
  channels: ['HH?', 'EH?']
```

Set the UTC range and search region. The interfaces show the waveform folder only for local input. The standard versioned workflow saves FDSN downloads in `results/00_download/<version>/`. In an unversioned configuration, an explicit existing path setting is still honored. If no path is provided, the output root supplies the download directory.

### Instrument responses

Open **Basic settings → Optional inputs → Instrument responses** in the graphical launcher, or **Basic settings → Instrument responses** in the terminal.

- Choose a file in **Local StationXML file** to use it directly. It must cover the recorded network, station, location, channels, and epochs.
- Leave the path empty to download responses during magnitude estimation. **Response service** accepts a service name or FDSN URL. Choose `auto` to inherit the waveform service. If the waveform service is unset, choose a response service here.
- Downloaded responses are saved as `results/04_magnitude/<version>/stations.xml` in versioned runs, or next to the magnitude catalog in unversioned runs. Magnitude must be enabled for responses to be acquired.

The corresponding fields in `basic.yaml` are `inputs.response_file` and `inputs.response_provider`. In the terminal, clear the field or enter `:null` to return to automatic downloads.

## 3. Choose a velocity model

Set the fixed 0D velocities and depth-dependent 1D nodes in `config/velocity_model.yaml`. In each association or location stage, select `shared`, `0d`, or `1d`. The `shared` option follows the model file's default. Use kilometers and kilometers per second, with depths positive downward from mean sea level. See the [velocity model guide](velocity_model.md).

The GaMMA 1.15.0 adapter supports fixed velocities and a shared 1D model. With an affine S-wave relation, it subtracts the S-wave intercept and any station delay from the input arrival used by the associator. Exported observations retain their original arrival times for downstream location. See the [GaMMA guide](gamma_upgrade.md).

### Station correction file

Use a comma-separated CSV with the columns `station`, `phase`, and `delay_s`. The values below illustrate the format.

```csv
station,phase,delay_s
XX.ABC,P,0.12
XX.ABC,S,-0.18
XX.DEF,P,0.04
```

- Use the physical `NET.STA` identifier for `station`, matching the input network and station codes.
- Use uppercase `P` or `S` and supply at most one row per station and phase. A missing combination receives a zero correction.
- Use a finite `delay_s` value in seconds. Absolute location adds this value to the predicted travel time. Positive values make the predicted arrival later. Negative values make it earlier.
- Optional columns `n_events` and `mad_s` record the number of calibration events and the residual median absolute deviation in seconds. When these columns contain values, absolute location can filter them with `absolute.station_delays.minimum_events` and `absolute.station_delays.maximum_mad_s`.

In the graphical launcher, open **Basic settings → Velocity model → Station travel-time corrections**, choose the file, and click **Save settings**. In the terminal, use **Browse** in the same field and press Ctrl+S. You can also set `velocity_model.station_delays_file` directly in `basic.yaml`. Leave it empty to use zero corrections, and use **Correction version** as an optional provenance label.

The shared correction path also feeds association. When PyOcto applies corrections, it needs station metadata from SAC headers, so leave `inputs.station_file` empty. Obtain or calibrate travel-time corrections separately from instrument responses. Before reusing values from another source, check the velocity model, station identities, phase conventions, and signs.

## 4. Select the methods and stages

- `methods.picker` selects PhaseNet, EQTransformer, or OBSTransformer. `pretrained: auto` selects stead for PhaseNet or EQTransformer and obst2024 for OBSTransformer. An explicit name selects another weight for the chosen architecture.
- `methods.association` selects `pyocto` or `gamma`.
- **PQL-AbsLoc** is the absolute-location implementation. Its configuration names are `absolute.engine: hypoinverse_style` and `absolute.hypoinverse`.
- `methods.magnitude` selects `local_magnitude` or `duration_magnitude`.
- `methods.relative_solver` selects LSQR or SVD when native controls are generated automatically. Explicit hypoDD control text takes precedence.
- The `stages` switches control magnitude, location quality, relocation, CC, and bootstrap. Keep CC and bootstrap disabled for a project with relative relocation disabled. Consider cluster size and memory use when selecting SVD.

### OBSTransformer

Select OBSTransformer and leave `pretrained: auto` or enter `obst2024`. The downloaded model uses the official SeisBench implementation and obst2024 v1 weights, designed for ocean-bottom seismometer recordings. If using a custom cache, follow the SeisBench directory structure. A missing weight can be downloaded on first use.

The pretrained model uses three components, a 100 Hz sample rate, 60-second windows, and its own 3–20 Hz bandpass. SeisBench handles supported resampling and windowing. Use correct component information on the traces. `flexible_horizontal_components` allows numeric horizontal component names, and `strict` controls handling of missing components. Use `pick.minimum_p_probability`, `pick.minimum_s_probability`, and optional `detection_threshold` to configure acceptance. Each day produces the same `picks.csv` schema as other pickers. Use a new picking version when comparing models.

See the [SeisBench OBSTransformer API](https://seisbench.readthedocs.io/en/stable/pages/documentation/models/waveform_models.html#obstransformer) and the [model paper](https://doi.org/10.1093/gji/ggae049).

## 5. Check and run

```bash
python -m pyquakeloc validate --check-paths
python -m pyquakeloc check
python -m pyquakeloc run --dry-run
python -m pyquakeloc run
```

`validate` checks configuration and, with `--check-paths`, input paths. `check` also inspects dependencies and interpreters. Preview displays the commands and resolved stages without executing the workflow. A run saves the effective settings and generates the required native files from the selected inputs.

Progress uses actual work units: station-day downloads, station windows for picking, days for association, completed absolute-location tasks, processed magnitude records, CC batches, and attempted bootstrap trials. Tasks with unknown totals show an activity indicator and elapsed time. The final stage completion message confirms output checks. Use `--progress auto`, `--progress always`, or `--progress off` to choose progress display. `PYQUAKELOC_PROGRESS` sets a default and `--verbose` shows additional command details. Full logs remain available.

## 6. Resume and reuse results

```bash
python -m pyquakeloc run --resume
python -m pyquakeloc run --resume --run-id YOUR_RUN_ID
python -m pyquakeloc run --resume --from relocate --to bootstrap
```

Resume checks saved stage parameters, inputs, and output hashes. With stage versions enabled, unchanged stages can be reused with Resume. To run relative location from the differential times onward, select `--from ct --to relocate`. For hypoDD alone, use `--from relocate --to relocate` and select the completed CT and CC versions. A regular run replaces the selected output version, which defaults to `v1`. Choose a different output name to save a separate result in the same project or Run ID. Keep command-line overrides consistent when resuming an interrupted stage. Use the [stage version guide](versions.md) to select outputs from earlier experiments.

## 7. Locate results and reproduce a run

```bash
python -m pyquakeloc report
python -m pyquakeloc report --run-id YOUR_RUN_ID
python -m pyquakeloc explain --parameter absolute.sigma_p_s
```

See [result layout](layout.md) for catalogs and logs. The relative catalog contains events returned by the relocation solver. A merged catalog can retain absolute coordinates for events that were not relocated. Bootstrap outputs the uncertainty catalog separately. Retain a complete relocation version to preserve `dte.ct`, `dte.cc`, event and station files, and the native controls.

Bootstrap starts each trial from the hypocentral coordinates in the selected
relocation version's `hypoDD.reloc`. It resamples differential-time observations
between those events and retains the input origin-time references used to encode
the observations. Events with only absolute locations remain in the output catalog
without bootstrap uncertainties. The bootstrap output contains the trial input
event file and records its name in `bootstrap_summary.json`.

## 8. Tune advanced parameters

Use `config/advanced.yaml` for thresholds, weights, windows, and iteration controls. Set `advanced: null` in `basic.yaml` to use internal defaults. See the [parameter reference](parameters.md) for units, meanings, and the native ph2dt and hypoDD formats. The resolved configuration and parameter provenance are recorded in `resolved_config.yaml` and `parameter_sources.json`.

### Run standalone hypoDD on saved inputs

Use the selected Python and the full path to the bundled entry point:

```bash
/path/to/environment/bin/python /path/to/PyQuakeLoc-v1.0/pyquakeloc/hypodd_runner.py --check
/path/to/environment/bin/python /path/to/PyQuakeLoc-v1.0/pyquakeloc/hypodd_runner.py /path/to/rel02/hypoDD.inp
```

`--check` prints the interpreter and solver location. The second command directly runs the saved input. Relative paths resolve from the input file directory. To preserve existing results, copy the input and give its outputs new filenames before running. Both supported native input layouts pass the selected SVD or LSQR settings and weights to the installed solver. See [hypoDD weighting](hypodd_weighting.md) for disable values and diagnostics.

See [Code sources](code_sources.md) and [NOTICE](../NOTICE.md) for citations, versions, file locations, and local adaptations.
