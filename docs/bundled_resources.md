# Bundled resources

Setup downloads PhaseNet/stead v2 and OBSTransformer/obst2024 v1. See the [model manifest](../data/model_weights/manifest.json) and [installation guide](installation.md).

| File | Purpose |
|---|---|
| `pyquakeloc/resources/models/mendocino_nby.pkl` | Historical NBY travel-time table retained for compatibility |
| `pyquakeloc/resources/models/mendocino_nby.crt` | Matching HYPOINVERSE model |
| `pyquakeloc/resources/models/template_1d.model.yaml` | Example 1D model file |
| `pyquakeloc/resources/models/FORMAT.md` | Model format reference |
| `pyquakeloc/resources/responses/mendocino.xml` | Instrument responses for the Mendocino example |

Travel-time tables are normally generated from the selected velocity model. Use the bundled StationXML only when network, station, location, channel, and epoch match your data. General release settings are a template. The mainshock test package supplies the Mendocino preset. Research waveforms and completed catalogs are acquired or generated separately.
