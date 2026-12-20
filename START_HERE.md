# PyQuakeLoc v1.0

One package for Linux and macOS. Install native dependencies for the current system:

- Reuse an environment: `bash setup_online.sh --python "/path/to/env/bin/python"`
- Create an environment: `bash setup_online.sh --env "/path/to/new/env"`
- Terminal interface on either system: `bash start_terminal.sh`
- Graphical interface: `bash start_launcher.sh`
- On macOS, `PyQuakeLoc.app` is also available as the native graphical entry.
- Conventional command line: `python -m pyquakeloc run --config config/basic.yaml`

In the interface, choose the data source and review the UTC dates, study region and velocity model. Select **Check and continue**, review the first and last stages, then select **Check and run**. See [README](README.md), [installation](docs/installation.md) and [terminal guide](docs/terminal_guide.md).
