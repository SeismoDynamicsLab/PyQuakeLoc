# Package and result layout

Current runs use the versioned layout in [Stage versions](versions.md). The following is the base stage layout, shown without version folders. In version mode, insert a folder such as `v1` or `v2` beneath each stage. Absolute quality versions use `03_absolute_quality/<version>`. The CT and CC steps use `05_ct/<version>` and `05_cc/<version>`.

```text
config/
  basic.yaml
  advanced.yaml
  velocity_model.yaml
data/
  waveforms/
    YYYYMMDD/
results/
  01_pick/
    YYYYMMDD/
      picks.csv
  02_associate/
    YYYYMMDD/
    catalog_merged.csv
    assignments_merged.csv
  03_absolute/
    catalog_absolute.csv
    quality/
  04_magnitude/
    phase.dat
    station.dat
    catalog_final.csv
  05_relocate/
    phase.dat
    station.dat
    event.dat
    dte.ct
    dte.cc
    ph2dt.inp
    hypoDD.inp
    hypoDD.reloc
    hypoDD.res
    ...
  06_bootstrap/
    catalog_final_with_err.csv
    event_errors.csv
    trial_0001_<id>/
    ...
  logs/
  association.csv
  absolute.csv
  relative.csv
  catalog.csv
  catalog_with_uncertainty.csv
  summary.txt
  report.json
  resolved_config.yaml
  parameter_sources.json
  run.json
  latest_run.json
pyquakeloc/
docs/
```

The top-level `config/` directory holds the three user configuration files. `launcher/` contains the graphical and terminal interfaces. `pyquakeloc/` contains the workflow and engine sources. Run the startup scripts or use `python -m pyquakeloc` from the package directory.

Workflow prefixes are 01 picking, 02 association, 03 absolute location, 04 magnitude, 05 relative relocation, and 06 bootstrap. Stage 00 is optional waveform acquisition. Location quality is under the absolute-location stage. Date folders preserve daily outputs and allow reuse of picks. Relocation stores the selected differential times and native inputs alongside its results. Bootstrap trials have individual trial directories.

Catalog exports include association and absolute catalogs, a relative catalog of successfully relocated events, a merged catalog retaining unrelocated events where applicable, and a separate bootstrap uncertainty catalog when enabled. Stage logs and `resolved_config.yaml` support reproduction. Some legacy layouts use root-level summary catalogs. In current projects, look in the selected stage version or use the **Results** page.

## Rerun and resume

Use `python -m pyquakeloc run --resume` to reuse checked compatible outputs. Use a new output version for a different stage experiment. To create a separate result root, change `project.output_dir` or use an explicit `--run-id NAME`. Hidden directories hold caches, interface snapshots, and progress records. You can obtain scientific outputs directly from the named stage directories.
