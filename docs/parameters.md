# Parameter reference

The basic settings contain data paths, geographic bounds, selected methods, optional stages, and versions. Advanced settings group tuning by stage. Paths resolve from the YAML file that contains them. See the [complete field help](parameter_help.md) for formats, examples, and available sources. The graphical and terminal interfaces use the same help.

Stage versions are described in [Stage versions](versions.md). See the [velocity model guide](velocity_model.md) for the shared 0D and 1D definitions. Configure instrument responses under `inputs` in `basic.yaml`.

## Basic settings

| Setting | Description |
|---|---|
| `project.name` | Project label used in output metadata; use letters, digits, dots, underscores and hyphens. |
| `project.output_dir` | Root folder for stage results and their versions. Relative paths are based on basic.yaml. |
| `inputs.mode` | local reads existing waveforms; fdsn enables downloading before later stages. |
| `inputs.waveform_dir` | Waveform root containing daily YYYYMMDD folders. Relative paths are based on basic.yaml. |
| `inputs.station_file` | Optional station.dat metadata file. null derives station coordinates from SAC headers. |
| `inputs.response_file` | Local StationXML matching the waveform network, station, location, channel, and epoch. Use null for automatic downloads during magnitude estimation. |
| `inputs.response_provider` | FDSN service name or URL for automatic downloads. `auto` inherits the waveform service. |
| `inputs.picks_dir` | Reuse daily YYYYMMDD/picks.csv files from this folder; null runs picking instead. |
| `inputs.model_cache_dir` | Optional local SeisBench model-weight cache; null uses the normal cache and downloaded default weights. |
| `region.start_time/end_time` | UTC midnight bounds. The start is inclusive and the end is exclusive. |
| `region.center.latitude/longitude` | Study center in decimal degrees. |
| `region.search_radius_km` | Horizontal event search radius around the region center; not the station-selection radius. |
| `region.station_radius_km` | Radius used to select/download stations around the region center. |
| `region.depth_range_km` | Allowed event depths [minimum, maximum] in km below mean sea level, positive downward. Must fit within the travel-time table. |
| `velocity_model.file` | Shared physical-model YAML file; relative to basic.yaml. Edit physical velocities in this file. |
| `velocity_model.station_delays_file` | Regional station travel-time correction CSV or `null`. See the [station correction file format](user_guide.md#station-correction-file). |
| `velocity_model.station_delay_version` | Provenance label for the station corrections; does not download or select a built-in correction set. |
| `methods.picker` | SeisBench picking architecture. OBSTransformer is an EQTransformer-based picker trained for ocean-bottom seismometer (OBS) data. Use methods.pretrained=auto to choose the matching default weights. |
| `methods.pretrained` | Choose or type a weight name for the selected picker. Refresh list queries SeisBench for available weights and descriptions. Auto uses stead for PhaseNet/EQTransformer or obst2024 for OBSTransformer. SeisBench downloads missing weights on first use and caches them locally. |
| `methods.association` | Choose the association engine. Only its corresponding advanced parameter group is used. |
| `methods.relative_solver` | Relative solver: lsqr maps to hypoDD ISOLV=2; svd maps to ISOLV=1. |
| `methods.magnitude` | Choose Wood-Anderson amplitude-based local magnitude or calibrated coda-duration magnitude. |
| `stages.magnitude` | Enable magnitude estimation in the workflow. |
| `stages.quality` | Enable absolute-location uncertainty and quality reporting. |
| `stages.relative` | Enable differential-time preparation and relative relocation. |
| `stages.cross_correlation` | Generate/use waveform cross-correlation differential times. Relative relocation must also be enabled; CT is prepared separately. |
| `stages.bootstrap` | Enable observation-resampling uncertainty analysis after relative relocation. |
| `download.provider/networks/channels` | FDSN provider name or URL, network codes, and channel patterns. |
| `advanced` | Advanced-stage YAML path relative to basic.yaml; null uses internal defaults. |

## Advanced settings

The table retains the supplied parameter examples. The active values for your project are in its configuration and may differ. Use `explain` to check which value is in effect for a particular run.

```bash
python -m pyquakeloc explain --parameter relocate.cross_correlation.threshold
python -m pyquakeloc explain --parameter absolute.sigma_p_s
```

### download

| Parameter | Example value | Unit or type | Description |
|---|---|---|---|
| `download.reuse_existing` | `true` | Boolean | Reuse daily files only after checking the download manifest instead of downloading them again. |
| `download.waveform_format` | `"SAC"` | format | Waveform output format; this workflow currently writes SAC. |
| `download.location_codes` | `["*",""]` | list of strings | SEED location-code patterns; '*' includes all codes and '' matches an empty code. |
| `download.chunk_days` | `1` | days | Length of a daily download chunk. The current daily workflow requires 1. |
| `download.workers` | `8` | workers | Number of concurrent station-download workers; more workers increase network and server load. |
| `download.retries` | `2` | count | Number of retries for a failed station download, excluding the initial attempt. |
| `download.minimum_station_success_fraction` | `0.8` | 0–1 | Minimum fraction of requested stations that must download successfully for the stage to pass. |
| `download.restrictions.minimum_length` | `0.9` | 0–1 | Minimum usable duration divided by the requested duration for a downloaded channel, between 0 and 1. |
| `download.restrictions.reject_channels_with_gaps` | `false` | Boolean | Reject channels containing data gaps when true; false allows gaps to be recorded and handled later. |

### pick

| Parameter | Example value | Unit or type | Description |
|---|---|---|---|
| `pick.format` | `"sac"` | format | Waveform input format for the daily picking adapter; currently sac. |
| `pick.sac_glob` | `"*.[HE]H?.sac"` | glob pattern | Filename wildcard selecting SAC traces inside each day folder; not a regular expression. |
| `pick.highpass_filter_hz` | `1.0` | Hz | High-pass corner frequency. SeisBench applies this extra filter only when apply_highpass_filter is enabled. |
| `pick.minimum_p_probability` | `0.5` | 0–1 | Minimum model P-phase probability used to accept a P pick, from 0 to 1. |
| `pick.minimum_s_probability` | `0.5` | 0–1 | Minimum model S-phase probability used to accept an S pick, from 0 to 1. |
| `pick.save_amplitude` | `true` | Boolean | Attach sampled waveform amplitude information to pick output when enabled. |
| `pick.batch_size` | `20` | batch size | Batch size for the original PhaseNet adapter; SeisBench inference uses its own batch_size setting. |
| `pick.seisbench.event_loop_heartbeat_s` | `0.05` | s | Wake-up interval for the asynchronous inference event loop; affects responsiveness, not pick acceptance. |
| `pick.seisbench.device` | `"auto"` | device | Inference device: auto selects an available supported device; cpu forces CPU; a device such as cuda:0 requires suitable hardware and PyTorch. |
| `pick.seisbench.batch_size` | `64` | batch size | Number of waveform windows per SeisBench inference batch; reduce if memory is insufficient. |
| `pick.seisbench.chunk_hours` | `6.0` | hours | Waveform duration read for each processing chunk, in hours; at most 24 for the daily workflow. |
| `pick.seisbench.overlap_seconds` | `60.0` | s | Overlap between adjacent application waveform chunks, in seconds; distinct from model-window overlap measured in samples. |
| `pick.seisbench.output_sampling_rate_hz` | `100.0` | Hz | Target waveform sample rate entering the picking adapter, in samples per second. |
| `pick.seisbench.strict` | `false` | Boolean | Require all expected components when true; otherwise SeisBench may fill missing components with zeros. |
| `pick.seisbench.flexible_horizontal_components` | `true` | Boolean | Allow compatible ZNE and Z12 horizontal-component naming when supported by the model. |
| `pick.seisbench.apply_highpass_filter` | `false` | Boolean | Apply an extra high-pass filter before SeisBench inference, in addition to model preprocessing. |
| `pick.seisbench.detection_threshold` | `null` | 0–1/null | Optional detection-probability threshold for models with a detection output; null leaves the model default. Does not replace P/S thresholds. |

### associate

| Parameter | Example value | Unit or type | Description |
|---|---|---|---|
| `associate.station_bands` | `["HH","EH"]` | list of channel bands | Two-character channel bands used to expand station metadata; match the station identifiers in picks. |
| `associate.deduplicate_physical_station_picks` | `true` | Boolean | Remove repeated same-phase picks recorded under different bands of the same physical station before association. |
| `associate.duplicate_pick_tolerance_s` | `0.3` | s | Time tolerance for considering same-station, same-phase arrivals duplicates before association. |
| `velocity_model.stages.associate/absolute/relocate` | `shared` | model option | Use the shared default, or select the 0D or 1D definition for the stage. |
| `associate.pyocto.minimum_picks` | `8` | count | Required total P and S picks per associated event. |
| `associate.pyocto.minimum_p_picks` | `3` | count | Required P picks per associated event. |
| `associate.pyocto.minimum_s_picks` | `2` | count | Required S picks per associated event. |
| `associate.pyocto.minimum_stations` | `3` | stations | Required distinct physical stations after association; multiple bands at one station count once. |
| `associate.pyocto.minimum_p_and_s_stations` | `0` | stations | Required stations contributing both P and S picks. |
| `associate.pyocto.association_cutoff_distance_km` | `100.0` | km | Maximum event-station distance considered by the association travel-time model; keep within table coverage. |
| `associate.pyocto.location_cutoff_distance_km` | `100.0` | km | Maximum event-station distance used by the location travel-time model; keep within table coverage. |
| `associate.pyocto.time_before_s` | `60.0` | s | Overlap of adjacent time slices; cover sufficiently long source-to-station S travel times. |
| `associate.pyocto.time_slicing_s` | `300.0` | s | Duration of each association time slice; overlaps are controlled separately by time_before_s. |
| `associate.pyocto.minimum_pick_score` | `0.5` | 0–1 | Minimum probability of an input pick retained before PyOcto association. |
| `associate.pyocto.travel_time_tolerance_s` | `1.0` | s | Time uncertainty allowed by the travel-time model while testing association nodes. |
| `associate.pyocto.pick_match_tolerance_s` | `1.0` | s | Allowed observed-minus-predicted arrival-time difference during pick refinement. |
| `associate.pyocto.minimum_node_size_km` | `5.0` | km | Association subdivision threshold that triggers candidate location. This is not the physical velocity-table spacing. |
| `associate.pyocto.minimum_location_node_size_km` | `0.8` | km | Location discretization size. Smaller cells cost more computation and reduce discretization, but do not guarantee accuracy. |
| `associate.pyocto.location_split_depth` | `12` | levels | Subdivision depth used in the location search, not earthquake depth. |
| `associate.pyocto.location_split_return` | `8` | levels | Number of search levels reserved for sampling; must be smaller than location_split_depth. |
| `associate.pyocto.refinement_iterations` | `8` | count | Number of alternating event-location and pick-refinement iterations. |
| `associate.pyocto.minimum_interevent_time_s` | `3.0` | s | Minimum time spacing used when separating event candidates. |
| `associate.pyocto.maximum_pick_overlap` | `4` | count | Maximum shared picks between two event solutions from overlapping time blocks. |
| `associate.pyocto.threads` | `8` | threads | Number of PyOcto computation threads. |
| `associate.pyocto.edt_pick_std_s` | `0.8` | s | Timing uncertainty scale in seconds for the exponential EDT loss enabled by this PyOcto adapter. |
| `associate.pyocto.minimum_pick_fraction` | `0.15` | 0–1 | Distance-based station-support fraction: discard picks with too little support from stations closer to the candidate event. |
| `associate.pyocto.receiver_elevation.surface_vp_km_s` | `null` | km/s/null | P velocity used for receiver-elevation correction; null inherits the surface P velocity of the shared model. |
| `associate.pyocto.receiver_elevation.surface_vs_km_s` | `null` | km/s/null | S velocity used for receiver-elevation correction; null inherits the shared model. |
| `associate.gamma.method` | `"BGMM"` | algorithm | Mixture-model association method: Bayesian Gaussian mixture BGMM or Gaussian mixture GMM. |
| `associate.gamma.minimum_picks` | `6` | count | Minimum total accepted picks per event. |
| `associate.gamma.minimum_p_picks` | `3` | count | Minimum accepted P picks per event. |
| `associate.gamma.minimum_s_picks` | `2` | count | Minimum accepted S picks per event. |
| `associate.gamma.minimum_stations` | `4` | stations | Minimum distinct physical stations supporting an output event. |
| `associate.gamma.minimum_pick_score` | `0.5` | 0–1 | Minimum input pick probability retained before GaMMA association. |
| `associate.gamma.vp_km_s` | `6.0` | km/s | Reference P speed used with the 1D GaMMA setup. When 0D is selected, the effective P speed comes from the centralized homogeneous Vp; edit that value in the velocity-model editor. |
| `associate.gamma.vs_km_s` | `3.5` | km/s | Reference S speed used with the 1D GaMMA setup. When 0D is selected, the effective S speed comes from the centralized homogeneous Vs. |
| `associate.gamma.use_dbscan` | `true` | Boolean | Split picks with DBSCAN before mixture fitting to reduce problem size. |
| `associate.gamma.dbscan_eps_s` | `6.0` | s | DBSCAN time-neighborhood scale in seconds; too small can split sequences and too large increases fit cost. |
| `associate.gamma.dbscan_min_samples` | `3` | samples | Minimum neighborhood size for a DBSCAN core sample. |
| `associate.gamma.oversample_factor` | `8` | factor | Multiplier for the initial number of mixture components; larger values can increase fitting cost. |
| `associate.gamma.initial_points` | `[1,1,1]` | three-item list | Legacy spatial-seeding counts [x, y, z] retained in the project configuration. The installed GaMMA 1.15 initialization no longer reads this setting; changing it does not alter that initializer. |
| `associate.gamma.use_amplitude` | `false` | Boolean | Include pick amplitudes in association; requires meaningful and consistently calibrated amplitude inputs. |
| `associate.gamma.max_sigma_time_s` | `1.0` | s | Maximum absolute arrival-time residual for retaining a pick after event refitting. In the installed GaMMA 1.15 adapter this maps to max_residual_time, not a covariance-matrix variance cutoff. |
| `associate.gamma.max_sigma_amplitude` | `1.0` | backend amplitude scale | Maximum absolute log10-amplitude residual for retaining a pick after event refitting when amplitude is used; maps to max_residual_amplitude in GaMMA 1.15. |
| `associate.gamma.covariance_prior` | `[5.0,2.0]` | list | Two diagonal Wishart covariance-prior scales [time_s_squared, log10_amplitude_squared] for BGMM. With amplitude disabled only the time entry is used. These are covariance-prior values, not standard deviations. |
| `associate.gamma.ncpu` | `8` | processes | Number of GaMMA worker processes. |

### absolute

Absolute location uses `hypoinverse_style`. Set the P and S standard deviations with `sigma_p_s` and `sigma_s_s`. Distance and residual weights are under `hypoinverse`.

| Parameter | Example value | Unit or type | Description |
|---|---|---|---|
| `absolute.engine` | `"hypoinverse_style"` | backend | Absolute-location method: PQL-AbsLoc, the Python location module in PyQuakeLoc. The existing internal identifier hypoinverse_style is retained for configuration compatibility. |
| `absolute.hypoinverse.vp_vs_ratio` | `null` | ratio or null | Optional constant Vp/Vs override; null uses the shared model's S-wave representation. |
| `absolute.hypoinverse.eigenvalue_cutoff` | `0.012` | threshold | Minimum retained eigenvalue scale in the hypocentral SVD update; removes poorly resolved adjustment directions. |
| `absolute.hypoinverse.damping` | `0.9` | damping | Damping control for hypocentral adjustments in the local PQL-AbsLoc solver. |
| `absolute.hypoinverse.reading_error_s` | `0.15` | s | Assumed phase-reading error used in the solver's uncertainty estimate. |
| `absolute.hypoinverse.error_coefficient` | `1.0` | coefficient | Scale applied to the residual-dependent error contribution. |
| `absolute.hypoinverse.distance_start` | `4` | iteration number | Iteration at which distance-based observation downweighting starts. |
| `absolute.hypoinverse.distance_cutoff_km` | `50.0` | km | Lower bound of the distance-weight scale. The actual scale is max(second-nearest contributing distance, this value); near/far factors set the taper limits. |
| `absolute.hypoinverse.distance_near_factor` | `1.0` | factor | Multiplier of the base distance scale where the distance taper starts. |
| `absolute.hypoinverse.distance_far_factor` | `3.0` | factor | Multiplier where the distance taper reaches zero; greater than the near factor. |
| `absolute.hypoinverse.residual_start` | `4` | iteration number | Iteration at which residual-based observation downweighting starts. |
| `absolute.hypoinverse.rms_floor_s` | `0.16` | s | Lower bound of the RMS scale used to compute residual-weight cutoffs. |
| `absolute.hypoinverse.residual_near_factor` | `1.5` | factor | Multiplier of the RMS scale where residual tapering starts. |
| `absolute.hypoinverse.residual_far_factor` | `3.0` | factor | Multiplier where residual tapering reaches zero; greater than the near factor. |
| `absolute.surface_vp_km_s` | `null` | km/s/null | P velocity for the receiver-elevation term; null inherits the shared surface model. |
| `absolute.surface_vs_km_s` | `null` | km/s/null | S velocity for the receiver-elevation term; null inherits the shared surface model. |
| `absolute.workers` | `4` | processes | Number of parallel event-location worker processes. |
| `absolute.primary_solution` | `"joint"` | solution type | Select the exported primary solution; joint uses the jointly fitted P/S solution. |
| `absolute.sigma_p_s` | `0.1` | s | Assumed P-pick standard deviation for observation weighting; smaller values increase relative weight. |
| `absolute.sigma_s_s` | `0.25` | s | Assumed S-pick standard deviation for observation weighting. |
| `absolute.s_downweight_factor` | `1.5` | factor | Multiplier of S standard deviation for the P/S downweighted comparison solution; larger values reduce S influence there. |
| `absolute.trial_depths_km` | `[]` | list in km | Explicit starting depths in km; [] supplies no manual depth list. Adaptive multistart settings remain separate. |
| `absolute.horizontal_offsets_km` | `[0.0]` | list in km | Horizontal trial offsets around the initial location, in km. |
| `absolute.max_iterations` | `20` | count | Maximum location iterations per starting solution. |
| `absolute.multistart.mode` | `"adaptive"` | mode | Choose how additional starting locations are constructed; adaptive adds trials for flagged difficult events. |
| `absolute.multistart.depth_quantiles` | `[0.1,0.3,0.5,0.7,0.9]` | list of quantiles | Fractions of the allowed depth interval used for trial starting depths; each lies between 0 and 1. |
| `absolute.multistart.horizontal_d2_factors` | `[0.15]` | list of factors | Multipliers of the second-nearest-station distance for adaptive horizontal trial offsets. |
| `absolute.multistart.maximum_horizontal_offset_km` | `3.0` | km | Upper limit of an adaptive horizontal trial offset. |
| `absolute.multistart.trigger_gap_deg` | `120.0` | ° | Azimuthal gap at or above which the initial solution is flagged for additional starting trials. |
| `absolute.multistart.trigger_condition` | `1000.0` | condition number | Condition-number threshold that flags a poorly resolved initial solution for additional trials. |
| `absolute.multistart.trigger_shift_km` | `3.0` | km | Location-shift threshold used to flag the initial solution for additional trials. |
| `absolute.multistart.trigger_rms_s` | `0.3` | s | Arrival-time RMS threshold used to flag the initial solution for additional trials. |
| `absolute.uncertainty.station_jackknife` | `"auto"` | mode | Control leave-one-station-out location tests; auto runs them according to station coverage and quality triggers. |
| `absolute.uncertainty.jackknife_minimum_stations` | `8` | stations | Minimum number of contributing stations for station-jackknife tests. |
| `absolute.uncertainty.jackknife_maximum_runs` | `12` | count | Maximum leave-one-station-out location runs per event. |
| `absolute.uncertainty.velocity_scale_factors` | `[0.97,1.03]` | list of fractions | Multipliers of physical velocities used for sensitivity tests; these do not overwrite the shared model. |
| `absolute.uncertainty.velocity_trigger_horizontal_km` | `1.0` | km | Horizontal uncertainty threshold that triggers velocity-sensitivity tests. |
| `absolute.uncertainty.velocity_trigger_depth_km` | `3.0` | km | Depth uncertainty threshold that triggers velocity-sensitivity tests. |
| `absolute.station_delays.minimum_events` | `0` | events | Minimum calibration-event count required to accept a station correction. |
| `absolute.station_delays.maximum_mad_s` | `null` | s/null | Largest accepted correction MAD in seconds; null disables this screening cutoff. |

### magnitude

| Parameter | Example value | Unit or type | Description |
|---|---|---|---|
| `magnitude.md.coefficients` | `null` | mapping or null | Regional calibration for Md = a + b*log10(duration_s) + linear*duration_s + distance*distance_km + depth*depth_km, plus any station/component corrections. All five coefficients must be finite numbers. null is valid only while duration magnitude is not selected. Duration is in seconds and distance/depth in km. |
| `magnitude.md.channels` | `["EHZ","HHZ"]` | list of channels | Channel codes eligible for coda-duration measurements. |
| `magnitude.md.filter_hz` | `[1.0,10.0]` | two values in Hz | Band-pass corner frequencies [low, high] in Hz for duration measurements. |
| `magnitude.md.filter_padding_s` | `15.0` | s | Extra waveform padding for filtering, removed from the measurement interval. |
| `magnitude.md.termination_mode` | `"noise_relative"` | mode | Choose noise-relative or fixed-velocity threshold for determining coda termination. |
| `magnitude.md.noise_multiplier` | `3.0` | factor | Coda termination threshold relative to the measured noise level, active in noise_relative mode. |
| `magnitude.md.fixed_rms_velocity_m_s` | `null` | m/s/null | Absolute RMS velocity threshold for fixed-threshold coda termination; not used in noise_relative mode. |
| `magnitude.md.noise_window_s` | `20.0` | s | Length of the background-noise window used for duration estimation. |
| `magnitude.md.noise_gap_s` | `5.0` | s | Separation of the noise window from the phase arrival. |
| `magnitude.md.rms_window_s` | `1.0` | s | Width of the sliding RMS window used to detect coda termination. |
| `magnitude.md.hold_s` | `5.0` | s | Required continuous below-threshold duration before declaring coda termination. |
| `magnitude.md.minimum_duration_s` | `10.0` | s | Minimum accepted coda duration. |
| `magnitude.md.maximum_duration_s` | `300.0` | s | Maximum coda search/acceptance duration. |
| `magnitude.md.after_s_s` | `5.0` | s | Delay after the S arrival before searching for coda termination. |
| `magnitude.md.overlap_guard_s` | `2.0` | s | Safety interval before the next event to avoid measuring overlapping coda. |
| `magnitude.md.minimum_snr` | `5.0` | amplitude ratio | Minimum signal-to-noise ratio required for a valid duration measurement. |
| `magnitude.relocated_only` | `false` | Boolean | Limit magnitude estimation to events retained in the relative catalog when enabled. |
| `magnitude.workers` | `2` | processes | Number of parallel magnitude worker processes. |
| `magnitude.remove_instrument_response` | `true` | Boolean | Convert waveform counts to physical units using the matching instrument response. |
| `magnitude.simulate_wood_anderson` | `true` | Boolean | Simulate the Wood-Anderson response before measuring local-magnitude amplitude. |
| `magnitude.wood_anderson_gain` | `2080` | multiplier | Gain used by the simulated Wood-Anderson response; keep consistent with the amplitude calibration. |
| `magnitude.attenuation_relation` | `"bakun_joyner_1984"` | relation name | Regional distance-attenuation relation used to convert amplitude to local magnitude; select a supported regional calibration. |
| `magnitude.waveform_layout` | `"daily_sac"` | layout | Waveform directory layout expected by the magnitude adapter; currently daily_sac. |
| `magnitude.horizontal_component_pairs` | `[["E","N"],["2","1"]]` | list of component pairs | Alternative pairs of horizontal component suffixes. Each pair requires two simultaneous matching traces. |
| `magnitude.horizontal_amplitude_method` | `"mean"` | mode | Combine horizontal Wood-Anderson amplitudes: mean averages the two half peak-to-peak component amplitudes; max takes the larger; vector takes the maximum vector amplitude. |
| `magnitude.response_minimum_station_coverage` | `0.8` | 0–1 | Minimum fraction of required stations with valid matching response metadata. |
| `magnitude.signal_window_s` | `3.0` | s | Duration of the signal-amplitude measurement window. |
| `magnitude.signal_start_before_s` | `0.5` | s | How far the signal-amplitude window begins before the selected phase arrival. |
| `magnitude.noise_window_s` | `3.0` | s | Duration of the pre-arrival noise window used for SNR. |
| `magnitude.noise_gap_s` | `0.5` | s | Gap between the beginning of the signal window and the end of the preceding noise window, in seconds. |
| `magnitude.minimum_snr` | `3.0` | amplitude ratio | Minimum signal-to-noise ratio for accepting a station amplitude. |
| `magnitude.minimum_distance_km` | `1.0` | km | Minimum source-station distance for magnitude estimation. |
| `magnitude.maximum_distance_km` | `150.0` | km | Maximum source-station distance for magnitude estimation. |
| `magnitude.minimum_stations` | `2` | stations | Minimum accepted station magnitudes needed to report an event magnitude. |
| `magnitude.station_outlier_mad_multiplier` | `3.5` | factor | MAD-based cutoff for rejecting outlying station magnitudes before event aggregation. |
| `magnitude.allow_p_pick_fallback` | `true` | Boolean | Allow fallback timing when an appropriate S pick is missing, using the available P pick and velocity estimates. |
| `magnitude.fallback_vp_km_s` | `6.0` | km/s | P speed used for fallback phase-window timing; not a replacement for the location velocity model. |
| `magnitude.fallback_vs_km_s` | `3.5` | km/s | S speed used for fallback phase-window timing; positive and below fallback Vp. |
| `magnitude.response_output` | `"VEL"` | physical quantity | Physical units after response removal: DISP is m, VEL is m/s and ACC is m/s^2. Magnitude preprocessing must match the intended calibration. |
| `magnitude.response_water_level` | `60.0` | dB | Water-level stabilization of inverse response amplitude, in dB. Not a waveform amplitude or probability threshold. |
| `magnitude.response_prefilter_hz` | `[0.05,0.1,10.0,15.0]` | four values in Hz | Four response-removal taper corners [f1, f2, f3, f4] in Hz; strictly increasing and below Nyquist. |

### absolute_uncertainty

| Parameter | Example value | Unit or type | Description |
|---|---|---|---|
| `absolute_uncertainty.jackknife_sigma_multiplier` | `1.95996398454` | factor | Multiplier converting the jackknife spread to the reported interval scale; 1.95996 corresponds to a normal 95% scale, not guaranteed actual coverage. |
| `absolute_uncertainty.quality_grades.rms_s` | `[0.15,0.3,0.5]` | three values in s | Three increasing RMS cutoffs for quality grades A, B and C; worse values fall in D. |
| `absolute_uncertainty.quality_grades.horizontal_km` | `[1.0,2.5,5.0]` | three values in km | Three increasing horizontal-uncertainty cutoffs for grades A, B and C. |
| `absolute_uncertainty.quality_grades.depth_km` | `[2.0,5.0,10.0]` | three values in km | Three increasing depth-uncertainty cutoffs for grades A, B and C. |
| `absolute_uncertainty.quality_grades.gap_deg` | `[120.0,180.0,270.0]` | three angles in degrees | Three increasing azimuthal-gap cutoffs for grades A, B and C. |
| `absolute_uncertainty.quality_grades.minimum_observations` | `[12,8,4]` | three observation counts | Three decreasing minimum observation counts for grades A, B and C; unlike error cutoffs, larger counts are better. |

### relocate

| Parameter | Example value | Unit or type | Description |
|---|---|---|---|
| `relocate.method` | `"hypodd"` | method | Relative-location workflow; this release uses hypodd. |
| `relocate.recover_origin_times` | `false` | Boolean | Legacy compatibility setting; current relative output already includes corrected origin times. |
| `relocate.maximum_pairing_allocation_gb` | `8.0` | GiB | Budget for the adapted ph2dt arrays plus 512 MiB of overhead. This estimate excludes the relocation solver and does not measure peak memory. |
| `relocate.cross_correlation.p_channels` | `["HHZ","EHZ"]` | list of channels | Ordered channel codes eligible for P-wave correlation windows. |
| `relocate.cross_correlation.s_channels` | `["HHN","HHE","EHN","EHE"]` | list of channels | Ordered channel codes eligible for S-wave correlation windows. |
| `relocate.cross_correlation.do_filter` | `true` | Boolean | Apply the configured band-pass filter before waveform correlation. |
| `relocate.cross_correlation.bandpass` | `[1.0,10.0,4,true]` | four mixed values | Band-pass settings [low_Hz, high_Hz, filter_order, zero_phase]. Frequencies must lie below Nyquist; order is a positive integer and zero_phase is Boolean. |
| `relocate.cross_correlation.do_resample` | `true` | Boolean | Resample waveform segments to a common sampling rate before correlation. |
| `relocate.cross_correlation.resample_fs` | `100.0` | Hz | Sampling rate after resampling, in Hz; filter corners must remain below half this rate. |
| `relocate.cross_correlation.corr_method` | `"sliding_window"` | method | Correlation algorithm used to measure differential arrival times between waveform pairs. |
| `relocate.cross_correlation.use_gpu` | `false` | Boolean | Enable GPU correlation when supported; requires a compatible device and dependencies. |
| `relocate.cross_correlation.gpu_device` | `0` | index | Zero-based GPU device index used when GPU correlation is enabled. |
| `relocate.cross_correlation.gpu_batch` | `4096` | batch size | Number of correlation items per GPU batch; reduce if device memory is insufficient. |
| `relocate.cross_correlation.io_batch` | `4000` | count | Number of event-pair work items processed per I/O batch; affects memory and throughput. |
| `relocate.cross_correlation.day_cache_mb` | `512` | MB | In-memory daily waveform cache limit, in MiB. |
| `relocate.cross_correlation.p_window_s.pre` | `0.1` | s | P-wave template duration before its picked arrival. |
| `relocate.cross_correlation.p_window_s.post` | `0.6` | s | P-wave template duration after its picked arrival. |
| `relocate.cross_correlation.p_window_s.search` | `0.3` | s | Allowed time-lag search around the P-phase differential-time prediction. |
| `relocate.cross_correlation.s_window_s.pre` | `0.2` | s | S-wave template duration before its picked arrival. |
| `relocate.cross_correlation.s_window_s.post` | `1.0` | s | S-wave template duration after its picked arrival. |
| `relocate.cross_correlation.s_window_s.search` | `0.4` | s | Allowed time-lag search around the S-phase differential-time prediction. |
| `relocate.cross_correlation.threshold` | `0.75` | 0–1 | Minimum raw normalized correlation coefficient for accepting a measurement. Stored differential-time weights may differ after weighting. |
| `relocate.cross_correlation.snr_enabled` | `true` | Boolean | Apply signal-to-noise screening before accepting waveform-pair measurements. |
| `relocate.cross_correlation.snr_threshold` | `3.0` | RMS ratio | Minimum waveform signal-to-noise ratio for correlation input. |
| `relocate.cross_correlation.snr_noise_window_s` | `[-1.5,-0.5]` | s relative to arrival | Noise interval [start, end] relative to the phase arrival; negative offsets precede the pick. |
| `relocate.cross_correlation.snr_signal_window_s.P` | `[0.0,0.6]` | s relative to arrival | P-wave signal interval [start, end] relative to the P arrival. |
| `relocate.cross_correlation.snr_signal_window_s.S` | `[0.0,1.0]` | s relative to arrival | S-wave signal interval [start, end] relative to the S arrival. |
| `relocate.cross_correlation.p_threshold` | `null` | 0–1/null | P-specific correlation threshold; null inherits threshold. |
| `relocate.cross_correlation.s_threshold` | `null` | 0–1/null | S-specific correlation threshold; null inherits threshold. |
| `relocate.cross_correlation.max_correction_s.p` | `0.3` | s | Largest accepted P differential-time correction relative to the pick-based lag. |
| `relocate.cross_correlation.max_correction_s.s` | `0.4` | s | Largest accepted S differential-time correction relative to the pick-based lag. |
| `relocate.cross_correlation.peak_edge_margin_s` | `0.05` | s | Reject peaks too close to the time-lag search boundary by this margin. |
| `relocate.cross_correlation.peak_exclusion_s` | `0.12` | s | Excluded time interval around the best peak when searching for a competing peak. |
| `relocate.cross_correlation.minimum_peak_margin` | `0.05` | correlation difference | Minimum difference between the best correlation peak and a competing peak; rejects ambiguous lag measurements. |
| `relocate.cross_correlation.minimum_observations_per_pair` | `4` | count | Minimum retained differential-time observations for an event pair. |
| `relocate.cross_correlation.minimum_stations_per_pair` | `3` | stations | Minimum distinct physical stations contributing valid observations to an event pair. |
| `relocate.cross_correlation.minimum_p_observations_per_pair` | `0` | count | Minimum retained P differential-time observations for an event pair; zero disables this extra minimum. |
| `relocate.cross_correlation.minimum_s_observations_per_pair` | `0` | count | Minimum retained S differential-time observations for an event pair; zero disables this extra minimum. |
| `relocate.cross_correlation.maximum_pair_lag_mad_s` | `0.15` | s | Maximum MAD of the accepted pair's lag corrections; screens inconsistent measurements. |
| `relocate.cross_correlation.maximum_magnitude_difference` | `1.5` | magnitude units | Maximum event magnitude difference allowed for a waveform pair when magnitudes are available. |
| `relocate.cross_correlation.require_pair_magnitudes` | `false` | Boolean | Reject a pair if its magnitudes are unavailable, rather than skipping the magnitude-difference test. |
| `relocate.hypodd.ph2dt` | Native seven-column parameter row | multiline text | Enter MINWGHT, MAXDIST, MAXSEP, MAXNGH, MINLNK, MINOBS, and MAXOBS in this order. |
| `relocate.hypodd.control` | Native controls and iteration weight table | multiline text | Enter the native control lines and all iteration weight rows. The solver uses ISOLV, NSET, and DAMP directly. |

### bootstrap

| Parameter | Example value | Unit or type | Description |
|---|---|---|---|
| `bootstrap.method` | `"hypodd_resampling"` | method | Uncertainty approach: rerun the existing relative-location network with resampled observations. |
| `bootstrap.samples` | `3` | count | Number of resampling trials. At least 3 are required by this release; larger ensembles give more stable uncertainty estimates at greater cost. |
| `bootstrap.seed` | `42` | integer | Integer random seed used for repeatable resampling. |
| `bootstrap.iteration_timeout_s` | `600` | s | Per-trial limit in seconds. A positive integer sets a finite limit. Inf permits each trial to finish without a time limit. |
| `bootstrap.minimum_success_fraction` | `0.8` | 0–1 | Minimum successful trials divided by all requested trials. Failed and timed-out trials count toward the requested total. |
| `bootstrap.minimum_event_fraction` | `0.8` | 0–1 | For each event, the minimum fraction of all requested trials that returned a valid solution for that event. At least three valid trials are also required. |

### runtime

| Parameter | Example value | Unit or type | Description |
|---|---|---|---|
| `runtime.seisbench_environment` | `""` | environment name | Optional Conda environment name for picking; empty text uses the active workflow Python environment. |


## Native ph2dt and hypoDD parameters

In `config/advanced.yaml`, use a YAML literal block under `relocate.hypodd` for each native input. Lines starting with `*` are comments. Separate values with spaces and keep the native column order.

```yaml
relocate:
  hypodd:
    ph2dt: |
      * MINWGHT MAXDIST MAXSEP MAXNGH MINLNK MINOBS MAXOBS
      0 200 10 30 8 8 50
    control: |
      * IDAT IPHA DIST
      3 3 200
      * OBSCC OBSCT
      4 0
      * ISTART ISOLV NSET
      2 2 5
      * NITER WTCCP WTCCS WRCC WDCC WTCTP WTCTS WRCT WDCT DAMP
      4 0.01 0.01 -9 -9 1 0.5 6 20 100
      4 0.15 0.05 0.8 10 1 0.5 3 15 100
      4 0.25 0.1 0.5 8 1 0.4 2 12 90
      4 0.35 0.15 0.3 6 0.9 0.3 1 10 90
      4 0.35 0.15 0.15 5 0.8 0.3 0.5 8 80
      * CID
      0
      * ID
```

In order, the seven ph2dt columns are the minimum observation weight, maximum station distance from the pair center (km), maximum event separation (km), maximum neighbors per event, minimum links to count as a neighbor, minimum observations per event pair, and maximum observations written per pair. The adapter supplies the unused station-pair extension value of 2.0 for the Python reader.

| hypoDD parameter | Meaning |
|---|---|
| IDAT | 1 for CC, 2 for CT, and 3 for CC and CT. Enable cross-correlation to use 1 or 3. |
| IPHA | 1 for P, 2 for S, and 3 for both. |
| DIST | Maximum station distance from the cluster center in km. |
| OBSCC / OBSCT | Minimum observations per pair for clustering by CC or CT. Zero disables that clustering condition. |
| ISTART | 1 for a single starting location, or 2 for catalog starting locations. |
| ISOLV | 1 for SVD or 2 for LSQR. |
| NSET | Number of weight rows. Match the number of rows provided. |
| NITER | Number of iterations for the current weight set. The example has five sets of four iterations. |
| WTCCP / WTCCS | P and S weights for CC observations. |
| WRCC / WDCC | CC residual limit in seconds and pair separation limit in km. |
| WTCTP / WTCTS | P and S weights for CT observations. |
| WRCT / WDCT | CT residual limit in seconds and pair separation limit in km. |
| DAMP | Damping used for this weight set. |
| CID | Zero for all clusters or a positive integer for a single cluster. |
| ID | Optional event IDs. Leave empty to use all input events. |

Explicit control text determines IDAT and ISOLV. With no explicit control, the program uses the basic settings to generate it. Update NSET whenever you change the number of weight sets. The workflow writes the input and output paths and derives NLAY, RATIO, TOP, and VEL from the selected velocity model.

The CC threshold applies to the raw correlation coefficient. For example, a raw coefficient of 0.75 has a squared weight of 0.5625 in the output weight column when squared weighting is used.

## Records and GaMMA output

`resolved_config.yaml` and `parameter_sources.json` record the effective internal settings and generated paths. Use the corresponding files from the selected stage version when reproducing a parameter experiment.

| GaMMA parameter | Example | Purpose |
|---|---|---|
| `associate.gamma.output_deduplication.enabled` | `true` | Resolve duplicate P or S picks per event and physical station. |
| `associate.gamma.output_deduplication.tolerance_s` | `0.3` | Maximum arrival-time span within a near-duplicate group, in seconds. |
| `associate.gamma.output_deduplication.conflict_policy` | `best_residual` | Choose the smallest absolute residual across separate groups. `reject_group` drops a conflict. |
| `associate.gamma.output_deduplication.refit` | `true` | Refit each event using the selected picks. |
| `associate.gamma.min_station_support` | `0.3` | Apply the GaMMA 1.15 neighboring-station support filter. Zero disables it. |

The postprocessor retains candidate picks through association. It ranks near-duplicates by GaMMA score, phase score, and finally pick index. `gamma_score` is a mixture-model density. See [GaMMA association](gamma_upgrade.md) for audit files and details.

The GUI displays **PQL-AbsLoc** for the absolute-location stage. Configuration keys remain `absolute.engine: hypoinverse_style` and `absolute.hypoinverse`.
