# Installation and environment selection

PyQuakeLoc uses Python 3.12 on Linux x86_64/aarch64 and macOS Intel/Apple silicon. The installer uses Bash and either curl or wget. The macOS archive bootstrap also uses the system tar. It can download micromamba and create a native environment without an existing Conda installation. PhaseNet/stead v2 and OBSTransformer/obst2024 v1 download during setup.

## Reuse an existing environment

Run from the extracted package directory:

```bash
bash setup_online.sh --python "/path/to/existing/environment/bin/python"
bash start_terminal.sh
```

Activate the environment and run `python -c "import sys; print(sys.executable)"` if you need its interpreter path. Compatible dependencies are retained. Use `--verify-only` with `--python` to check the selected environment without changing its packages.

## Create an environment

```bash
bash setup_online.sh --env "/path/to/new/PyQuakeLoc-env"
bash start_terminal.sh
```

Quote paths with spaces. `--env` specifies a directory and `--python` specifies an interpreter. On the first Linux graphical launch, Zenity offers an environment chooser if installed. From a terminal without Zenity, the Linux launcher offers a text menu. You can validate an existing environment, repair it, or choose the parent folder and name for a new environment.

The default environment directory is `${XDG_DATA_HOME:-$HOME/.local/share}/pyquakeloc/envs/v1.0-<platform>`. The default installer cache is `${XDG_CACHE_HOME:-$HOME/.cache}/pyquakeloc/online-bootstrap/<platform>`. Use `--env` to choose the environment path and set `XDG_CACHE_HOME` before installation to change the cache parent. Create the environment at its intended location.

## Online workflow components

Run setup once in every new writable copy, including when you already have Python.
The Python package index supplies GMMA 1.15.0, PyYAML and other dependencies.
The installer obtains hypodd 0.2.1 as a pinned wheel from that index, fetches
relocDD-py from GitHub at the recorded commit and downloads PhaseNet/stead v2 and
OBSTransformer/obst2024 v1 from SeisBench. The SeisBench mirror is a fallback.
Changing the pip index does not redirect GitHub or SeisBench.

The installer checks the original and prepared Python files against
`launcher/component_lock.json` and the weights against `data/model_weights/manifest.json`.
It prepares the engines under `pyquakeloc/engines/5_relocate/` and the weights
under `data/model_weights/models/`. These folders are managed by setup. Save
custom modifications elsewhere before repair. Repeating setup reuses verified
files. A connection failure stops setup before environment binding. Retry the
same command when connectivity returns.

With a complete existing environment, use `bash setup_online.sh --python /path/to/bin/python --reuse`
to prepare missing resources without changing installed packages. The graphical
existing-environment option follows this behavior. For a strictly offline check
after setup use `bash setup_online.sh --python /path/to/bin/python --verify-only`.
Further model choices and remote waveform or response requests can still require a connection.

## Download sources

The standard sources are official conda-forge and PyPI. The terminal installer offers official, Tsinghua, and custom sources for interactive creation. Scripted invocations accept the same choices as options:

```bash
bash setup_online.sh --env "/path/to/env" --python-channel official
bash setup_online.sh --env "/path/to/env" --python-channel tuna
bash setup_online.sh --env "/path/to/env" --python-channel "https://host/conda-forge" --pip-index-url "https://host/simple"
```

Replace both custom URLs with reachable endpoints. The Python channel must provide conda-forge-compatible packages for your platform. The pip URL must serve a simple package index. These options apply to the current installation. Linux x86_64 CPU PyTorch uses its official wheel index. macOS uses the selected pip index.

In the Linux graphical chooser, **Official first (Tsinghua fallback for Python)** tries Tsinghua if Python preparation with the official channel fails or times out before it writes to the environment. This is equivalent to `--python-channel auto`. The pip index remains independently selected.

## Progress and logs

Installation proceeds through five steps: environment manager, Python, dependencies, verification, and interpreter selection. Existing environments skip the first two steps. The Linux graphical progress bar advances by step. The terminal also displays elapsed and idle time. A lack of new output for 30 seconds prompts a log message.

Python source preparation uses a default 180-second limit before the environment transaction. In the download or extraction phase this limit measures consecutive time without new output. Use `--source-timeout` to adjust it. The default pip connection timeout is 30 seconds with three retries, configurable with `PIP_TIMEOUT` and `PIP_RETRIES`. These limits apply to individual operations.

Logs are written to `test-results/online-install/` by default. Use `--report` to choose another location. For a Python setup failure, read `python-source-*.log`. Stop an active terminal installation with Ctrl+C before retrying. The selected directory and cached downloads are retained. The installer saves the interpreter only after dependency, workflow, numerical, downloaded model, and interface checks pass.

## Open and use the launcher

```bash
bash start_terminal.sh
bash start_launcher.sh
```

Use `bash start_launcher.sh --setup` or `bash start_terminal.sh --setup` to reopen the environment manager. The saved interpreter belongs to the current package location. Select an environment again after moving or copying the package if its previous interpreter cannot be used. Keep `launcher/online_python.txt` local to the installation.

In the graphical launcher, **Project** opens or exports project settings and exposes complete paths. **Environment** shows the current environment and opens interpreter selection. **Save settings** saves the current configuration. **Basic settings** organizes inputs, study geometry, and methods. **Advanced** groups parameters by stage and shows **Reset** on edited fields. **Run and logs** exposes the stage range, versions, elapsed time, and expandable logs.

Native Python dependencies generally install from wheels. Building from source may require tools specified by the dependency. The installed hypoDD workflow runs through Python and requires no separate Fortran build.

## Picker weights

In **Basic settings → Picking and location methods**, select **Phase picker** and **Pretrained weights**. In the terminal, click **Select ▾** beside the weight, then click a name or use the arrow keys and Enter. The graphical launcher displays a short description for the selected weight. **Refresh list** reads the official weight directory and additional descriptions. You can also type a weight name. The configuration keys are `methods.picker` and `methods.pretrained`.

SeisBench downloads any missing weights when picking runs and caches them. A refresh only requests names and metadata. Installed or previously cached weights can run without a fresh model download. See [SeisBench pretrained models](https://seisbench.readthedocs.io/en/stable/pages/models/pretrained_models.html).

## Prepare inputs

Organize SAC files in `YYYYMMDD/` directories. Check start times, sampling rates, station identifiers, coordinates, and component names. Select suitable network and channel patterns, `pick.sac_glob`, and `associate.station_bands` for your instruments. For magnitude estimation, provide valid local StationXML or leave `inputs.response_file` empty for automatic downloads. Set `inputs.response_provider` when the waveform service is unset. See the [workflow guide](user_guide.md) for inputs and the [terminal guide](terminal_guide.md) for interactive controls.
