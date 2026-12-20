# PyQuakeLoc 1.0 native macOS / online installer test kit

The installer detects native macOS platforms, but native macOS full-workflow validation is still pending.

## Online installation

No offline wheel collection or Linux Python runtime is used. The installer detects the current operating system and process architecture:

| System | Architecture | Native environment platform |
| --- | --- | --- |
| Linux | x86_64 | linux-64 |
| Linux | aarch64 | linux-aarch64 |
| macOS | Intel | osx-64 |
| macOS | Apple silicon | osx-arm64 |

Open a terminal in this folder. To create a complete environment, including Python 3.12:

```bash
bash setup_online.sh --env "$HOME/PyQuakeLoc environment"
```

To use and supplement an existing Python 3.12 environment:

```bash
bash setup_online.sh --python "/path/to/environment/bin/python"
```

The selected environment may need incompatible packages and related dependencies replaced to satisfy the workflow. OS-managed Python is rejected. Creating an independent environment is recommended when the existing environment belongs to another project.

A new environment must use an empty location or a folder previously created by this test installer. System Python is not replaced, and no shell initialization or sudo is required. macOS must use its native Terminal architecture; the current process architecture is printed before downloading. A shell running under Rosetta will select Intel packages.

The download bootstrap needs Bash and curl or wget. It downloads a native micromamba executable and Python from conda-forge, then resolves the complete scientific and UI dependency requirements online. Compatible existing versions are retained by pip. Linux x86_64 installs missing PyTorch from its CPU index; macOS resolves platform wheels from PyPI. The Linux exact-version lock and `+cpu` version pins are not reused on macOS.

After installation the original environment verifier checks dependency consistency, workflow imports, numerical libraries, local PhaseNet and OBSTransformer inference, GUI loading and terminal construction. Only a passed verification binds the selected interpreter. Installation logs, resolved package versions and verification reports are retained. A download failure or missing native dependency is a failure, not a usable completed installation.

## Opening the application with native Python

Run these commands from this program folder after installation:

```bash
"$HOME/PyQuakeLoc environment/bin/python" -E -s -u -m pyquakeloc interactive --config config/basic.yaml
```

For the main graphical interface:

```bash
"$HOME/PyQuakeLoc environment/bin/python" -I launcher/app.py --package "$PWD"
```

In this distribution, `start_terminal.sh` and `start_launcher.sh` use the native interpreter saved after successful online setup. Their first start runs `setup_online.sh` if no interpreter has been selected. The in-app environment manager shares the native online setup backend. GNOME-only per-window font scaling is not provided by the native wrapper; adjust font size in your terminal client.

## Running on real Mac runners without owning a Mac

1. Use a GitHub repository that the account/connection can access. Upload the contents of this folder to the repository root, including `.github`, `ci`, `pyquakeloc`, `launcher`, `config`, requirements and supplied model assets. Review the source before uploading; this kit is not automatically published.
2. In GitHub Actions, select **Native macOS compatibility → Run workflow**.
3. Two separate native runners execute: `macos-15` (arm64) and `macos-15-intel` (x86_64). Both create a fresh environment online, including Python.
4. Download the `macOS-arm64-report` and `macOS-x86_64-report` artifacts. Installation failures remain visible. Reports include OS/CPU, actual Python/dependencies, inference results, GUI screenshots where generated and terminal output.

The workflow is manual-only and has read-only repository permissions. It does not push changes or publish the program. Runner usage follows the repository's GitHub Actions quota/billing policy.

Runner documentation: https://docs.github.com/en/actions/how-tos/write-workflows/choose-where-workflows-run/choose-the-runner-for-a-job
Micromamba platform installation: https://mamba.readthedocs.io/en/stable/installation/micromamba-installation.html
PyTorch platform installation: https://pytorch.org/get-started/locally/

## Scope and current status

Original computational settings are retained. The suite checks imports and small numerical operations, downloaded model inference, actual terminal opening/exiting in a PTY and offscreen GUI construction. These are compatibility smoke tests, not a complete real-waveform picking/association/location/CC/CT/relocation accuracy comparison or a human review of native desktop interaction.

At preparation time, only Linux control execution and simulated platform-selection tests have passed. Native macOS full-workflow verification is not yet recorded for this distribution. A Linux control or a mocked `Darwin` platform never counts as a real Mac test. Native macOS support can only be claimed after actual runner results and subsequent workflow tests pass.

A native graphical launcher and first-start chooser are now included; see README_MACOS_GUI.md. Native macOS validation and a fully verified macOS offline collection remain pending.

Environment interface update: opening the manager does not install packages. Complete existing environments use Verify / use environment; the native online backend is invoked only for an explicit installation action.
