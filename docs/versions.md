# Stage versions and parameter experiments

A project or Run ID can contain several completed results for each stage. Each version records its inputs, effective settings, and provenance. A downstream stage can select a completed result even if some current settings differ from those used to create it.

## Result folders

```text
results/
  01_pick/
    v1/
    v2/
  02_associate/
    v1/
    v2/
  03_absolute/
    v1/
    v2/
  03_absolute_quality/
    v1/                # optional quality version
  04_magnitude/
    v1/
  05_ct/
    v1/                # ph2dt
  05_cc/
    v1/                # waveform cross-correlation
  05_relocate/
    v1/
    v2/
  06_bootstrap/
    v1/
  manifests/           # version index and historical configuration
```

The result hierarchy is stage/version, with another date directory only for daily files. Version names are scoped to a stage, so the same name can be used for association and absolute location. You can use compact custom names such as `gamma50` or `lsqr_test`. An explicit Run ID adds that directory inside the result root. The actual version settings and log are stored in `parameters.yaml` and `run.log`.

## Selection rules

1. Input and output versions default to `v1` in the interactive interfaces. An input uses the selected completed result or the corresponding output produced in the same interactive run.
2. An explicit input version uses its saved lineage. Current settings for an upstream stage do not replace that lineage.
3. Output defaults to `v1`. A regular run replaces the selected version. Enter `v2` or another name before running if you want to keep the earlier result. If a replacement fails, the previous result and its receipt are restored. If an upstream replacement changes the files used by a saved downstream result, rerun the affected downstream stage.

**Resume verified outputs** or `--resume` attempts to reuse the selected version when its settings and verified files match or continue an incomplete version with the same settings. The workflow checks available input and output records before reusing them. Resuming a downstream stage does not require rerunning the whole workflow when suitable upstream versions already exist.

## Interactive selection

Open **Run and logs → Run task**. The default **Choose stages** range starts from the chosen data source and runs through location. Select **Bootstrap** as the last stage to include uncertainty analysis in that job, or use **Run Bootstrap** later. Choose **Rerun hypoDD only** to reuse earlier results. For custom ranges, select **Choose stages**. Select Relative location as both endpoints to expose the CT, CC and hypoDD substeps. When both ends are set to one substep, only that substep runs. CC is available when enabled for the project.

**Use existing → Change** lists completed input versions outside the current run range. Select each input independently, including CT and CC. Missing input versions are flagged by stage name. A CC version should have been generated from the CT version selected for the same run. Stages inside the range consume results from that run.

**Save results to** sets the selected stage’s output when you run one stage. For a multi-stage run it sets the project default for stages without overrides. **New version** suggests an unused name. Type a different name or select a saved name. An existing selected version is replaced by a regular rerun. Use **Set stage version** for individual outputs, including **CT / CC** for separate differential-time output names. For example, save CT to `v2` and CC to `v3`. To reuse them later, select CT `v2` and CC `v3` under **Use existing → Change**, then choose the output version for hypoDD independently. **View paths** shows exact read and write paths relative to the run folder.

**Save settings** writes the completed input selections to `versions.inputs` and the output choices to `versions.outputs`. The default output and the list of stage overrides are recorded in `versions.launcher`. The command line reads the input and output maps.

## YAML and command-line examples

```yaml
versions:
  enabled: true
  inputs:
    associate: v1
    absolute: v2
    ct: v2
    cc: v3
  outputs:
    absolute: v1
    ct: v2
    cc: v3
    relocate: v2
  notes:
    relocate: LSQR damping test
```

The supplied configuration names CT and CC outputs explicitly. The command line supports one-run overrides:

```bash
python -m pyquakeloc versions --config config/basic.yaml
```

```bash
python -m pyquakeloc run --config config/basic.yaml \
  --from absolute --to absolute \
  --use associate=v1 --save-version absolute=maa_a
```

```bash
python -m pyquakeloc run --config config/basic.yaml \
  --from relocate --to relocate \
  --use absolute=v2 --use ct=v2 --use cc=v3 \
  --save-version relocate=lsqr_test
```

Repeat `--use` or `--save-version` to specify multiple stages. These overrides are scoped to the current command. Use `--dry-run` to inspect the plan and commands.

## Reuse CT and CC

Each relocation version retains native inputs such as `dte.ct`, `dte.cc`, `event.dat`, and `hypoDD.inp`. The CT and CC version folders hold reusable differential data. The solver receives matching copies.

To change only hypoDD damping, weights, or solver, select existing CT and CC versions. To keep a new set of CT and CC results, choose new CT and CC versions and run both steps. To replace just CC under the current version, rerun only CC with the existing CT results. A CC record identifies the CT version used to build the event pairs. The program checks the selected lineage and file hashes before use. Changes to the catalog, stations or waveform inputs can require a new differential version.

Older command-line profiles that omit `versions.outputs.ct` still use the original integrated relocation workflow and its `ct01` and `cc01` caches. The new stage directories use their own verified records.

Relocation has its own catalog. Bootstrap uses the selected relocation version, its differential observations, and solver settings, then writes a separate output. Magnitude inputs maintain their own version history.

## Lineage and earlier results

Location, magnitude, and quality versions may depend on a shared upstream branch. If selected versions have incompatible lineage, choose versions from the same branch or rerun the necessary downstream stage. Validatable legacy results can appear as `base`. Result files with insufficient provenance may require new version records or regenerated differential inputs before reuse.

## Instrument responses for magnitude

Set the response options under `inputs` in `basic.yaml`:

```yaml
inputs:
  response_file: null
  response_provider: auto
```

With a blank response path, magnitude preparation fetches missing channels and epochs and maintains a `stations.xml` in the magnitude version. The default response service inherits `download.provider`. A service name or FDSN URL can be specified explicitly. Enter a local StationXML path to use that file directly.
