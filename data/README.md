# Input data and weights

Waveforms go in waveforms/YYYYMMDD/*.sac or an external directory configured in basic.yaml. No waveforms or historical results are included. Provide a matching StationXML file or leave the response path empty for automatic download during magnitude estimation.

After setup, model_weights contains PhaseNet/stead v2 and OBSTransformer/obst2024 v1. The default null model_cache_dir copies these to a writable project cache; an explicitly selected cache should contain the needed model. Internal regional model/response references are not defaults for other regions. This distribution has no complete offline dependency folder; see ../docs/installation.md.
