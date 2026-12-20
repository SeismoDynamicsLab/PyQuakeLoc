# Parameter help reference

The question-mark buttons use the same meanings, formats and examples.

## project.name

Project label used in output metadata; use letters, digits, dots, underscores and hyphens.

Format: Text string.

Example:

```yaml
"my_project"
```

## project.run_id

Optional run subfolder under the output root; null uses the configured output root directly.

Format: Text label using letters, digits, dots, underscores and hyphens (up to 96 characters), or null. null is entered as :null in a plain terminal input, or as null in the graphical field (an empty browsable path also clears that optional path).

Example:

```yaml
"test_run_01"
```

## project.output_dir

Root folder for stage results and their versions. Relative paths are based on basic.yaml.

Format: Text string. Enter an absolute path or a path relative to the YAML containing this setting; do not add shell quotes in path widgets.

Example:

```yaml
"../results"
```

## inputs.mode

local reads existing waveforms; fdsn enables downloading before later stages.

Format: Text choice: local, fdsn.

Example:

```yaml
"local"
```

## inputs.waveform_dir

Waveform root containing daily YYYYMMDD folders. Relative paths are based on basic.yaml.

Format: Text string. Enter an absolute path or a path relative to the YAML containing this setting; do not add shell quotes in path widgets.

Example:

```yaml
"../data/waveforms"
```

## inputs.station_file

Optional station.dat metadata file. null derives station coordinates from SAC headers.

Format: Optional value: use null for the documented default/inheritance behavior. Enter an absolute path or a path relative to the YAML containing this setting; do not add shell quotes in path widgets. null is entered as :null in a plain terminal input, or as null in the graphical field (an empty browsable path also clears that optional path).

Example:

```yaml
"../data/station.dat"
```

## inputs.response_file

Use a local StationXML file that covers the waveform channels and recording times. Leave the path empty for automatic downloads during magnitude estimation.

Format: Path to an existing StationXML file, or null. Enter an absolute or YAML-relative path. In the terminal, enter :null to clear a value.

Example:

```yaml
"../data/stations.xml"
```

## inputs.response_provider

FDSN service name or base URL for automatic response downloads. auto inherits the waveform FDSN service.

Format: FDSN service name, base URL, or auto.

Example:

```yaml
"auto"
```

## inputs.picks_dir

Reuse daily YYYYMMDD/picks.csv files from this folder; null runs picking instead.

Format: Optional value: use null for the documented default/inheritance behavior. Enter an absolute path or a path relative to the YAML containing this setting; do not add shell quotes in path widgets. null is entered as :null in a plain terminal input, or as null in the graphical field (an empty browsable path also clears that optional path).

Example:

```yaml
"../results/01_pick/v01"
```

## inputs.model_cache_dir

Optional local SeisBench model-weight cache; null uses the normal cache and downloaded default weights.

Format: Optional value: use null for the documented default/inheritance behavior. Enter an absolute path or a path relative to the YAML containing this setting; do not add shell quotes in path widgets. null is entered as :null in a plain terminal input, or as null in the graphical field (an empty browsable path also clears that optional path).

Example:

```yaml
"../data/model_weights"
```

## region.start_time

Inclusive start of the requested daily processing interval, in UTC.

Format: UTC ISO 8601 text, e.g. 2026-01-01T00:00:00Z. The daily workflow requires midnight boundaries.

Example:

```yaml
"2026-01-01T00:00:00Z"
```

## region.end_time

Exclusive end of the requested daily processing interval, in UTC.

Format: UTC ISO 8601 text, e.g. 2026-01-01T00:00:00Z. The daily workflow requires midnight boundaries.

Example:

```yaml
"2026-01-02T00:00:00Z"
```

## region.center.latitude

Latitude of the search-area center in decimal degrees, from -90 to 90.

Format: Number (integer or decimal).

Limits: minimum: -90; maximum: 90.

Example:

```yaml
0.0
```

## region.center.longitude

Longitude of the search-area center in decimal degrees, from -180 to 180.

Format: Number (integer or decimal).

Limits: minimum: -180; maximum: 180.

Example:

```yaml
0.0
```

## region.search_radius_km

Horizontal event search radius around the region center; not the station-selection radius.

Format: Number (integer or decimal).

Unit: km

Limits: greater than: 0.

Example:

```yaml
50.0
```

## region.station_radius_km

Radius used to select/download stations around the region center.

Format: Number (integer or decimal).

Unit: km

Example:

```yaml
150.0
```

## region.depth_range_km

Allowed event depths [minimum, maximum] in km below mean sea level, positive downward. Must fit within the travel-time table.

Format: YAML list in square brackets; preserve the item order and element types.

Unit: km

Limits: minimum list length: 2; maximum list length: 2.

Example:

```yaml
[0.0, 30.0]
```

## velocity_model.file

Shared physical-model YAML file; relative to basic.yaml. Edit physical velocities in this file.

Format: Text string. Enter an absolute path or a path relative to the YAML containing this setting; do not add shell quotes in path widgets.

Example:

```yaml
"velocity_model.yaml"
```

## velocity_model.station_delays_file

Optional station travel-time correction CSV; null applies no external station corrections. This is separate from velocity nodes. CSV columns: station,phase,delay_s with optional n_events,mad_s; phase is P or S, and station identifies the physical network.station.

Format: Optional value: use null for the documented default/inheritance behavior. Enter an absolute path or a path relative to the YAML containing this setting; do not add shell quotes in path widgets. null is entered as :null in a plain terminal input, or as null in the graphical field (an empty browsable path also clears that optional path).

Example:

```yaml
"../data/station_delays.csv"
```

## velocity_model.station_delay_version

Provenance label for the station corrections; does not download or select a built-in correction set.

Format: Text string.

Example:

```yaml
"none"
```

## methods.picker

SeisBench picking architecture. OBSTransformer is an EQTransformer-based picker trained for ocean-bottom seismometer (OBS) data. Use methods.pretrained=auto to choose the matching default weights.

Format: Text choice: PhaseNet, EQTransformer, OBSTransformer.

Source: https://seisbench.readthedocs.io/en/stable/pages/documentation/models/waveform_models.html#obstransformer

## methods.pretrained

Pretrained weight name, or auto to choose by model: PhaseNet/EQTransformer use stead; OBSTransformer uses obst2024. Custom weight names are passed to SeisBench. A missing local weight is downloaded by SeisBench on first use.

Format: Text string: auto or a SeisBench weight name supported by the selected architecture.

Source: https://seisbench.readthedocs.io/en/stable/pages/documentation/models/waveform_models.html#obstransformer

## methods.association

Choose the association engine. Only its corresponding advanced parameter group is used.

Format: Text choice: pyocto, gamma.

Example:

```yaml
"pyocto"
```

## methods.relative_solver

Relative solver: lsqr maps to hypoDD ISOLV=2; svd maps to ISOLV=1.

Format: Text choice: lsqr, svd.

Example:

```yaml
"lsqr"
```

## methods.magnitude

Choose Wood-Anderson amplitude-based local magnitude or calibrated coda-duration magnitude.

Format: Text choice: local_magnitude, duration_magnitude.

Example:

```yaml
"local_magnitude"
```

## stages.magnitude

Enable magnitude estimation in the workflow.

Format: Boolean: true or false.

Example:

```yaml
true
```

## stages.quality

Enable absolute-location uncertainty and quality reporting.

Format: Boolean: true or false.

Example:

```yaml
true
```

## stages.relative

Enable differential-time preparation and relative relocation.

Format: Boolean: true or false.

Example:

```yaml
true
```

## stages.cross_correlation

Generate/use waveform cross-correlation differential times. Relative relocation must also be enabled; CT is prepared separately.

Format: Boolean: true or false.

Example:

```yaml
true
```

## stages.bootstrap

Enable observation-resampling uncertainty analysis after relative relocation.

Format: Boolean: true or false.

Example:

```yaml
true
```

## advanced

Advanced-stage YAML path relative to basic.yaml; null uses internal defaults.

Format: Text string. Enter an absolute path or a path relative to the YAML containing this setting; do not add shell quotes in path widgets. null is entered as :null in a plain terminal input, or as null in the graphical field (an empty browsable path also clears that optional path).

Example:

```yaml
"advanced.yaml"
```

## versions.enabled

Keep separate parameter-test versions for individual stages and select upstream versions independently.

Format: Boolean: true or false.

Example:

```yaml
true
```

## download.provider

FDSN service name or base URL used for waveform and station requests.

Format: Text string.

Example:

```yaml
"NCEDC"
```

## download.networks

Network codes to request; use a list of SEED network patterns.

Format: YAML list in square brackets; preserve the item order and element types.

Example:

```yaml
["NC"]
```

## download.channels

Channel patterns to request; use a list such as [HH?, EH?].

Format: YAML list in square brackets; preserve the item order and element types.

Example:

```yaml
["HH?", "EH?"]
```

## download.waveform_format

Waveform output format; this workflow currently writes SAC.

Format: Text string.

Example:

```yaml
"SAC"
```

## download.location_codes

SEED location-code patterns; '*' includes all codes and '' matches an empty code.

Format: YAML list in square brackets; preserve the item order and element types.

Example:

```yaml
["*", ""]
```

## download.chunk_days

Length of a daily download chunk. The current daily workflow requires 1.

Format: Integer (no decimal point).

Example:

```yaml
1
```

## download.restrictions.minimum_length

Minimum usable duration divided by the requested duration for a downloaded channel, between 0 and 1.

Format: Number (integer or decimal).

Example:

```yaml
0.9
```

Source: [documentation](https://docs.obspy.org/packages/autogen/obspy.clients.fdsn.mass_downloader.restrictions.Restrictions.html)

## download.restrictions.reject_channels_with_gaps

Reject channels containing data gaps when true; false allows gaps to be recorded and handled later.

Format: Boolean: true or false.

Example:

```yaml
false
```

Source: [documentation](https://docs.obspy.org/packages/autogen/obspy.clients.fdsn.mass_downloader.restrictions.Restrictions.html)

## download.reuse_existing

Reuse daily files only after checking the download manifest instead of downloading them again.

Format: Boolean: true or false.

Example:

```yaml
true
```

## download.workers

Number of concurrent station-download workers; more workers increase network and server load.

Format: Integer (no decimal point).

Example:

```yaml
8
```

## download.retries

Number of retries for a failed station download, excluding the initial attempt.

Format: Integer (no decimal point).

Example:

```yaml
2
```

## download.minimum_station_success_fraction

Minimum fraction of requested stations that must download successfully for the stage to pass.

Format: Number (integer or decimal).

Example:

```yaml
0.8
```

## pick.format

Waveform input format for the daily picking adapter; currently sac.

Format: Text string.

Example:

```yaml
"sac"
```

## pick.sac_glob

Filename wildcard selecting SAC traces inside each day folder; not a regular expression.

Format: Text string.

Example:

```yaml
"*.[HE]H?.sac"
```

## pick.highpass_filter_hz

High-pass corner frequency. SeisBench applies this extra filter only when apply_highpass_filter is enabled.

Format: Number (integer or decimal).

Unit: Hz

Example:

```yaml
1.0
```

## pick.minimum_p_probability

Minimum model P-phase probability used to accept a P pick, from 0 to 1.

Format: Number (integer or decimal).

Example:

```yaml
0.5
```

Source: [documentation](https://seisbench.readthedocs.io/en/stable/pages/documentation/models/waveform_models.html)

## pick.minimum_s_probability

Minimum model S-phase probability used to accept an S pick, from 0 to 1.

Format: Number (integer or decimal).

Example:

```yaml
0.5
```

Source: [documentation](https://seisbench.readthedocs.io/en/stable/pages/documentation/models/waveform_models.html)

## pick.save_amplitude

Attach sampled waveform amplitude information to pick output when enabled.

Format: Boolean: true or false.

Example:

```yaml
true
```

## pick.batch_size

Batch size for the original PhaseNet adapter; SeisBench inference uses its own batch_size setting.

Format: Integer (no decimal point).

Example:

```yaml
20
```

## pick.seisbench.chunk_hours

Waveform duration read for each processing chunk, in hours; at most 24 for the daily workflow.

Format: Number (integer or decimal).

Unit: hours

Limits: greater than: 0; maximum: 24.

Example:

```yaml
6.0
```

## pick.seisbench.overlap_seconds

Overlap between adjacent application waveform chunks, in seconds; distinct from model-window overlap measured in samples.

Format: Number (integer or decimal).

Limits: minimum: 0.

Example:

```yaml
60.0
```

## pick.seisbench.output_sampling_rate_hz

Target waveform sample rate entering the picking adapter, in samples per second.

Format: Number (integer or decimal).

Unit: Hz

Limits: greater than: 0.

Example:

```yaml
100.0
```

## pick.seisbench.strict

Require all expected components when true; otherwise SeisBench may fill missing components with zeros.

Format: Boolean: true or false.

Example:

```yaml
false
```

Source: [documentation](https://seisbench.readthedocs.io/en/stable/pages/documentation/models/waveform_models.html)

## pick.seisbench.flexible_horizontal_components

Allow compatible ZNE and Z12 horizontal-component naming when supported by the model.

Format: Boolean: true or false.

Example:

```yaml
true
```

Source: [documentation](https://seisbench.readthedocs.io/en/stable/pages/documentation/models/waveform_models.html)

## pick.seisbench.apply_highpass_filter

Apply an extra high-pass filter before SeisBench inference, in addition to model preprocessing.

Format: Boolean: true or false.

Example:

```yaml
false
```

## pick.seisbench.detection_threshold

Optional detection-probability threshold for models with a detection output; null leaves the model default. Does not replace P/S thresholds.

Format: Number between 0 and 1, or null for the documented inherited/model threshold.

Limits: minimum: 0; maximum: 1.

Example:

```yaml
0.5
```

Source: [documentation](https://seisbench.readthedocs.io/en/stable/pages/documentation/models/waveform_models.html)

## pick.seisbench.device

Inference device: auto selects an available supported device; cpu forces CPU; a device such as cuda:0 requires suitable hardware and PyTorch.

Format: Text string.

Example:

```yaml
"auto"
```

## pick.seisbench.batch_size

Number of waveform windows per SeisBench inference batch; reduce if memory is insufficient.

Format: Integer (no decimal point).

Limits: minimum: 1.

Example:

```yaml
64
```

Source: [documentation](https://seisbench.readthedocs.io/en/stable/pages/documentation/models/waveform_models.html)

## pick.seisbench.event_loop_heartbeat_s

Wake-up interval for the asynchronous inference event loop; affects responsiveness, not pick acceptance.

Format: Number (integer or decimal).

Unit: s

Example:

```yaml
0.05
```

## associate.station_bands

Two-character channel bands used to expand station metadata; match the station identifiers in picks.

Format: YAML list in square brackets; preserve the item order and element types.

Example:

```yaml
["HH", "EH"]
```

## associate.deduplicate_physical_station_picks

Remove repeated same-phase picks recorded under different bands of the same physical station before association.

Format: Boolean: true or false.

Example:

```yaml
true
```

## associate.duplicate_pick_tolerance_s

Time tolerance for considering same-station, same-phase arrivals duplicates before association.

Format: Number (integer or decimal).

Unit: s

Example:

```yaml
0.3
```

## associate.pyocto.model_type

Effective PyOcto backend derived from velocity_model.stages.associate. 0d calls native VelocityModel0D; 1d_fmm calls VelocityModel1D. Select the model on the association page, and edit physical values only in the model editor.

Format: Generated value: 0d or 1d_fmm.

Applies when: Used when methods.association is pyocto.

Example:

```yaml
"1d_fmm"
```

## associate.pyocto.receiver_elevation.surface_vp_km_s

P velocity used for receiver-elevation correction; null inherits the surface P velocity of the shared model.

Format: Positive number in km/s, or null to inherit the shared model.

Unit: km/s

Applies when: Used when methods.association is pyocto.

Example:

```yaml
5.0
```

## associate.pyocto.receiver_elevation.surface_vs_km_s

S velocity used for receiver-elevation correction; null inherits the shared model.

Format: Positive number in km/s, or null to inherit the shared model.

Unit: km/s

Applies when: Used when methods.association is pyocto.

Example:

```yaml
2.89
```

## associate.pyocto.minimum_pick_score

Minimum probability of an input pick retained before PyOcto association.

Format: Number (integer or decimal).

Applies when: Used when methods.association is pyocto.

Example:

```yaml
0.5
```

## associate.pyocto.minimum_picks

Required total P and S picks per associated event.

Format: Integer (no decimal point).

Applies when: Used when methods.association is pyocto.

Example:

```yaml
8
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.pyocto.minimum_p_picks

Required P picks per associated event.

Format: Integer (no decimal point).

Applies when: Used when methods.association is pyocto.

Example:

```yaml
3
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.pyocto.minimum_s_picks

Required S picks per associated event.

Format: Integer (no decimal point).

Applies when: Used when methods.association is pyocto.

Example:

```yaml
2
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.pyocto.minimum_stations

Required distinct physical stations after association; multiple bands at one station count once.

Format: Integer (no decimal point).

Applies when: Used when methods.association is pyocto.

Example:

```yaml
3
```

## associate.pyocto.minimum_p_and_s_stations

Required stations contributing both P and S picks.

Format: Integer (no decimal point).

Applies when: Used when methods.association is pyocto.

Example:

```yaml
0
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.pyocto.minimum_pick_fraction

Distance-based station-support fraction: discard picks with too little support from stations closer to the candidate event.

Format: Number (integer or decimal).

Applies when: Used when methods.association is pyocto.

Example:

```yaml
0.15
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.pyocto.association_cutoff_distance_km

Maximum event-station distance considered by the association travel-time model; keep within table coverage.

Format: Number (integer or decimal).

Unit: km

Applies when: Used when methods.association is pyocto.

Example:

```yaml
100.0
```

## associate.pyocto.location_cutoff_distance_km

Maximum event-station distance used by the location travel-time model; keep within table coverage.

Format: Number (integer or decimal).

Unit: km

Applies when: Used when methods.association is pyocto.

Example:

```yaml
100.0
```

## associate.pyocto.time_before_s

Overlap of adjacent time slices; cover sufficiently long source-to-station S travel times.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.association is pyocto.

Example:

```yaml
60.0
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.pyocto.time_slicing_s

Duration of each association time slice; overlaps are controlled separately by time_before_s.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.association is pyocto.

Example:

```yaml
300.0
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.pyocto.travel_time_tolerance_s

Time uncertainty allowed by the travel-time model while testing association nodes.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.association is pyocto.

Example:

```yaml
1.0
```

## associate.pyocto.pick_match_tolerance_s

Allowed observed-minus-predicted arrival-time difference during pick refinement.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.association is pyocto.

Example:

```yaml
1.0
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.pyocto.minimum_interevent_time_s

Minimum time spacing used when separating event candidates.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.association is pyocto.

Example:

```yaml
3.0
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.pyocto.maximum_pick_overlap

Maximum shared picks between two event solutions from overlapping time blocks.

Format: Integer (no decimal point).

Applies when: Used when methods.association is pyocto.

Example:

```yaml
4
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.pyocto.edt_pick_std_s

Timing uncertainty scale in seconds for the exponential EDT loss enabled by this PyOcto adapter.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.association is pyocto.

Example:

```yaml
0.8
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.pyocto.minimum_node_size_km

Association subdivision threshold that triggers candidate location. This is not the physical velocity-table spacing.

Format: Number (integer or decimal).

Unit: km

Applies when: Used when methods.association is pyocto.

Example:

```yaml
5.0
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.pyocto.minimum_location_node_size_km

Location discretization size. Smaller cells cost more computation and reduce discretization, but do not guarantee accuracy.

Format: Number (integer or decimal).

Unit: km

Applies when: Used when methods.association is pyocto.

Example:

```yaml
0.8
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.pyocto.location_split_depth

Subdivision depth used in the location search, not earthquake depth.

Format: Integer (no decimal point).

Applies when: Used when methods.association is pyocto.

Example:

```yaml
12
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.pyocto.location_split_return

Number of search levels reserved for sampling; must be smaller than location_split_depth.

Format: Integer (no decimal point).

Applies when: Used when methods.association is pyocto.

Example:

```yaml
8
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.pyocto.refinement_iterations

Number of alternating event-location and pick-refinement iterations.

Format: Integer (no decimal point).

Applies when: Used when methods.association is pyocto.

Example:

```yaml
8
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.pyocto.threads

Number of PyOcto computation threads.

Format: Integer (no decimal point).

Applies when: Used when methods.association is pyocto.

Example:

```yaml
8
```

Source: [documentation](https://pyocto.readthedocs.io/en/latest/pages/associator.html)

## associate.gamma.method

Mixture-model association method: Bayesian Gaussian mixture BGMM or Gaussian mixture GMM.

Format: Text choice: BGMM, GMM.

Applies when: Used when methods.association is gamma.

Example:

```yaml
"BGMM"
```

Source: [documentation](https://ai4eps.github.io/GaMMA/)

## associate.gamma.vp_km_s

Reference P speed used with the 1D GaMMA setup. When 0D is selected, the effective P speed comes from the centralized homogeneous Vp; edit that value in the velocity-model editor.

Format: Number (integer or decimal).

Unit: km/s

Applies when: Used when methods.association is gamma.

Example:

```yaml
6.0
```

Source: [documentation](https://ai4eps.github.io/GaMMA/)

## associate.gamma.vs_km_s

Reference S speed used with the 1D GaMMA setup. When 0D is selected, the effective S speed comes from the centralized homogeneous Vs.

Format: Number (integer or decimal).

Unit: km/s

Applies when: Used when methods.association is gamma.

Example:

```yaml
3.5
```

Source: [documentation](https://ai4eps.github.io/GaMMA/)

## associate.gamma.use_amplitude

Include pick amplitudes in association; requires meaningful and consistently calibrated amplitude inputs.

Format: Boolean: true or false.

Applies when: Used when methods.association is gamma.

Example:

```yaml
false
```

Source: [documentation](https://ai4eps.github.io/GaMMA/)

## associate.gamma.minimum_pick_score

Minimum input pick probability retained before GaMMA association.

Format: Number (integer or decimal).

Applies when: Used when methods.association is gamma.

Example:

```yaml
0.5
```

## associate.gamma.minimum_picks

Minimum total accepted picks per event.

Format: Integer (no decimal point).

Applies when: Used when methods.association is gamma.

Example:

```yaml
6
```

Source: [documentation](https://ai4eps.github.io/GaMMA/)

## associate.gamma.minimum_p_picks

Minimum accepted P picks per event.

Format: Integer (no decimal point).

Applies when: Used when methods.association is gamma.

Example:

```yaml
3
```

Source: [documentation](https://ai4eps.github.io/GaMMA/)

## associate.gamma.minimum_s_picks

Minimum accepted S picks per event.

Format: Integer (no decimal point).

Applies when: Used when methods.association is gamma.

Example:

```yaml
2
```

Source: [documentation](https://ai4eps.github.io/GaMMA/)

## associate.gamma.minimum_stations

Minimum distinct physical stations supporting an output event.

Format: Integer (no decimal point).

Applies when: Used when methods.association is gamma.

Example:

```yaml
4
```

## associate.gamma.min_station_support

Minimum nearby-station support fraction for retaining an event. Zero disables this check. The GaMMA 1.15 support test rejects candidates whose nearest reliable stations did not pick.

Format: Number (integer or decimal).

Limits: minimum: 0; maximum: 1.

Applies when: Used when methods.association is gamma.

Example:

```yaml
0.3
```

## associate.gamma.use_dbscan

Split picks with DBSCAN before mixture fitting to reduce problem size.

Format: Boolean: true or false.

Applies when: Used when methods.association is gamma.

Example:

```yaml
true
```

Source: [documentation](https://ai4eps.github.io/GaMMA/)

## associate.gamma.dbscan_eps_s

DBSCAN time-neighborhood scale in seconds; too small can split sequences and too large increases fit cost.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.association is gamma.

Example:

```yaml
6.0
```

Source: [documentation](https://ai4eps.github.io/GaMMA/)

## associate.gamma.dbscan_min_samples

Minimum neighborhood size for a DBSCAN core sample.

Format: Integer (no decimal point).

Applies when: Used when methods.association is gamma.

Example:

```yaml
3
```

Source: [documentation](https://ai4eps.github.io/GaMMA/)

## associate.gamma.oversample_factor

Multiplier for the initial number of mixture components; larger values can increase fitting cost.

Format: Integer (no decimal point).

Applies when: Used when methods.association is gamma.

Example:

```yaml
8
```

Source: [documentation](https://ai4eps.github.io/GaMMA/)

## associate.gamma.initial_points

Legacy spatial-seeding counts [x, y, z] retained in the project configuration. The installed GaMMA 1.15 initialization no longer reads this setting; changing it does not alter that initializer.

Format: YAML list in square brackets; preserve the item order and element types.

Applies when: Used when methods.association is gamma.

Example:

```yaml
[1, 1, 1]
```

## associate.gamma.max_sigma_time_s

Maximum absolute arrival-time residual for retaining a pick after event refitting. In the installed GaMMA 1.15 adapter this maps to max_residual_time, not a covariance-matrix variance cutoff.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.association is gamma.

Example:

```yaml
1.0
```

Source: [documentation](https://ai4eps.github.io/GaMMA/)

## associate.gamma.max_sigma_amplitude

Maximum absolute log10-amplitude residual for retaining a pick after event refitting when amplitude is used; maps to max_residual_amplitude in GaMMA 1.15.

Format: Number (integer or decimal).

Applies when: Used when methods.association is gamma.

Example:

```yaml
1.0
```

Source: [documentation](https://ai4eps.github.io/GaMMA/)

## associate.gamma.covariance_prior

Two diagonal Wishart covariance-prior scales [time_s_squared, log10_amplitude_squared] for BGMM. With amplitude disabled only the time entry is used. These are covariance-prior values, not standard deviations.

Format: YAML list in square brackets; preserve the item order and element types.

Applies when: Used when methods.association is gamma.

Example:

```yaml
[5.0, 2.0]
```

Source: [documentation](https://ai4eps.github.io/GaMMA/)

## associate.gamma.output_deduplication.enabled

Clean duplicate same-station, same-phase assignments within each output event.

Format: Boolean: true or false.

Applies when: Used when methods.association is gamma.

Example:

```yaml
true
```

## associate.gamma.output_deduplication.tolerance_s

Maximum full-group arrival-time span for grouping duplicate assignments; not a pairwise chaining tolerance.

Format: Number (integer or decimal).

Unit: s

Limits: greater than: 0.

Applies when: Used when methods.association is gamma.

Example:

```yaml
0.3
```

## associate.gamma.output_deduplication.conflict_policy

best_residual retains the preferred fit; reject_group drops the conflicting duplicate group.

Format: Choice: "best_residual", "reject_group".

Applies when: Used when methods.association is gamma.

Example:

```yaml
"best_residual"
```

## associate.gamma.output_deduplication.refit

Refit the event after duplicate assignments are removed.

Format: Boolean: true or false.

Applies when: Used when methods.association is gamma.

Example:

```yaml
true
```

## associate.gamma.ncpu

Number of GaMMA worker processes.

Format: Integer (no decimal point).

Applies when: Used when methods.association is gamma.

Example:

```yaml
8
```

Source: [documentation](https://ai4eps.github.io/GaMMA/)

## absolute.engine

Absolute-location method: PQL-AbsLoc. The internal configuration identifier hypoinverse_style is retained for compatibility.

Format: Choice: "hypoinverse_style".

Example:

```yaml
"hypoinverse_style"
```

## absolute.primary_solution

Select the exported primary solution; joint uses the jointly fitted P/S solution.

Format: Choice: "joint", "p_only", "s_downweighted".

Example:

```yaml
"joint"
```

## absolute.hypoinverse.vp_vs_ratio

Optional constant Vp/Vs override; null uses the shared model's S-wave representation.

Format: Number greater than 1, or null to use the shared model.

Example:

```yaml
1.73
```

## absolute.hypoinverse.eigenvalue_cutoff

Minimum retained eigenvalue scale in the hypocentral SVD update; removes poorly resolved adjustment directions.

Format: Number (integer or decimal).

Example:

```yaml
0.012
```

## absolute.hypoinverse.damping

Damping control for hypocentral adjustments in the PQL-AbsLoc solver.

Format: Number (integer or decimal).

Example:

```yaml
0.9
```

## absolute.hypoinverse.reading_error_s

Assumed phase-reading error used in the solver's uncertainty estimate.

Format: Number (integer or decimal).

Unit: s

Example:

```yaml
0.15
```

## absolute.hypoinverse.error_coefficient

Scale applied to the residual-dependent error contribution.

Format: Number (integer or decimal).

Example:

```yaml
1.0
```

## absolute.hypoinverse.distance_start

Iteration at which distance-based observation downweighting starts.

Format: Integer (no decimal point).

Example:

```yaml
4
```

## absolute.hypoinverse.distance_cutoff_km

Lower bound of the distance-weight scale. The actual scale is max(second-nearest contributing distance, this value); near/far factors set the taper limits.

Format: Number (integer or decimal).

Unit: km

Example:

```yaml
50.0
```

## absolute.hypoinverse.distance_near_factor

Multiplier of the base distance scale where the distance taper starts.

Format: Number (integer or decimal).

Example:

```yaml
1.0
```

## absolute.hypoinverse.distance_far_factor

Multiplier where the distance taper reaches zero; greater than the near factor.

Format: Number (integer or decimal).

Example:

```yaml
3.0
```

## absolute.hypoinverse.residual_start

Iteration at which residual-based observation downweighting starts.

Format: Integer (no decimal point).

Example:

```yaml
4
```

## absolute.hypoinverse.rms_floor_s

Lower bound of the RMS scale used to compute residual-weight cutoffs.

Format: Number (integer or decimal).

Unit: s

Example:

```yaml
0.16
```

## absolute.hypoinverse.residual_near_factor

Multiplier of the RMS scale where residual tapering starts.

Format: Number (integer or decimal).

Example:

```yaml
1.5
```

## absolute.hypoinverse.residual_far_factor

Multiplier where residual tapering reaches zero; greater than the near factor.

Format: Number (integer or decimal).

Example:

```yaml
3.0
```

## absolute.surface_vp_km_s

P velocity for the receiver-elevation term; null inherits the shared surface model.

Format: Positive number in km/s, or null to inherit the shared model.

Unit: km/s

Example:

```yaml
5.0
```

## absolute.surface_vs_km_s

S velocity for the receiver-elevation term; null inherits the shared surface model.

Format: Positive number in km/s, or null to inherit the shared model.

Unit: km/s

Example:

```yaml
2.89
```

## absolute.station_delays.minimum_events

Minimum calibration-event count required to accept a station correction.

Format: Integer (no decimal point).

Example:

```yaml
0
```

## absolute.station_delays.maximum_mad_s

Largest accepted correction MAD in seconds; null disables this screening cutoff.

Format: Nonnegative number in seconds, or null to disable this filter.

Unit: s

Example:

```yaml
0.2
```

## absolute.sigma_p_s

Assumed P-pick standard deviation for observation weighting; smaller values increase relative weight.

Format: Number (integer or decimal).

Unit: s

Limits: greater than: 0.

Example:

```yaml
0.1
```

## absolute.sigma_s_s

Assumed S-pick standard deviation for observation weighting.

Format: Number (integer or decimal).

Unit: s

Limits: greater than: 0.

Example:

```yaml
0.25
```

## absolute.s_downweight_factor

Multiplier of S standard deviation for the P/S downweighted comparison solution; larger values reduce S influence there.

Format: Number (integer or decimal).

Example:

```yaml
1.5
```

## absolute.trial_depths_km

Explicit starting depths in km; [] supplies no manual depth list. Adaptive multistart settings remain separate.

Format: YAML list in square brackets; preserve the item order and element types.

Unit: km

Example:

```yaml
[]
```

## absolute.horizontal_offsets_km

Horizontal trial offsets around the initial location, in km.

Format: YAML list in square brackets; preserve the item order and element types.

Unit: km

Limits: minimum list length: 1.

Example:

```yaml
[0.0]
```

## absolute.multistart.mode

Choose how additional starting locations are constructed; adaptive adds trials for flagged difficult events.

Format: Text choice: fixed or adaptive.

Example:

```yaml
"adaptive"
```

## absolute.multistart.depth_quantiles

Fractions of the allowed depth interval used for trial starting depths; each lies between 0 and 1.

Format: YAML list in square brackets; preserve the item order and element types.

Example:

```yaml
[0.1, 0.3, 0.5, 0.7, 0.9]
```

## absolute.multistart.horizontal_d2_factors

Multipliers of the second-nearest-station distance for adaptive horizontal trial offsets.

Format: YAML list in square brackets; preserve the item order and element types.

Example:

```yaml
[0.15]
```

## absolute.multistart.maximum_horizontal_offset_km

Upper limit of an adaptive horizontal trial offset.

Format: Number (integer or decimal).

Unit: km

Example:

```yaml
3.0
```

## absolute.multistart.trigger_gap_deg

Azimuthal gap at or above which the initial solution is flagged for additional starting trials.

Format: Number (integer or decimal).

Unit: degrees

Example:

```yaml
120.0
```

## absolute.multistart.trigger_condition

Condition-number threshold that flags a poorly resolved initial solution for additional trials.

Format: Number (integer or decimal).

Example:

```yaml
1000.0
```

## absolute.multistart.trigger_shift_km

Location-shift threshold used to flag the initial solution for additional trials.

Format: Number (integer or decimal).

Unit: km

Example:

```yaml
3.0
```

## absolute.multistart.trigger_rms_s

Arrival-time RMS threshold used to flag the initial solution for additional trials.

Format: Number (integer or decimal).

Unit: s

Example:

```yaml
0.3
```

## absolute.max_iterations

Maximum location iterations per starting solution.

Format: Integer (no decimal point).

Example:

```yaml
20
```

## absolute.uncertainty.station_jackknife

Control leave-one-station-out location tests; auto runs them according to station coverage and quality triggers.

Format: Text choice: off, auto or always.

Example:

```yaml
"auto"
```

## absolute.uncertainty.jackknife_minimum_stations

Minimum number of contributing stations for station-jackknife tests.

Format: Integer (no decimal point).

Example:

```yaml
8
```

## absolute.uncertainty.jackknife_maximum_runs

Maximum leave-one-station-out location runs per event.

Format: Integer (no decimal point).

Example:

```yaml
12
```

## absolute.uncertainty.velocity_scale_factors

Multipliers of physical velocities used for sensitivity tests; these do not overwrite the shared model.

Format: YAML list in square brackets; preserve the item order and element types.

Example:

```yaml
[0.97, 1.03]
```

## absolute.uncertainty.velocity_trigger_horizontal_km

Horizontal uncertainty threshold that triggers velocity-sensitivity tests.

Format: Number (integer or decimal).

Unit: km

Example:

```yaml
1.0
```

## absolute.uncertainty.velocity_trigger_depth_km

Depth uncertainty threshold that triggers velocity-sensitivity tests.

Format: Number (integer or decimal).

Unit: km

Example:

```yaml
3.0
```

## absolute.workers

Number of parallel event-location worker processes.

Format: Integer (no decimal point).

Limits: minimum: 1.

Example:

```yaml
4
```

## magnitude.waveform_layout

Waveform directory layout expected by the magnitude adapter; currently daily_sac.

Format: Text choice: daily_sac.

Example:

```yaml
"daily_sac"
```

## magnitude.relocated_only

Limit magnitude estimation to events retained in the relative catalog when enabled.

Format: Boolean: true or false.

Example:

```yaml
false
```

## magnitude.workers

Number of parallel magnitude worker processes.

Format: Integer (no decimal point).

Limits: minimum: 1.

Example:

```yaml
2
```

## magnitude.remove_instrument_response

Convert waveform counts to physical units using the matching instrument response.

Format: Boolean: true or false.

Example:

```yaml
true
```

Source: [documentation](https://docs.obspy.org/packages/autogen/obspy.core.trace.Trace.remove_response.html)

## magnitude.response_output

Physical units after response removal: DISP is m, VEL is m/s and ACC is m/s^2. Magnitude preprocessing must match the intended calibration.

Format: Text choice: VEL, DISP, ACC.

Example:

```yaml
"VEL"
```

Source: [documentation](https://docs.obspy.org/packages/autogen/obspy.core.trace.Trace.remove_response.html)

## magnitude.response_water_level

Water-level stabilization of inverse response amplitude, in dB. Not a waveform amplitude or probability threshold.

Format: Number (integer or decimal).

Unit: dB

Example:

```yaml
60.0
```

Source: [documentation](https://docs.obspy.org/packages/autogen/obspy.core.trace.Trace.remove_response.html)

## magnitude.response_prefilter_hz

Four response-removal taper corners [f1, f2, f3, f4] in Hz; strictly increasing and below Nyquist.

Format: YAML list in square brackets; preserve the item order and element types.

Unit: Hz

Example:

```yaml
[0.05, 0.1, 10.0, 15.0]
```

Source: [documentation](https://docs.obspy.org/packages/autogen/obspy.core.trace.Trace.remove_response.html)

## magnitude.response_minimum_station_coverage

Minimum fraction of required stations with valid matching response metadata.

Format: Number (integer or decimal).

Limits: greater than: 0; maximum: 1.

Example:

```yaml
0.8
```

## magnitude.simulate_wood_anderson

Simulate the Wood-Anderson response before measuring local-magnitude amplitude.

Format: Boolean: true or false.

Example:

```yaml
true
```

## magnitude.wood_anderson_gain

Gain used by the simulated Wood-Anderson response; keep consistent with the amplitude calibration.

Format: Integer (no decimal point).

Example:

```yaml
2080
```

## magnitude.horizontal_component_pairs

Alternative pairs of horizontal component suffixes. Each pair requires two simultaneous matching traces.

Format: YAML list in square brackets; preserve the item order and element types.

Example:

```yaml
[["E", "N"], ["2", "1"]]
```

## magnitude.horizontal_amplitude_method

Combine horizontal Wood-Anderson amplitudes: mean averages the two half peak-to-peak component amplitudes; max takes the larger; vector takes the maximum vector amplitude.

Format: Text choice: mean, max, vector.

Example:

```yaml
"mean"
```

## magnitude.signal_start_before_s

How far the signal-amplitude window begins before the selected phase arrival.

Format: Number (integer or decimal).

Unit: s

Example:

```yaml
0.5
```

## magnitude.signal_window_s

Duration of the signal-amplitude measurement window.

Format: Number (integer or decimal).

Unit: s

Example:

```yaml
3.0
```

## magnitude.noise_gap_s

Gap between the beginning of the signal window and the end of the preceding noise window, in seconds.

Format: Number (integer or decimal).

Unit: s

Example:

```yaml
0.5
```

## magnitude.noise_window_s

Duration of the pre-arrival noise window used for SNR.

Format: Number (integer or decimal).

Unit: s

Example:

```yaml
3.0
```

## magnitude.minimum_snr

Minimum signal-to-noise ratio for accepting a station amplitude.

Format: Number (integer or decimal).

Example:

```yaml
3.0
```

## magnitude.minimum_distance_km

Minimum source-station distance for magnitude estimation.

Format: Number (integer or decimal).

Unit: km

Example:

```yaml
1.0
```

## magnitude.maximum_distance_km

Maximum source-station distance for magnitude estimation.

Format: Number (integer or decimal).

Unit: km

Example:

```yaml
150.0
```

## magnitude.minimum_stations

Minimum accepted station magnitudes needed to report an event magnitude.

Format: Integer (no decimal point).

Limits: minimum: 1.

Example:

```yaml
2
```

## magnitude.station_outlier_mad_multiplier

MAD-based cutoff for rejecting outlying station magnitudes before event aggregation.

Format: Number (integer or decimal).

Example:

```yaml
3.5
```

## magnitude.attenuation_relation

Regional distance-attenuation relation used to convert amplitude to local magnitude; select a supported regional calibration.

Format: Text choice: bakun_joyner_1984 or hutton_boore_1987.

Example:

```yaml
"bakun_joyner_1984"
```

## magnitude.allow_p_pick_fallback

Allow fallback timing when an appropriate S pick is missing, using the available P pick and velocity estimates.

Format: Boolean: true or false.

Example:

```yaml
true
```

## magnitude.fallback_vp_km_s

P speed used for fallback phase-window timing; not a replacement for the location velocity model.

Format: Number (integer or decimal).

Unit: km/s

Example:

```yaml
6.0
```

## magnitude.fallback_vs_km_s

S speed used for fallback phase-window timing; positive and below fallback Vp.

Format: Number (integer or decimal).

Unit: km/s

Example:

```yaml
3.5
```

## magnitude.md.coefficients

Regional calibration for Md = a + b*log10(duration_s) + linear*duration_s + distance*distance_km + depth*depth_km, plus any station/component corrections. All five coefficients must be finite numbers. null is valid only while duration magnitude is not selected. Duration is in seconds and distance/depth in km.

Format: YAML mapping: {a: number, b: number, distance: number, depth: number, linear: number}, or null while inactive. Coefficients require regional calibration; no universal values are supplied.

Applies when: Used when methods.magnitude is duration_magnitude.

Example:

```yaml
null
```

## magnitude.md.channels

Channel codes eligible for coda-duration measurements.

Format: YAML list in square brackets; preserve the item order and element types.

Applies when: Used when methods.magnitude is duration_magnitude.

Example:

```yaml
["EHZ", "HHZ"]
```

## magnitude.md.filter_hz

Band-pass corner frequencies [low, high] in Hz for duration measurements.

Format: YAML list in square brackets; preserve the item order and element types.

Unit: Hz

Applies when: Used when methods.magnitude is duration_magnitude.

Example:

```yaml
[1.0, 10.0]
```

## magnitude.md.filter_padding_s

Extra waveform padding for filtering, removed from the measurement interval.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.magnitude is duration_magnitude.

Example:

```yaml
15.0
```

## magnitude.md.termination_mode

Choose noise-relative or fixed-velocity threshold for determining coda termination.

Format: Text choice: noise_relative or fixed_velocity.

Applies when: Used when methods.magnitude is duration_magnitude.

Example:

```yaml
"noise_relative"
```

## magnitude.md.noise_multiplier

Coda termination threshold relative to the measured noise level, active in noise_relative mode.

Format: Number (integer or decimal).

Applies when: Used when methods.magnitude is duration_magnitude.

Example:

```yaml
3.0
```

## magnitude.md.fixed_rms_velocity_m_s

Absolute RMS velocity threshold for fixed-threshold coda termination; not used in noise_relative mode.

Format: Positive number in m/s for fixed-threshold mode, or null when inactive.

Unit: s

Applies when: Used when methods.magnitude is duration_magnitude.

Example:

```yaml
1e-06
```

## magnitude.md.noise_window_s

Length of the background-noise window used for duration estimation.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.magnitude is duration_magnitude.

Example:

```yaml
20.0
```

## magnitude.md.noise_gap_s

Separation of the noise window from the phase arrival.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.magnitude is duration_magnitude.

Example:

```yaml
5.0
```

## magnitude.md.rms_window_s

Width of the sliding RMS window used to detect coda termination.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.magnitude is duration_magnitude.

Example:

```yaml
1.0
```

## magnitude.md.hold_s

Required continuous below-threshold duration before declaring coda termination.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.magnitude is duration_magnitude.

Example:

```yaml
5.0
```

## magnitude.md.minimum_duration_s

Minimum accepted coda duration.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.magnitude is duration_magnitude.

Example:

```yaml
10.0
```

## magnitude.md.maximum_duration_s

Maximum coda search/acceptance duration.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.magnitude is duration_magnitude.

Example:

```yaml
300.0
```

## magnitude.md.after_s_s

Delay after the S arrival before searching for coda termination.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.magnitude is duration_magnitude.

Example:

```yaml
5.0
```

## magnitude.md.overlap_guard_s

Safety interval before the next event to avoid measuring overlapping coda.

Format: Number (integer or decimal).

Unit: s

Applies when: Used when methods.magnitude is duration_magnitude.

Example:

```yaml
2.0
```

## magnitude.md.minimum_snr

Minimum signal-to-noise ratio required for a valid duration measurement.

Format: Number (integer or decimal).

Applies when: Used when methods.magnitude is duration_magnitude.

Example:

```yaml
5.0
```

## absolute_uncertainty.jackknife_sigma_multiplier

Multiplier converting the jackknife spread to the reported interval scale; 1.95996 corresponds to a normal 95% scale, not guaranteed actual coverage.

Format: Number (integer or decimal).

Limits: greater than: 0.

Example:

```yaml
1.95996398454
```

## absolute_uncertainty.quality_grades.rms_s

Three increasing RMS cutoffs for quality grades A, B and C; worse values fall in D.

Format: YAML list in square brackets; preserve the item order and element types.

Unit: s

Example:

```yaml
[0.15, 0.3, 0.5]
```

## absolute_uncertainty.quality_grades.horizontal_km

Three increasing horizontal-uncertainty cutoffs for grades A, B and C.

Format: YAML list in square brackets; preserve the item order and element types.

Unit: km

Example:

```yaml
[1.0, 2.5, 5.0]
```

## absolute_uncertainty.quality_grades.depth_km

Three increasing depth-uncertainty cutoffs for grades A, B and C.

Format: YAML list in square brackets; preserve the item order and element types.

Unit: km

Example:

```yaml
[2.0, 5.0, 10.0]
```

## absolute_uncertainty.quality_grades.gap_deg

Three increasing azimuthal-gap cutoffs for grades A, B and C.

Format: YAML list in square brackets; preserve the item order and element types.

Unit: degrees

Example:

```yaml
[120.0, 180.0, 270.0]
```

## absolute_uncertainty.quality_grades.minimum_observations

Three decreasing minimum observation counts for grades A, B and C; unlike error cutoffs, larger counts are better.

Format: YAML list in square brackets; preserve the item order and element types.

Example:

```yaml
[12, 8, 4]
```

## relocate.method

Relative-location workflow; this release uses hypodd.

Format: Text string.

Example:

```yaml
"hypodd"
```

## relocate.recover_origin_times

Legacy compatibility setting; current relative output already includes corrected origin times.

Format: Boolean: true or false.

Example:

```yaml
false
```

## relocate.maximum_pairing_allocation_gb

Memory guard for ph2dt pairing arrays plus runtime allowance, in GiB. Raising it permits larger allocations; it does not reduce memory usage.

Format: Number (integer or decimal).

Unit: GiB

Example:

```yaml
8.0
```

## relocate.cross_correlation.corr_method

Correlation algorithm used to measure differential arrival times between waveform pairs.

Format: Text: sliding_window (the currently validated algorithm).

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
"sliding_window"
```

## relocate.cross_correlation.p_channels

Ordered channel codes eligible for P-wave correlation windows.

Format: YAML list in square brackets; preserve the item order and element types.

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
["HHZ", "EHZ"]
```

## relocate.cross_correlation.s_channels

Ordered channel codes eligible for S-wave correlation windows.

Format: YAML list in square brackets; preserve the item order and element types.

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
["HHN", "HHE", "EHN", "EHE"]
```

## relocate.cross_correlation.do_filter

Apply the configured band-pass filter before waveform correlation.

Format: Boolean: true or false.

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
true
```

## relocate.cross_correlation.bandpass

Band-pass settings [low_Hz, high_Hz, filter_order, zero_phase]. Frequencies must lie below Nyquist; order is a positive integer and zero_phase is Boolean.

Format: YAML list in square brackets; preserve the item order and element types.

Limits: minimum list length: 4; maximum list length: 4.

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
[1.0, 10.0, 4, true]
```

## relocate.cross_correlation.do_resample

Resample waveform segments to a common sampling rate before correlation.

Format: Boolean: true or false.

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
true
```

## relocate.cross_correlation.resample_fs

Sampling rate after resampling, in Hz; filter corners must remain below half this rate.

Format: Number (integer or decimal).

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
100.0
```

## relocate.cross_correlation.p_window_s.pre

P-wave template duration before its picked arrival.

Format: Number (integer or decimal).

Unit: s

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0.1
```

## relocate.cross_correlation.p_window_s.post

P-wave template duration after its picked arrival.

Format: Number (integer or decimal).

Unit: s

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0.6
```

## relocate.cross_correlation.p_window_s.search

Allowed time-lag search around the P-phase differential-time prediction.

Format: Number (integer or decimal).

Unit: s

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0.3
```

## relocate.cross_correlation.s_window_s.pre

S-wave template duration before its picked arrival.

Format: Number (integer or decimal).

Unit: s

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0.2
```

## relocate.cross_correlation.s_window_s.post

S-wave template duration after its picked arrival.

Format: Number (integer or decimal).

Unit: s

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
1.0
```

## relocate.cross_correlation.s_window_s.search

Allowed time-lag search around the S-phase differential-time prediction.

Format: Number (integer or decimal).

Unit: s

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0.4
```

## relocate.cross_correlation.threshold

Minimum raw normalized correlation coefficient for accepting a measurement. Stored differential-time weights may differ after weighting.

Format: Number (integer or decimal).

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0.75
```

## relocate.cross_correlation.p_threshold

P-specific correlation threshold; null inherits threshold.

Format: Number between 0 and 1, or null for the documented inherited/model threshold.

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0.8
```

## relocate.cross_correlation.s_threshold

S-specific correlation threshold; null inherits threshold.

Format: Number between 0 and 1, or null for the documented inherited/model threshold.

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0.75
```

## relocate.cross_correlation.max_correction_s.p

Largest accepted P differential-time correction relative to the pick-based lag.

Format: Number (integer or decimal).

Unit: s

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0.3
```

## relocate.cross_correlation.max_correction_s.s

Largest accepted S differential-time correction relative to the pick-based lag.

Format: Number (integer or decimal).

Unit: s

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0.4
```

## relocate.cross_correlation.peak_edge_margin_s

Reject peaks too close to the time-lag search boundary by this margin.

Format: Number (integer or decimal).

Unit: s

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0.05
```

## relocate.cross_correlation.peak_exclusion_s

Excluded time interval around the best peak when searching for a competing peak.

Format: Number (integer or decimal).

Unit: s

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0.12
```

## relocate.cross_correlation.minimum_peak_margin

Minimum difference between the best correlation peak and a competing peak; rejects ambiguous lag measurements.

Format: Number (integer or decimal).

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0.05
```

## relocate.cross_correlation.snr_enabled

Apply signal-to-noise screening before accepting waveform-pair measurements.

Format: Boolean: true or false.

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
true
```

## relocate.cross_correlation.snr_threshold

Minimum waveform signal-to-noise ratio for correlation input.

Format: Number (integer or decimal).

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
3.0
```

## relocate.cross_correlation.snr_noise_window_s

Noise interval [start, end] relative to the phase arrival; negative offsets precede the pick.

Format: YAML list in square brackets; preserve the item order and element types.

Unit: s

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
[-1.5, -0.5]
```

## relocate.cross_correlation.snr_signal_window_s.P

P-wave signal interval [start, end] relative to the P arrival.

Format: YAML list in square brackets; preserve the item order and element types.

Unit: s

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
[0.0, 0.6]
```

## relocate.cross_correlation.snr_signal_window_s.S

S-wave signal interval [start, end] relative to the S arrival.

Format: YAML list in square brackets; preserve the item order and element types.

Unit: s

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
[0.0, 1.0]
```

## relocate.cross_correlation.minimum_observations_per_pair

Minimum retained differential-time observations for an event pair.

Format: Integer (no decimal point).

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
4
```

## relocate.cross_correlation.minimum_stations_per_pair

Minimum distinct physical stations contributing valid observations to an event pair.

Format: Integer (no decimal point).

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
3
```

## relocate.cross_correlation.minimum_p_observations_per_pair

Minimum retained P differential-time observations for an event pair; zero disables this extra minimum.

Format: Integer (no decimal point).

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0
```

## relocate.cross_correlation.minimum_s_observations_per_pair

Minimum retained S differential-time observations for an event pair; zero disables this extra minimum.

Format: Integer (no decimal point).

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0
```

## relocate.cross_correlation.maximum_pair_lag_mad_s

Maximum MAD of the accepted pair's lag corrections; screens inconsistent measurements.

Format: Number (integer or decimal).

Unit: s

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0.15
```

## relocate.cross_correlation.maximum_magnitude_difference

Maximum event magnitude difference allowed for a waveform pair when magnitudes are available.

Format: Number (integer or decimal).

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
1.5
```

## relocate.cross_correlation.require_pair_magnitudes

Reject a pair if its magnitudes are unavailable, rather than skipping the magnitude-difference test.

Format: Boolean: true or false.

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
false
```

## relocate.cross_correlation.io_batch

Number of event-pair work items processed per I/O batch; affects memory and throughput.

Format: Integer (no decimal point).

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
4000
```

## relocate.cross_correlation.day_cache_mb

In-memory daily waveform cache limit, in MiB.

Format: Integer (no decimal point).

Unit: MiB

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
512
```

## relocate.cross_correlation.use_gpu

Enable GPU correlation when supported; requires a compatible device and dependencies.

Format: Boolean: true or false.

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
false
```

## relocate.cross_correlation.gpu_device

Zero-based GPU device index used when GPU correlation is enabled.

Format: Integer (no decimal point).

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
0
```

## relocate.cross_correlation.gpu_batch

Number of correlation items per GPU batch; reduce if device memory is insufficient.

Format: Integer (no decimal point).

Applies when: Used for waveform CC when stages.relative and stages.cross_correlation are enabled.

Example:

```yaml
4096
```

## bootstrap.method

Uncertainty approach: rerun the existing relative-location network with resampled observations.

Format: Text string.

Example:

```yaml
"hypodd_resampling"
```

## bootstrap.samples

Number of resampling trials. At least 3 are required by this release; larger ensembles give more stable uncertainty estimates at greater cost.

Format: Integer (no decimal point).

Limits: minimum: 3.

Example:

```yaml
3
```

## bootstrap.seed

Integer random seed used for repeatable resampling.

Format: Integer (no decimal point).

Example:

```yaml
42
```

## bootstrap.iteration_timeout_s

Maximum elapsed time for one resampling trial, not the whole batch. Enter positive integer seconds, or `Inf` for no time limit. Default: `600`. Stop remains available.

## bootstrap.minimum_success_fraction

Minimum successful-trial fraction required for the bootstrap stage to pass.

Format: Number (integer or decimal).

Example:

```yaml
0.8
```

## bootstrap.minimum_event_fraction

Minimum retained-event fraction required within a trial.

Format: Number (integer or decimal).

Example:

```yaml
0.8
```

## runtime.seisbench_environment

Optional Conda environment name for picking; empty text uses the active workflow Python environment.

Format: Text string.

Example:

```yaml
""
```

## versions.inputs.download

Upstream version to use. The default is v1. Select a completed version or a matching output in this run. auto and latest enable automatic selection.

Format: Text: auto or an existing stage version label.

Example:

```yaml
"v1"
```

## versions.inputs.pick

Upstream version to use. The default is v1. Select a completed version or a matching output in this run. auto and latest enable automatic selection.

Format: Text: auto or an existing stage version label.

Example:

```yaml
"v1"
```

## versions.inputs.associate

Upstream version to use. The default is v1. Select a completed version or a matching output in this run. auto and latest enable automatic selection.

Format: Text: auto or an existing stage version label.

Example:

```yaml
"v1"
```

## versions.inputs.absolute

Upstream version to use. The default is v1. Select a completed version or a matching output in this run. auto and latest enable automatic selection.

Format: Text: auto or an existing stage version label.

Example:

```yaml
"v1"
```

## versions.inputs.magnitude

Upstream version to use. The default is v1. Select a completed version or a matching output in this run. auto and latest enable automatic selection.

Format: Text: auto or an existing stage version label.

Example:

```yaml
"v1"
```

## versions.inputs.absolute_uncertainty

Upstream version to use. The default is v1. Select a completed version or a matching output in this run. auto and latest enable automatic selection.

Format: Text: auto or an existing stage version label.

Example:

```yaml
"v1"
```

## versions.inputs.relocate

Upstream version to use. The default is v1. Select a completed version or a matching output in this run. auto and latest enable automatic selection.

Format: Text: auto or an existing stage version label.

Example:

```yaml
"v1"
```

## versions.inputs.bootstrap

Upstream version to use. The default is v1. Select a completed version or a matching output in this run. auto and latest enable automatic selection.

Format: Text: auto or an existing stage version label.

Example:

```yaml
"v1"
```

## versions.inputs.ct

The CT row under **Set stage version → CT / CC** selects the named CT version.

Format: An existing CT version name, such as `v1`.

## versions.inputs.cc

The CC row under **Set stage version → CT / CC** selects the named CC version.

Format: An existing CC version name, such as `v1`.

## versions.outputs.download

Output version for this stage. A regular run replaces this version. Enter a new name such as v2 to preserve v1.

Format: 1–48 letters, numbers, underscores, dots, or hyphens. Start with a letter or number.

Example:

```yaml
"v1"
```

## versions.outputs.pick

Output version for this stage. A regular run replaces this version. Enter a new name such as v2 to preserve v1.

Format: 1–48 letters, numbers, underscores, dots, or hyphens. Start with a letter or number.

Example:

```yaml
"v1"
```

## versions.outputs.associate

Output version for this stage. A regular run replaces this version. Enter a new name such as v2 to preserve v1.

Format: 1–48 letters, numbers, underscores, dots, or hyphens. Start with a letter or number.

Example:

```yaml
"v1"
```

## versions.outputs.absolute

Output version for this stage. A regular run replaces this version. Enter a new name such as v2 to preserve v1.

Format: 1–48 letters, numbers, underscores, dots, or hyphens. Start with a letter or number.

Example:

```yaml
"v1"
```

## versions.outputs.magnitude

Output version for this stage. A regular run replaces this version. Enter a new name such as v2 to preserve v1.

Format: 1–48 letters, numbers, underscores, dots, or hyphens. Start with a letter or number.

Example:

```yaml
"v1"
```

## versions.outputs.absolute_uncertainty

Output version for this stage. A regular run replaces this version. Enter a new name such as v2 to preserve v1.

Format: 1–48 letters, numbers, underscores, dots, or hyphens. Start with a letter or number.

Example:

```yaml
"v1"
```

## versions.outputs.relocate

Output version for this stage. A regular run replaces this version. Enter a new name such as v2 to preserve v1.

Format: 1–48 letters, numbers, underscores, dots, or hyphens. Start with a letter or number.

Example:

```yaml
"v1"
```

## versions.outputs.bootstrap

Output version for this stage. A regular run replaces this version. Enter a new name such as v2 to preserve v1.

Format: 1–48 letters, numbers, underscores, dots, or hyphens. Start with a letter or number.

Example:

```yaml
"v1"
```

## versions.notes.download

Optional description of this stage version, recorded with its output; does not change numerical parameters.

Format: Text string.

Example:

```yaml
""
```

## versions.notes.pick

Optional description of this stage version, recorded with its output; does not change numerical parameters.

Format: Text string.

Example:

```yaml
""
```

## versions.notes.associate

Optional description of this stage version, recorded with its output; does not change numerical parameters.

Format: Text string.

Example:

```yaml
""
```

## versions.notes.absolute

Optional description of this stage version, recorded with its output; does not change numerical parameters.

Format: Text string.

Example:

```yaml
""
```

## versions.notes.magnitude

Optional description of this stage version, recorded with its output; does not change numerical parameters.

Format: Text string.

Example:

```yaml
""
```

## versions.notes.absolute_uncertainty

Optional description of this stage version, recorded with its output; does not change numerical parameters.

Format: Text string.

Example:

```yaml
""
```

## versions.notes.relocate

Optional description of this stage version, recorded with its output; does not change numerical parameters.

Format: Text string.

Example:

```yaml
""
```

## versions.notes.bootstrap

Optional description of this stage version, recorded with its output; does not change numerical parameters.

Format: Text string.

Example:

```yaml
""
```

## format

Project configuration format identifier; keep the supported value unchanged.

Format: Text string.

Example:

```yaml
"pyquakeloc.project.1.2"
```

## relocate.hypodd.ph2dt

Native ph2dt parameter block. Keep the seven columns in this exact order:
MINWGHT: minimum accepted pick weight.
MAXDIST: maximum station distance from an event pair, km.
MAXSEP: maximum hypocentral separation of paired events, km.
MAXNGH: maximum neighbors per event.
MINLNK: minimum observations defining a neighbor link.
MINOBS: minimum observations saved per pair.
MAXOBS: maximum observations saved per pair.
Use a YAML literal block (|) with * comment lines and one numeric row. Do not insert filenames; the workflow generates the required input paths.

Format: Multiline native control text. In YAML use | and indent every line. In the editor enter the text directly.

Example:

```yaml
* MINWGHT MAXDIST MAXSEP MAXNGH MINLNK MINOBS MAXOBS
        0     200     10     30      8      8     50
```

Source: [documentation](https://pubs.usgs.gov/of/2001/0113/pdf/hypoDD.pdf)

## relocate.hypodd.control

Native hypoDD controls; preserve record and column order:
IDAT IPHA DIST: data type (1=CC, 2=CT, 3=both), phase type (1=P, 2=S, 3=both), station distance limit in km.
OBSCC OBSCT: minimum CC/CT links used for clustering.
ISTART ISOLV NSET: start mode (1=cluster centroid, 2=catalog), solver (1=SVD, 2=LSQR), number of weighting rows.
Each weighting row: NITER WTCCP WTCCS WRCC WDCC WTCTP WTCTS WRCT WDCT DAMP.
NITER is the iterations in this set; WT* are relative P/S weights; WR* are residual cutoffs; WD* are interevent-distance cutoffs in km; DAMP is LSQR damping. Negative native cutoff values disable the corresponding cutoff. DAMP does not stabilize an SVD solve.
CID: cluster to relocate (0 selects all). ID: optional event-ID list.
NSET must match the number of weighting rows. Basic solver/data choices and native controls must agree. I/O paths and velocity model records are generated by the workflow.

Format: Multiline native control text. In YAML use | and indent every line. In the editor enter the text directly.

Example:

```yaml
* IDAT IPHA DIST
     3    3  200
* OBSCC OBSCT
      4     0
* ISTART ISOLV NSET
       2     2    5
* NITER WTCCP WTCCS WRCC WDCC WTCTP WTCTS WRCT WDCT DAMP
      4  0.01  0.01   -9   -9     1   0.5    6   20  100
      4  0.15  0.05  0.8   10     1   0.5    3   15  100
      4  0.25   0.1  0.5    8     1   0.4    2   12   90
      4  0.35  0.15  0.3    6   0.9   0.3    1   10   90
      4  0.35  0.15 0.15    5   0.8   0.3  0.5    8   80
* CID
    0
* ID
```

Source: [documentation](https://pubs.usgs.gov/of/2001/0113/pdf/hypoDD.pdf)

## model.id

Descriptive ID for the shared velocity model; it does not select or download a model.

Format: Text label.

Example:

```yaml
"regional_1d"
```

## model.s_wave.representation

velocity_nodes reads an explicit Vs column; affine_p_travel_time computes T_S = scale * T_P + offset_s. Choose exactly one representation.

Format: Text: velocity_nodes or affine_p_travel_time.

Applies when: Explicit Vs nodes and the affine P-to-S travel-time relation are alternatives; only the selected representation is active. Active only in stages selecting 1d; 0d uses homogeneous Vs.

Example:

```yaml
"velocity_nodes"
```

## model.s_wave.scale

Dimensionless multiplier in T_S = scale * T_P + offset_s; active only in affine_p_travel_time mode.

Format: Numeric value; units and constraints are stated above.

Unit: dimensionless

Applies when: Explicit Vs nodes and the affine P-to-S travel-time relation are alternatives; only the selected representation is active. Active only in stages selecting 1d; 0d uses homogeneous Vs.

Example:

```yaml
1.716
```

## model.s_wave.offset_s

Additive S travel-time offset in seconds; active only in affine_p_travel_time mode. This is not a velocity or depth correction. Formula: T_S = scale * T_P + offset_s.

Format: Numeric value; units and constraints are stated above.

Unit: s

Applies when: Explicit Vs nodes and the affine P-to-S travel-time relation are alternatives; only the selected representation is active. Active only in stages selecting 1d; 0d uses homogeneous Vs.

Example:

```yaml
0.557
```

## model.nodes.depth_km

Velocity-node depth below mean sea level, positive downward, in km. First depth is 0 and subsequent depths strictly increase.

Format: Numeric value; units and constraints are stated above.

Unit: km

Example:

```yaml
5.0
```

## model.nodes.vp_km_s

P-wave speed at the node in km/s; must be positive and greater than Vs when explicit Vs is used.

Format: Numeric value; units and constraints are stated above.

Unit: km/s

Example:

```yaml
5.8
```

## model.nodes.vs_km_s

S-wave speed at the node in km/s; require 0 < Vs < Vp in velocity_nodes mode. Inactive in affine mode.

Format: Numeric value; units and constraints are stated above.

Unit: km/s

Example:

```yaml
3.35
```

## model.grid.spacing_km

Travel-time table grid spacing, in km. This is separate from PyOcto association and location cell sizes. Changing it does not change the analytic 0D solver times.

Format: Numeric value; units and constraints are stated above.

Unit: km

Example:

```yaml
0.5
```

## model.grid.maximum_horizontal_distance_km

Maximum modeled horizontal event-station distance in km. Cover the full requested event/station geometry and engine cutoff distances.

Format: Numeric value; units and constraints are stated above.

Unit: km

Example:

```yaml
150.0
```

## model.grid.maximum_depth_km

Deepest modeled travel-time depth in km. Cover both physical model nodes and the event solve-depth interval.

Format: Numeric value; units and constraints are stated above.

Unit: km

Example:

```yaml
40.0
```

## magnitude.md.coefficients.a

Intercept of the regional coda-duration magnitude formula.

Format: Finite numeric coefficient; use a documented regional calibration.

Applies when: Used when methods.magnitude is duration_magnitude.

## magnitude.md.coefficients.b

Multiplier of log10(duration in seconds).

Format: Finite numeric coefficient; use a documented regional calibration.

Applies when: Used when methods.magnitude is duration_magnitude.

## magnitude.md.coefficients.distance

Coefficient multiplying source-station distance in km.

Format: Finite numeric coefficient; use a documented regional calibration.

Applies when: Used when methods.magnitude is duration_magnitude.

## magnitude.md.coefficients.depth

Coefficient multiplying source depth in km.

Format: Finite numeric coefficient; use a documented regional calibration.

Applies when: Used when methods.magnitude is duration_magnitude.

## magnitude.md.coefficients.linear

Coefficient multiplying coda duration in seconds.

Format: Finite numeric coefficient; use a documented regional calibration.

Applies when: Used when methods.magnitude is duration_magnitude.

## model.type

Shared default model: 0d uses the fixed P/S velocities defined below; 1d uses depth-dependent velocity nodes. Each stage may explicitly select 0d or 1d instead of inheriting this default.

Format: Choice: 0d or 1d.

Example:

```yaml
"1d"
```

## model.homogeneous.vp_km_s

P velocity of the uniform 0D medium. Enter it once here for every stage selecting 0d. Require Vp > Vs > 0; separate from 1D depth-node velocities.

Format: Positive number in km/s.

Unit: km/s

Example:

```yaml
6.0
```

## model.homogeneous.vs_km_s

S velocity of the uniform 0D medium. Enter it once here for every stage selecting 0d. Require Vp > Vs > 0; separate from 1D depth-node velocities.

Format: Positive number in km/s.

Unit: km/s

Example:

```yaml
3.5
```

## velocity_model.stages.associate

Velocity model used for associate. shared inherits model.type; 0d selects the fixed homogeneous Vp/Vs; 1d selects the depth-dependent nodes from the same shared file. This changes the travel-time backend, not the event search grid.

Format: Choice: shared, 0d, 1d.

Example:

```yaml
"shared"
```

## velocity_model.stages.absolute

Velocity model used for absolute. shared inherits model.type; 0d selects the fixed homogeneous Vp/Vs; 1d selects the depth-dependent nodes from the same shared file. This changes the travel-time backend, not the event search grid.

Format: Choice: shared, 0d, 1d.

Example:

```yaml
"shared"
```

## velocity_model.stages.relocate

Velocity model used for relocate. shared inherits model.type; 0d selects the fixed homogeneous Vp/Vs; 1d selects the depth-dependent nodes from the same shared file. This changes the travel-time backend, not the event search grid.

Format: Choice: shared, 0d, 1d.

Example:

```yaml
"shared"
```

