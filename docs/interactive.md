# Graphical and terminal interfaces

Both interfaces edit the same configuration files and launch the conventional workflow. Use [Installation](installation.md) to prepare Python and dependencies, then run:

```bash
bash start_terminal.sh
bash start_launcher.sh
```

On macOS you can also open `PyQuakeLoc.app`. Use the [terminal tutorial](terminal_guide.md) for mouse controls, shortcuts, clipboard behavior, font controls, and remote sessions.

Run `bash register_launcher.sh` once inside the extracted package to register both launch commands for your user. After following the printed shell instructions, `bash start_launcher.sh` and `bash start_terminal.sh` work from other working directories. Run the registration again if you move the package. An existing script with the same name in your current directory takes precedence.

## Graphical launcher

- **Project** opens a configuration, exports a project through **Save project**, changes the package directory, or displays the full settings and package paths.
- **Environment** shows the selected environment name. Open **Python interpreter** to view, copy, or change the executable. The environment manager can verify, repair, or create an environment.
- **Basic settings** starts with **Local waveforms**, **Download via FDSN**, or **Existing picks**. For local files, choose the folder above the dated subfolders. The status line reports coverage for the selected UTC dates. Existing picks must follow `YYYYMMDD/picks.csv`. This selection skips phase picking. Keep a valid waveform source for waveform-dependent stages. The **Methods and velocity model** group shows the current picker, weights, association engine, and physical model. Expand it to edit these settings and the event-depth bounds. **Optional inputs → Instrument responses** accepts a local StationXML file. An empty path allows response download during magnitude estimation. **Check and continue** opens the run page when checks pass.
- **Advanced** groups fields by stage. Search by display name or full YAML key. The **?** button shows parameter help, and **Reset** appears on edited fields to restore their loaded value.
- **Output location** sets the parent folder of the workflow results. It displays the final path and offers **Browse** and **Use package default**.
- **Checks** shows configuration issues and unsaved changes. Double-click an issue to locate its field. Use **View full changes** to inspect complete multiline changes.
- **Run and logs** opens with **Choose stages** and a prefilled range based on your data source and enabled stages. To include uncertainty analysis in the same job, enable Bootstrap under **Optional stages** and select it as the last stage. The separate **Run Bootstrap** task uses an existing relative catalog. **Rerun hypoDD only** uses saved inputs and runs just the solver. **Choose stages** opens the detailed range controls. **Use existing** summarizes the input versions. **Save results to** shows the default output version, with per-stage choices under **Set stage version** and full relative paths under **View paths**. **Preview plan** includes a copyable command whose configuration captures the current settings, including unsaved edits. The preview saves a configuration under `.sessions/` without running any processing stage. The run control and progress display remain in view while scrolling. Expand **Stage details** and **Detailed logs** for diagnostics.
- **Results** lists available catalogs and versions. Double-click a row to open the file. Counts distinguish valid magnitudes or relocated records from all rows where applicable.

## Terminal form

Use the top tabs to switch pages. Narrow windows use shorter labels, with a **Pages** menu in very narrow windows. **Sections** opens the advanced stage list when the terminal sidebar is hidden. The left stage navigation appears under **Advanced**. Press Tab to move between controls, or use a mouse in a supporting terminal. Open a field marked **▾**, then click an item or use the arrow keys and Enter. Esc dismisses the list. Ctrl+S saves changes. Ctrl+F searches display names and full YAML keys. F3 toggles the current parameter group. Plain text fields accept direct typing and terminal clipboard input. Enter list values in YAML form, such as `[0.0, 30.0]`. Enter `:null` for an optional null value.

Use **Environment** to select the interpreter. In **Run and logs**, choose a task and check its input and output versions. **Choose stages** opens the range controls. **Check settings**, **Preview**, and **Check and run** are on the run page. Press Ctrl+C or click **Stop** to stop a workflow, including its child processes. To switch projects, use **Project → Open settings**.

## Output location

The default results directory is `<package>/results`, regardless of the directory from which the launcher was started. To change it, open **Output location** and enter a parent folder or select one with **Browse**. Selecting `/data/earthquake_runs` writes to `/data/earthquake_runs/results`. Selecting an existing folder named `results` uses that folder directly. A relative parent path is interpreted from the package directory.

Use **Save settings** to keep the location for this project. **Run and logs** displays the current results path, including any Run ID, and looks there for reusable versions. Existing results stay in their original directories. **Results** shows the catalogs in the selected location.

## Paths, velocity models, and native controls

In the terminal, **Browse** opens a path chooser. In the graphical launcher, use **Choose folder** or **Choose file**. Paths can also be typed manually. Select the waveform root above the `YYYYMMDD/` directories. Saving the settings records the path. You can also configure files outside the program directory.

Open the table editor from **Basic settings → Velocity model → Edit velocity model** or the terminal **Velocity model** page. Define fixed Vp/Vs and 1D nodes in the same file. The association, absolute-location, and relative-location settings choose `shared`, `0d`, or `1d`. Use **Save** in the model editor to write its YAML. A run with pending model edits can snapshot those edits without overwriting the source model. The editor checks for external changes before saving. See [Velocity models](velocity_model.md) and the [station correction file format](user_guide.md#station-correction-file).

The relative-location page presents **ph2dt · CT**, **Cross-correlation · CC**, and **hypoDD · Relocation** in execution order. The terminal has the same controls. Paste native multiline inputs directly. Use the [native parameter format](parameters.md#native-ph2dt-and-hypodd-parameters) to check column order and the interaction between `ISOLV`, `IDAT`, and the basic settings.

## Versions and command-line equivalence

On **Run and logs**, expand **View paths** to see **Read** and **Write**, which show paths relative to the current run's results folder. Stages in the selected range use results from the same run. The relative-location group runs CT (ph2dt), optional CC, then hypoDD. Choose **Relative location** at both ends to see the group options. Select **Rerun hypoDD only** from **Run task** to reuse CT and CC. From **Use existing → Change**, pick compatible completed CT and CC versions independently. See [Stage versions](versions.md).

```bash
python -m pyquakeloc validate --config config/basic.yaml
python -m pyquakeloc run --config config/basic.yaml --dry-run
python -m pyquakeloc run --config config/basic.yaml
python -m pyquakeloc run --config config/basic.yaml --resume --from relocate --to bootstrap
```

Stage results normally use `results/<stage>/<version>/`. Interface-initiated runs also record a configuration snapshot and launcher log under `.sessions/<timestamp>/` inside the selected results folder. See [Result layout](layout.md).
