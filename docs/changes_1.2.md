# Configuration and workflow migration from 1.1

The release version is 1.0.0. The inherited project format identifier is `pyquakeloc.project.1.2`.

## Configuration and outputs

- Grouped user settings into `basic.yaml`, `advanced.yaml`, and a shared velocity model YAML.
- Added explicit settings resolution, validation, parameter provenance, and a `--config` entry point. Kept traditional CLI stage ranges and explicit Run IDs.
- Moved user-visible results into numbered stage folders. Current runs store stage outputs by version and accept `--use` and `--save-version` for staged experiments.
- Added consistent terminal progress, run logs, and reuse of compatible completed outputs. Previous data remain at their original locations and compatible daily picks can be referenced externally.
- Retained native ph2dt and hypoDD controls and CT/CC outputs. CT and CC can also be selected as independent shared inputs.

## Absolute location

On 2026-11-10 the custom absolute-location implementation was consolidated as `hypoinverse_style` (PQL-AbsLoc). The earlier `current` branch and its dedicated weighting settings were removed. Distance and residual weighting, SVD-related parameters, multiple starts, station corrections, and location uncertainty remain available under the retained implementation. Spawn-compatible worker initialization loads the configured travel-time model in each child process.

## Interfaces and installation

- Added a shared graphical and terminal workflow with searchable parameters, contextual help, native control editors, and table-based velocity-model editing.
- Added explicit input/output version selection, a run preview, and independent magnitude response acquisition.
- Improved mouse scrolling, terminal window resizing, and saved font preferences.
- Added verified native Python selection and online setup for Linux and macOS, with configurable download sources.
- The current archive contains the program, dependency specifications, configuration, two picker weights, and regional reference resources. Historical full demonstrations and reference outputs are outside the current release. Use the supplied mainshock preset to reproduce a test with waveform acquisition.
