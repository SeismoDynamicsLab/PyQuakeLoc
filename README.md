# PyQuakeLoc v1.0.0

Earthquake detection and location workflow

PyQuakeLoc builds earthquake catalogs from local or downloaded waveforms.

[Quick start](QUICK_START.txt) · [User guide](docs/user_guide.md) · [Parameters](docs/parameters.md) · [Citation](CITATION.cff) · [Licensing](LICENSE) · [Contact](#contact)

Extract the release ZIP into a writable folder or clone the repository with Git. Open a terminal in the folder containing `start_launcher.sh`. Keep the full directory together, including hidden files.

This release runs on Linux and macOS. The online installer selects Python and dependencies for the current operating system and processor. Each user selects or creates an environment on their own machine.

- Interactive terminal on Linux or macOS: `bash start_terminal.sh`
- Graphical launcher on Linux: `bash start_launcher.sh`
- Graphical launcher on macOS: open `PyQuakeLoc.app`, or run `bash start_launcher.sh` or `bash Start-PyQuakeLoc.command`. See the [macOS guide](README_MACOS_GUI.md).
- Conventional command line: from the package directory in your chosen Python environment, run `python -m pyquakeloc run --config config/basic.yaml`.

The workflow covers waveform acquisition, phase picking, association, absolute location, magnitude estimation, location quality, CT/CC relative relocation, and bootstrap uncertainty. Both the interactive terminal and conventional command line can run the complete workflow. Stage versions let you compare parameter settings and select completed inputs for later stages.

## Installation

First setup needs internet access for Python dependencies, location engines and picker weights. Use the setup script before any command-line processing. [Online components and offline verification](docs/installation.md#online-workflow-components)

Choose one of the following commands. The first downloads missing project resources and checks an existing Python 3.12 environment without changing installed packages. The second creates an environment in a directory you choose:

```bash
bash setup_online.sh --python "/path/to/environment/bin/python" --reuse
bash setup_online.sh --env "/path/to/PyQuakeLoc-env"
```

The default sources are conda-forge and PyPI. Use `--python-channel tuna` for the Tsinghua mirrors or `--pip-index-url` to select another pip index. A complete environment is verified and reused. The installer saves its interpreter after all checks pass. Use `--setup` with a launcher to reopen environment selection. See [Installation and environment selection](docs/installation.md).

## Open the launcher from any working directory

From the extracted package, run `bash register_launcher.sh` once. Follow its terminal instructions if it adds the per-user launcher directory to `PATH`. Afterwards, run `bash start_launcher.sh` for the graphical launcher or `bash start_terminal.sh` for the terminal interface from any working directory. Register again after moving the package. Without registration, run the script from the package directory or provide its full path.

## Configure and run

| File | Contents |
|---|---|
| `config/basic.yaml` | Input and output paths, UTC dates, search region, methods, stage switches, and versions |
| `config/advanced.yaml` | Stage tuning, including native ph2dt and hypoDD controls |
| `config/velocity_model.yaml` | Physical parameters for the shared 0D and 1D models |

The general package starts with the `my_project` template and local waveform mode. Set the study dates, region, paths, and physical velocity model before running.

Provide SAC waveforms in `YYYYMMDD/*.sac` folders or configure an FDSN download. Magnitude estimation uses matching StationXML responses. Enter a local StationXML file in **Instrument responses**, or leave the path empty for automatic acquisition at the magnitude stage.

The default picker uses PhaseNet/stead. Selecting OBSTransformer with `pretrained: auto` selects obst2024. Setup downloads both weight sets and verifies their checksums. Absolute location uses PQL-AbsLoc (`hypoinverse_style`). Relative relocation supports LSQR and SVD with CT and CC observations.

Use **Output location** in either interface to choose the parent folder for results. The package directory is the default parent. PyQuakeLoc adds a `results/` child unless the selected folder is already named `results`. The page displays the final path. **Save settings** remembers the choice for the current project.

In either interface, select **Local waveforms**, **Download via FDSN**, or **Existing picks**. The data panel checks file coverage for the selected UTC dates. Review the study region and velocity model, then select **Check and continue**.

In **Run and logs**, the first and last stages are prefilled from your data source and enabled stages. To include uncertainty analysis, set **Last stage** to **Bootstrap**. Use **Rerun hypoDD only** or **Run Bootstrap** to reuse saved results in a separate run. **Use existing → Change** selects completed inputs, including CT and CC separately. **Save results to** defaults to `v1`. The page shows whether the run will replace results. Use **New version** to keep both results, **Set stage version** to change one stage, or **View paths** to see the relative input and output paths. Use **Preview plan** in the graphical launcher or **Preview** in the terminal to review the planned run, then select **Check and run**. See the [interface guide](docs/interactive.md).

```bash
python -m pyquakeloc validate --config config/basic.yaml
python -m pyquakeloc run --config config/basic.yaml --from pick --to bootstrap
```

## User documentation

- [Quick start](QUICK_START.txt)
- [Full workflow guide](docs/user_guide.md)
- [Graphical and terminal interfaces](docs/interactive.md)
- [Terminal tutorial](docs/terminal_guide.md)
- [Parameter reference](docs/parameters.md)
- [Velocity models](docs/velocity_model.md) and [station correction files](docs/user_guide.md#station-correction-file)
- [Stage versions](docs/versions.md), [result layout](docs/layout.md), and [release verification](docs/release_verification.md)

`config/` contains user settings, `data/` contains input locations and downloaded picker weights, `results/` is the default output root, `launcher/` contains the interfaces, and `pyquakeloc/` contains the implementation. The release contains the program, reference resources, and dependency specifications. Waveforms and historical run outputs are obtained separately. File checksums are recorded in `source_files.sha256.json`. The package release is 1.0.0 and the project configuration format identifier is `pyquakeloc.project.1.2`.

## Absolute-location multiprocessing

Absolute workers use the importable `pyquakeloc.absolute_worker` entry point. Each process loads the engine and selected 0D or 1D travel-time model. The installer runs a spawn-based check and compares its results with serial execution. This addresses the earlier `original_absolute_runner` import failure on spawn-based systems. To resume after such a failure, update the package, select the completed association version, and run absolute location with a new output version.

## Code and model sources

ph2dt and CT generation use Katie Biegel's relocDD-py at commit `323071ac720ee0e5423592ede50be87bb8944db1`. LSQR and SVD use Weiqiang Zhu's `hypodd 0.2.1`. Bootstrap resamples CT/CC observations within event pairs and calls the same solver. PQL-AbsLoc is the package's HYPOINVERSE-style implementation. See [Code sources](docs/code_sources.md), [NOTICE](NOTICE.md), and the [downloaded model manifest](data/model_weights/manifest.json).

## Contact

For questions about PyQuakeLoc, contact either of the following people.

- Linbo Hao ([hao18648374280@gmail.com](mailto:hao18648374280@gmail.com))
- Xinrong Hou ([houxinrongcsu@gmail.com](mailto:houxinrongcsu@gmail.com))
