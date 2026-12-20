# Environment management

Use the online installer to prepare or reuse a native Python 3.12 environment. The [installation guide](installation.md) explains environment paths, download sources, and logs. Reopen environment selection with `--setup`.

## Verification and saved environments

The launcher marks an environment ready after checks of dependencies, stage imports, numerical libraries, downloaded picker inference, and graphical and terminal entry points. The absolute-location check runs actual spawned workers and compares 0D and 1D results with serial execution. An installation or validation failure leaves the previous verified selection available.

Environment discovery records are stored under `$XDG_CONFIG_HOME/pyquakeloc/` or `~/.config/pyquakeloc/`. The `environments.json` discovery history includes manually selected interpreters and newly created environments outside the usual Conda directory. Each package location maintains its own verified interpreter record. Verification reports are stored separately under that configuration directory. The launcher can rediscover a partial installation and indicate missing dependencies.

## Select and install

For a new environment in the terminal manager, choose **Create a complete environment**. Enter a path or use **Choose folder**. **Up**, **Go**, **New subfolder name**, and **Choose** let you build the destination path. The chooser confirms the path before installation creates the directory. Use an empty destination or a compatible existing Python environment.

Review the **Python environment**, **Installation source**, and **Dependency status** sections. Expand **Installation log** to view details. **Stop** or Ctrl+C requests cancellation. A verified environment can be opened without reinstalling packages.

## Progress and interpreter changes

Both workflow interfaces display live elapsed time and progress. Known workflow totals show actual counts. Operations of unknown length display an activity indicator. The installer displays its current step and records detailed logs. See [installation logs](installation.md#progress-and-logs).

The graphical launcher refreshes the verified interpreter while idle. The terminal refreshes after returning from setup and before starting a workflow. An active run keeps the interpreter it started with. You can choose a temporary explicit override via **Environment → Python interpreter** in either interface.

A full dependency import check can take up to 300 seconds. Metadata-only discovery uses a 30-second limit. If inspection times out, the message can identify the last dependency being loaded. A timed-out check must complete successfully before selection.

## Terminal controls

Use F3 to toggle the current parameter group, F4 to fold the page, and F8 to expand it. The selected tab and focused input are highlighted. Folding hides fields without losing edits. For clipboard behavior, shortcuts, and font scaling, see the [terminal guide](terminal_guide.md).
