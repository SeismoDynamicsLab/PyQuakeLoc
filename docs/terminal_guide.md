# Interactive terminal guide

## Open the terminal interface

```bash
cd /path/to/PyQuakeLoc-v1.0
bash start_terminal.sh
```

Use an interactive terminal, including SSH, with UTF-8 enabled. Standard terminals can use the compact navigation at 80 columns by 24 lines. Wider windows show full labels and the Advanced sidebar. After setup, append `--config /path/to/project/basic.yaml` to open a specific project. For an unattended or redirected workflow, use the conventional `python -m pyquakeloc run` command.

### Choose an environment

To open the terminal interface from any working directory, run `bash register_launcher.sh` inside the package first and follow its shell instructions. If you registered an earlier release, run the registration again to add the terminal command. Afterwards use `bash start_terminal.sh`.

Use `bash setup_online.sh --python "/path/to/environment/bin/python"` to reuse an environment or `bash setup_online.sh --env "/path/to/new/environment"` to create one. After initial setup, run `bash start_terminal.sh --setup` to reopen environment selection.

1. Choose an existing Python 3.12 interpreter or choose **Create a complete environment**.
2. For an existing environment, enter its interpreter or environment directory and choose **Check path**. For a new one, type the path or use **Choose folder** and **New subfolder name**.
3. Select the Python and pip sources. The default is official, with Tsinghua and custom options.
4. Start installation or verify the existing environment. After **Environment ready** appears, choose **Open program**.

The manager remembers custom locations and marks **Last used** for this program copy. A discovered environment still needs verification. See [Installation](installation.md) and [Environment management](environment.md).

## Navigation, editing, and help

The top bar shows the project, selected environment, and save status. Use **Project** for the full settings path or to open another project, **Environment** to view or change Python, and **Save settings** to save. The main tabs are **Basic settings**, **Advanced**, **Output location**, **Run and logs**, **Checks**, and **Results**. Narrow terminals use shorter labels or a **Pages** menu. **Advanced** shows the workflow stages in the left navigation. Use the left and right arrow keys to move between tabs when a tab has focus. Font and Exit are in the footer.

To change the PyOcto refinement scale, open **Association**, expand the PyOcto group, and edit **Min location cell (km)**. Click its **?** to review the YAML key, meaning, unit, format, and available source. Use **Reset** on an edited field to restore its loaded value. Save with Ctrl+S and check with F5.

| Value | Example or action |
|---|---|
| Integer | Enter `8`. |
| Decimal | Enter `0.75` using a period. |
| Boolean | Click the box or press Space. |
| Fixed option | Open **▾**, then click an item or use the arrow keys and Enter. Esc dismisses the list. |
| Text or path | Enter the value directly, without shell quotes inside the form. |
| List | Enter an inline list such as `[0.0, 30.0]` or `[HHZ, EHZ]`. |
| Null | Enter `:null` for optional fields. Fields that already allow null also accept `null`. |
| Native controls | Paste full multiline ph2dt or hypoDD controls, preserving the column order. |

Relative paths resolve from the YAML containing the field. Ctrl+Space requests path completion. The terminal checks types when you leave the page, save, or run. If an input is invalid, correct it on the current page before proceeding.

Use the wheel over the parameter panel or scrollbar, or PageUp/PageDown. Click a fold heading or focus it and press Enter. Folding hides fields and preserves their values. F3 toggles the current group, F4 folds every group on the page, and F8 expands them. Search by display name or full YAML key. Search opens the group containing the result.

### Mouse and keyboard editing

Drag to select text or double-click a word. Right-click for **Edit value**, **Select all**, **Clear field**, **Undo**, and **Redo**. Ctrl+A or F2 selects the current field. Use Ctrl+Shift+V or Shift+Insert to paste in many Linux terminals, and Command+V on macOS. The multiline control blocks accept pasted line breaks.

**Browse** opens a file or folder chooser beside path fields. **Up** opens the parent, **Home** opens your home directory, and **Go** opens a manually entered location. **Show hidden folders** exposes dot directories. **Choose** enters the selected path in the form. **Cancel** retains the existing value. For waveforms under `v1/20260624/*.sac`, choose `v1/`. Save after choosing. The chooser also accepts symlinked input folders.

## Prepare the basic settings

1. Select **Local waveforms** to read existing data, or **Download via FDSN** and specify the service, networks, and channels. Pick **Existing picks** to start association from daily `picks.csv` files. A waveform source is still used for stages that need it.
2. Set the waveform root when using local input. For either input mode, set UTC midnight boundaries, the study center, event and station radii, and depth range.
3. Choose the phase picker, weights, association method, and relocation solver. Next to **Pretrained weights**, use **Select ▾** for the weight list and short descriptions. You can also type a weight name. See [installation](installation.md#picker-weights).
4. Use **Output location** to keep the package results folder or choose a different parent folder. The page shows the resulting `results/` directory. Enable the required optional stages in **Basic settings**. Use an existing picks root only when it contains compatible `YYYYMMDD/picks.csv` files.
5. In the **Velocity model** page, set fixed Vp and Vs, the 1D depth nodes and S-wave representation, and travel-time grid coverage. The shared type defaults to `1d` unless changed. Individual association, absolute-location, and relocation pages select `shared`, `0d`, or `1d`.
6. Open **Basic settings → Instrument responses**. Choose a local StationXML file or leave the path blank for automatic downloads during magnitude estimation.
7. In **Basic settings → Methods and velocity model**, use **Station travel-time corrections** if you have a correction CSV. See the [file format](user_guide.md#station-correction-file).

## Version selection and staged execution

Use **Basic settings → Check and continue** to verify input coverage and open **Run and logs**. The page shows a prefilled **From** and **To** range. Set **To** to **Bootstrap** if it should run in the same job.

| Goal | Run task |
|---|---|
| Build a location catalog | Choose stages, then review the prefilled range |
| Test hypoDD with saved CT and CC | Rerun hypoDD only |
| Estimate uncertainty from a saved relative catalog | Run Bootstrap |
| Test one stage or select specific CT/CC steps | Choose stages |

Check **Save results to** before running. Select **New version** for a separate result, or select **Set stage version** to adjust one output. **Use existing → Change** selects saved inputs, including separate CT and CC versions. The interface identifies missing inputs and shows when a regular rerun will replace records. **View paths** expands the relative read and write paths. See [Stage versions](versions.md).

Use **Preview** to check the planned stages and paths. **Check and run** validates the project and presents the run for confirmation. The interface records the current settings in the configuration for the run. **Resume verified outputs** reuses matching, verified results.

The status panel shows current progress and elapsed time. Expand **Stage details** and **Detailed logs** as needed. **Stop** or Ctrl+C stops the workflow and its child processes. Editing is locked during execution. Log and result pages remain accessible. If a run fails, inspect the reported source or input issue before starting again.

## Results and logs

The **Results** page shows completed catalogs and versions. Example files:

```text
results/02_associate/v1/catalog_merged.csv
results/03_absolute/v1/catalog_absolute.csv
results/05_relocate/v1/hypoDD.reloc
```

Individual versions retain `parameters.yaml` and `run.log`. Relative-location versions contain the native parameter files, station and event inputs, and outputs. Interface-initiated runs also retain a configuration snapshot and `launcher.log` under the package's `.sessions/<timestamp>/` directory.

## Keyboard shortcuts and display

| Shortcut | Action |
|---|---|
| Tab / Shift+Tab | Next or previous control |
| Enter / Space | Activate a control or choose an option |
| PageUp / PageDown | Scroll the parameter page |
| F3 / F4 / F8 | Toggle the current group, collapse all, or expand all |
| Ctrl+F / Ctrl+Space | Search or complete a path |
| Ctrl+A or F2 / Ctrl+U | Select the whole field or clear it |
| Ctrl+Z / Ctrl+Y | Undo or redo |
| Ctrl+S / Ctrl+R | Save or confirm discarding unsaved edits and reload |
| Ctrl+L / F9 | Redraw the terminal or open font controls |
| F5 / F6 / F7 | Check, preview, or run |
| Ctrl+C / Ctrl+Q | Stop an active workflow or exit |
| Esc | Close a dialog or return to navigation |

Use **Font** or F9 for supported local GNOME scaling. **Save default** stores the preference and **Open new window** opens the saved project with the chosen scale. Save project edits first. Use `bash start_terminal.sh --large-font` for 200% scaling on supported GNOME sessions, or `bash start_terminal.sh --in-place` to use the current window. SSH and FinalShell users set font size in their local terminal client. Resizing preserves inputs and restores the viewport.

## Troubleshooting

- If `No module named pyquakeloc` appears, confirm the full archive was extracted. The startup scripts, `launcher/`, and `pyquakeloc/` belong in the same package directory. The local source package supplies that module.
- If an old archive had a case-insensitive filename collision, use the current package and its `Start-PyQuakeLoc` entry point. Extract the entire archive into a new directory.
- If the previous environment installation reached verification, reuse its Python and verify it again with the updated package.
- Most normal installations use prebuilt Python dependencies. If pip needs to build a dependency for a particular platform, use that dependency's build instructions. No separate Fortran hypoDD build is required.
- To run hypoDD directly on an existing input, see the [standalone command](user_guide.md#run-standalone-hypodd-on-saved-inputs).
