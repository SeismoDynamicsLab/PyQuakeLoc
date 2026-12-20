# SeisBench model downloads

- PhaseNet / STEAD v2: default picking workflow, unchanged.
- OBSTransformer / obst2024 v1: optional ocean-bottom seismometer picker.

Setup downloads and verifies the original weights and metadata. Files use SeisBench's native
models/v3 layout and version suffixes. The adapter copies them into a writable
project cache when no explicit cache source is selected. manifest.json records
SHA-256 integrity values; metadata retains the model author information.

OBSTransformer files came from SeisBench's official backup repository:
https://seisbench.gfz.de/mirror/models/v3/obstransformer/
Its metadata specifies the original 3–20 Hz bandpass; PyQuakeLoc does not replace it.

Niksejel, A. and Zhang, M. (2024), OBSTransformer: a deep-learning seismic phase
picker for OBS data using automated labelling and transfer learning,
Geophysical Journal International, https://doi.org/10.1093/gji/ggae049.

The models remain optional alternatives. The new basic.yaml uses pretrained: auto,
which resolves to stead for PhaseNet/EQTransformer and obst2024 for OBSTransformer.
