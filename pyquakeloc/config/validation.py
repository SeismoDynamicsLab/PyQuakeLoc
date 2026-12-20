"""Validate configuration values, supported combinations and input paths."""
from __future__ import annotations
import json
import shutil
import struct
from pathlib import Path
from typing import Any
from .common import ConfigError, CONFIG_DIR, STAGE_DIR, SCHEMA_FILE, read_yaml, deep_merge, _parse_time

def semantic_errors(config: dict[str, Any]) -> list[str]:
    errors = []
    from pyquakeloc.versions import named_differentials, safe_name
    for section in ('inputs', 'outputs'):
        for stage, name in config.get('versions', {}).get(section, {}).items():
            try:
                safe_name(name)
                if (stage in ('ct', 'cc') and named_differentials(config)
                        and name.lower() in ('auto', 'latest', 'base')):
                    raise ValueError('Choose a concrete version such as v1 or v2.')
            except ValueError as exc:
                errors.append(f'versions.{section}.{stage}: {exc}')
    if config['associate'].get('station_delays_file') and config['associate']['engine'] != 'gamma' and (
            config['associate']['engine'] != 'pyocto' or
            config['associate'].get('station_source') != 'sac'):
        errors.append('associate.station_delays_file currently requires engine=pyocto and station_source=sac')
    region = config["region"]
    center = region["center"]
    lat, lon = center["latitude"], center["longitude"]
    if lat is None or not -90 < lat < 90:
        errors.append("region.center.latitude must be strictly between -90 and 90")
    if lon is None or not -180 <= lon <= 180:
        errors.append("region.center.longitude must be between -180 and 180")
    if not region.get("search_radius_km") or region["search_radius_km"] <= 0:
        errors.append("region.search_radius_km must be positive")
    try:
        start = _parse_time(region["start_time"], "region.start_time")
        end = _parse_time(region["end_time"], "region.end_time")
        if end <= start:
            errors.append("region.end_time must be later than region.start_time")
        for name, value in (("start_time", start), ("end_time", end)):
            if value.utcoffset() is None or value.utcoffset().total_seconds() != 0:
                errors.append(f"region.{name} must include a UTC offset")
            if any((value.hour, value.minute, value.second, value.microsecond)):
                errors.append(f"region.{name} must be at UTC midnight for daily processing")
    except ConfigError as exc:
        errors.append(str(exc))

    model = config["velocity_model"]
    for key in ("surface_vp_km_s", "surface_vs_km_s", "vp_vs_ratio"):
        if model.get(key) is None or model[key] <= 0:
            errors.append(f"velocity_model.{key} must be positive")
    if model.get("surface_vp_km_s") and model.get("surface_vs_km_s"):
        if model["surface_vp_km_s"] <= model["surface_vs_km_s"]:
            errors.append("surface P velocity must exceed surface S velocity")

    associate = config["associate"]
    pyocto = associate.get("pyocto", {})
    if associate.get("engine") not in {"pyocto", "gamma"}:
        errors.append("associate.engine must be pyocto or gamma")
    gamma = associate.get("gamma", {})
    if associate.get("duplicate_pick_tolerance_s", -1) < 0:
        errors.append("associate.duplicate_pick_tolerance_s must be nonnegative")
    for name, parameters in (("pyocto", pyocto), ("gamma", gamma)):
        if name != associate.get("engine") or not associate.get("enabled"):
            continue
        depth_range = parameters.get("depth_range_km", [])
        if (len(depth_range) != 2 or depth_range[0] < 0
                or depth_range[0] >= depth_range[1]):
            errors.append(
                f"associate.{name}.depth_range_km must contain increasing nonnegative limits")
        for key in ("minimum_picks", "minimum_p_picks", "minimum_s_picks", "minimum_stations"):
            if parameters.get(key, 0) < 1:
                errors.append(f"associate.{name}.{key} must be positive")
        score = parameters.get("minimum_pick_score", -1)
        if not 0 <= score <= 1:
            errors.append(f"associate.{name}.minimum_pick_score must be between 0 and 1")
    if associate.get('enabled') and associate.get('engine') == 'pyocto':
        if pyocto.get("minimum_p_and_s_stations", -1) < 0:
            errors.append("associate.pyocto.minimum_p_and_s_stations must be nonnegative")
        for key in ("association_cutoff_distance_km", "location_cutoff_distance_km",
                    "time_before_s", "time_slicing_s", "travel_time_tolerance_s",
                    "pick_match_tolerance_s", "minimum_node_size_km",
                    "minimum_location_node_size_km"):
            if pyocto.get(key, 0) <= 0:
                errors.append(f"associate.pyocto.{key} must be positive")
        if pyocto.get("location_split_depth", 0) <= pyocto.get("location_split_return", 0):
            errors.append("associate.pyocto.location_split_depth must exceed location_split_return")
        if pyocto.get("time_slicing_s", 0) <= pyocto.get("time_before_s", 0):
            errors.append("associate.pyocto.time_slicing_s must exceed time_before_s")
    if associate.get('enabled') and associate.get('engine') == 'gamma':
        if gamma.get("method") not in {"BGMM", "GMM"}:
            errors.append("associate.gamma.method must be BGMM or GMM")
        if gamma.get("velocity_model") not in {"homogeneous", "eikonal"}:
            errors.append("associate.gamma.velocity_model must be homogeneous or eikonal")
        if gamma.get("vp_km_s", 0) <= gamma.get("vs_km_s", 0) or gamma.get("vs_km_s", 0) <= 0:
            errors.append("associate.gamma requires vp_km_s > vs_km_s > 0")
        if gamma.get("dbscan_eps_s", 0) <= 0 or gamma.get("dbscan_min_samples", 0) < 1:
            errors.append("associate.gamma DBSCAN parameters must be positive")
        if gamma.get("oversample_factor", 0) < 1 or gamma.get("ncpu", 0) < 1:
            errors.append("associate.gamma oversample_factor and ncpu must be positive")
        if len(gamma.get("initial_points", [])) != 3:
            errors.append("associate.gamma.initial_points must contain three values")
        if len(gamma.get("covariance_prior", [])) != 2:
            errors.append("associate.gamma.covariance_prior must contain two values")
        eikonal = gamma.get("eikonal", {})
        layer_lengths = [len(eikonal.get(key, [])) for key in ("z_km", "p_km_s", "s_km_s")]
        if not layer_lengths[0] or len(set(layer_lengths)) != 1:
            errors.append("associate.gamma.eikonal z/p/s arrays must have the same nonzero length")
        if eikonal.get("grid_spacing_km", 0) <= 0:
            errors.append("associate.gamma.eikonal.grid_spacing_km must be positive")
        if gamma.get("velocity_model") == "eikonal" and len(set(layer_lengths)) == 1:
            depths = eikonal.get("z_km", [])
            vp = eikonal.get("p_km_s", [])
            vs = eikonal.get("s_km_s", [])
            if depths[0] != 0 or any(a >= b for a, b in zip(depths, depths[1:])):
                errors.append("associate.gamma.eikonal.z_km must start at 0 and increase")
            if any(s <= 0 or p <= s for p, s in zip(vp, vs)):
                errors.append("associate.gamma.eikonal requires Vp > Vs > 0 at every depth")
            if depths[-1] < gamma.get("depth_range_km", [0, 0])[1]:
                errors.append("associate.gamma.eikonal depth nodes must cover depth_range_km")
    elevation = pyocto.get("receiver_elevation", {})
    elevation_vp = elevation.get("surface_vp_km_s") or model.get("surface_vp_km_s")
    elevation_vs = elevation.get("surface_vs_km_s") or model.get("surface_vs_km_s")
    if associate.get('enabled') and associate.get('engine') == 'pyocto' and (not elevation_vp or not elevation_vs or elevation_vp <= elevation_vs or elevation_vs <= 0):
        errors.append("association elevation correction requires surface Vp > Vs > 0")

    absolute = config["absolute"]
    if "datum_shift_km" in model or "datum_shift_km" in absolute:
        errors.append("datum_shift_km is no longer supported; use physical sea-level models")
    if absolute.get("workers", 0) < 1:
        errors.append("absolute.workers must be positive")
    absolute_surface_vp = absolute.get("surface_vp_km_s")
    absolute_surface_vs = absolute.get("surface_vs_km_s")
    if ((absolute_surface_vp is None) != (absolute_surface_vs is None)):
        errors.append("absolute surface P and S velocities must be provided together")
    if absolute_surface_vp is not None:
        if absolute_surface_vp <= absolute_surface_vs or absolute_surface_vs <= 0:
            errors.append("absolute surface P velocity must exceed positive S velocity")
    if absolute.get("engine", "hypoinverse_style") != "hypoinverse_style":
        errors.append("absolute.engine must be hypoinverse_style; current has been removed")
    hi = absolute.get("hypoinverse", {})
    if hi and absolute.get('enabled') and absolute.get('engine') == 'hypoinverse_style':
        if hi.get("layer_model_file") and hi.get("gradient_table_file"):
            errors.append("Choose either homogeneous layers or a gradient CRT table")
        if hi.get("eigenvalue_cutoff", .012) <= 0 or hi.get("damping", .9) <= 0:
            errors.append("HYPOINVERSE eigenvalue cutoff and damping must be positive")
        if hi.get("reading_error_s", .15) < 0 or hi.get("error_coefficient", 1.) < 0:
            errors.append("HYPOINVERSE error parameters cannot be negative")
        if hi.get("vp_vs_ratio", 1.78) <= 1:
            errors.append("HYPOINVERSE vp_vs_ratio must exceed 1")
        for part in ("distance", "residual"):
            if not 0 <= hi[part + "_near_factor"] < hi[part + "_far_factor"]:
                errors.append("Invalid hypoinverse " + part + " taper")
            if not 1 <= hi[part + "_start"] <= absolute["max_iterations"]:
                errors.append("hypoinverse activation must lie within max_iterations")
        if hi["rms_floor_s"] <= 0 or hi["distance_cutoff_km"] <= 0:
            errors.append("hypoinverse RMS and distance floors must be positive")
    if (len(absolute["depth_range_km"]) != 2
            or absolute["depth_range_km"][0] >= absolute["depth_range_km"][1]):
        errors.append("absolute.depth_range_km must contain increasing minimum and maximum depths")
    if any(depth < 0 for depth in absolute["trial_depths_km"]):
        errors.append("absolute.trial_depths_km cannot contain negative depths")
    if absolute["station_delays"]["minimum_events"] < 0:
        errors.append("absolute.station_delays.minimum_events cannot be negative")
    if absolute["max_iterations"] < 1:
        errors.append("absolute.max_iterations must be positive")
    multistart = absolute["multistart"]
    if multistart["mode"] not in {"fixed", "adaptive"}:
        errors.append("absolute.multistart.mode must be fixed or adaptive")
    if any(not 0 < value < 1 for value in multistart["depth_quantiles"]):
        errors.append("absolute.multistart.depth_quantiles must lie between 0 and 1")
    uncertainty = absolute["uncertainty"]
    if uncertainty["station_jackknife"] not in {"off", "auto", "always"}:
        errors.append("absolute.uncertainty.station_jackknife must be off, auto, or always")
    if (uncertainty["jackknife_minimum_stations"] < 5
            or uncertainty["jackknife_maximum_runs"] < 3):
        errors.append("absolute jackknife station/run limits are too small")
    if any(value <= 0 for value in uncertainty["velocity_scale_factors"]):
        errors.append("absolute.uncertainty.velocity_scale_factors must be positive")
    if (uncertainty["velocity_trigger_horizontal_km"] < 0
            or uncertainty["velocity_trigger_depth_km"] < 0):
        errors.append("absolute uncertainty velocity triggers cannot be negative")
    if config["bootstrap"]["samples"] < 3:
        errors.append("bootstrap.samples must be at least 3")
    relocate = config["relocate"]
    if relocate.get("maximum_pairing_allocation_gb", 8.0) <= 0:
        errors.append("relocate.maximum_pairing_allocation_gb must be positive")
    from .weighting import parse_ph2dt, parse_hypodd
    try:
        parse_ph2dt(relocate['hypodd']['ph2dt'])
        controls = parse_hypodd(relocate['hypodd']['control'])
        if controls['IDAT'] in (1, 3) and not relocate['cross_correlation']['enabled']:
            errors.append('hypoDD IDAT=1/3 requires stages.cross_correlation=true')
    except (ConfigError, KeyError, TypeError, ValueError) as exc:
        errors.append(str(exc))
    correlation = relocate.get("cross_correlation", {})
    for phase in ("p_window_s", "s_window_s"):
        window = correlation.get(phase, {})
        if any(window.get(key, 0) <= 0 for key in ("pre", "post", "search")):
            errors.append(f"relocate.cross_correlation.{phase} values must be positive")
    for key in ("threshold", "p_threshold", "s_threshold"):
        value = correlation.get(key)
        if value is not None and not 0 <= value <= 1:
            errors.append(f"relocate.cross_correlation.{key} must lie in [0, 1]")
    for key in ('p_channels', 's_channels'):
        channels = correlation.get(key, [])
        if not channels or any(not isinstance(c, str) or len(c) != 3 or
                               not c.isalnum() for c in channels):
            errors.append(f'relocate.cross_correlation.{key} must contain explicit three-character channel codes')
    band = correlation.get('bandpass', [])
    if (len(band) != 4 or isinstance(band[2], bool) or not isinstance(band[2], int)
            or band[2] < 1 or not isinstance(band[3], bool)
            or not 0 < band[0] < band[1]):
        errors.append('CC bandpass must be [positive fmin, larger fmax, integer corners, boolean zerophase]')
    fs = correlation.get('resample_fs', 0)
    if fs <= 0 or (correlation.get('do_filter') and correlation.get('do_resample')
                   and band[1] >= fs/2):
        errors.append('CC resample rate must be positive and exceed twice the filter high frequency')
    for key in ('gpu_batch', 'io_batch', 'day_cache_mb'):
        if correlation.get(key, 0) <= 0:
            errors.append(f'relocate.cross_correlation.{key} must be positive')
    if correlation.get('corr_method') not in ('sliding_window',):
        errors.append('Only the validated CC corr_method=sliding_window is supported')
    implemented_attenuation = ("hutton_boore_1987", "bakun_joyner_1984")
    if config["magnitude"]["attenuation_relation"] not in implemented_attenuation:
        errors.append(
            "magnitude.attenuation_relation must be one of "
            f"{', '.join(implemented_attenuation)}")
    horizontal_methods = ("mean", "max", "vector")
    if config["magnitude"].get("horizontal_amplitude_method", "mean") not in horizontal_methods:
        errors.append(
            f"magnitude.horizontal_amplitude_method must be one of {', '.join(horizontal_methods)}")
    if config["magnitude"].get("wood_anderson_gain", 1) <= 0:
        errors.append("magnitude.wood_anderson_gain must be positive")
    if config["magnitude"]["method"] not in ("local_magnitude", "duration_magnitude"):
        errors.append("magnitude.method must be local_magnitude or duration_magnitude")
    if config["magnitude"]["method"] == "duration_magnitude":
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "pyquakeloc_md_validation", CONFIG_DIR.parent / "engines/6_magnitude/md_config.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        try:
            module.validate_config(config["magnitude"])
        except ValueError as exc:
            errors.append(str(exc))
    if not config["magnitude"]["remove_instrument_response"]:
        errors.append("The magnitude implementation requires remove_instrument_response=true")
    if config["magnitude"]["method"] == "local_magnitude" and not config["magnitude"]["simulate_wood_anderson"]:
        errors.append("The magnitude implementation requires simulate_wood_anderson=true")
    magnitude = config["magnitude"]
    if magnitude.get('enabled') and not magnitude.get('response_file') and not magnitude.get('response_download', {}).get('enabled'):
        errors.append('Magnitude estimation needs StationXML responses. Check Basic settings → Instrument responses.')
    if magnitude.get("relocated_only", False):
        errors.append("magnitude.relocated_only=true is incompatible with the absolute-first pipeline; compute magnitude then inherit relocation coordinates")
    if magnitude["method"] == "local_magnitude" and magnitude.get("response_output") != "VEL":
        errors.append("local_magnitude requires magnitude.response_output=VEL")
    for key in ("minimum_success_fraction", "minimum_event_fraction"):
        if not 0 < config["bootstrap"].get(key, 0.8) <= 1:
            errors.append(f"bootstrap.{key} must lie in (0, 1]")
    from pyquakeloc.timeouts import iteration_timeout
    try:
        iteration_timeout(config["bootstrap"].get("iteration_timeout_s", 600))
    except ValueError as exc:
        errors.append(str(exc))
    if config["download"].get("retries", 2) < 0:
        errors.append("download.retries must be nonnegative")
    if not 0 <= config["download"].get("minimum_station_success_fraction", 0.8) <= 1:
        errors.append("download.minimum_station_success_fraction must lie in [0, 1]")
    if magnitude.get("phase_file") == relocate.get("phase_file"):
        errors.append("magnitude.phase_file must differ from relocate.phase_file (full names versus A7 aliases)")
    if magnitude.get("station_file") == relocate.get("station_file"):
        errors.append("magnitude.station_file must differ from relocate.station_file (full names versus A7 aliases)")
    if magnitude.get("waveform_layout") != "daily_sac":
        errors.append("Only magnitude.waveform_layout=daily_sac is implemented")
    if not 0 < magnitude.get("response_minimum_station_coverage", 0) <= 1:
        errors.append("magnitude.response_minimum_station_coverage must lie in (0, 1]")
    for key in ("signal_window_s", "noise_window_s", "minimum_snr",
                "minimum_distance_km", "maximum_distance_km", "fallback_vp_km_s",
                "fallback_vs_km_s"):
        if magnitude.get(key, 0) <= 0:
            errors.append(f"magnitude.{key} must be positive")
    if magnitude.get("minimum_distance_km", 0) >= magnitude.get("maximum_distance_km", 0):
        errors.append("magnitude minimum_distance_km must be less than maximum_distance_km")
    if magnitude.get("minimum_stations", 0) < 1:
        errors.append("magnitude.minimum_stations must be at least 1")
    if magnitude.get("workers", 0) < 1:
        errors.append("magnitude.workers must be positive")
    if magnitude.get("station_outlier_mad_multiplier", 0) <= 0:
        errors.append("magnitude.station_outlier_mad_multiplier must be positive")
    pairs = magnitude.get("horizontal_component_pairs", [])
    if not pairs or any(not isinstance(pair, list) or len(pair) != 2 for pair in pairs):
        errors.append("magnitude.horizontal_component_pairs must contain two-component pairs")
    prefilter = magnitude.get("response_prefilter_hz", [])
    if len(prefilter) != 4 or any(a >= b for a, b in zip(prefilter, prefilter[1:])):
        errors.append("magnitude.response_prefilter_hz must contain four increasing frequencies")
    if config["download"]["waveform_format"].lower() != "sac":
        errors.append("Only download.waveform_format=SAC is implemented")
    if config["pick"]["engine"] not in {"phasenet", "seisbench"}:
        errors.append("pick.engine must be phasenet or seisbench")
    if config["pick"]["format"].lower() != "sac":
        errors.append("Only pick.format=sac is implemented")
    for key in ("minimum_p_probability", "minimum_s_probability"):
        value = config["pick"].get(key)
        if value is None or not 0.0 <= float(value) <= 1.0:
            errors.append(f"pick.{key} must be between 0 and 1")
    seisbench = config["pick"].get("seisbench", {})
    if config["pick"]["engine"] == "seisbench":
        for key in ("model", "pretrained", "device", "cache_dir"):
            if not str(seisbench.get(key, "")).strip():
                errors.append(f"pick.seisbench.{key} must be non-empty")
        for key in ("batch_size", "chunk_hours", "output_sampling_rate_hz"):
            if seisbench.get(key, 0) <= 0:
                errors.append(f"pick.seisbench.{key} must be positive")
        if not 0 < seisbench.get("chunk_hours", 0) <= 24:
            errors.append("pick.seisbench.chunk_hours must lie in (0, 24]")
        if seisbench.get("overlap_seconds", -1) < 0:
            errors.append("pick.seisbench.overlap_seconds must be non-negative")
        threshold = seisbench.get("detection_threshold")
        if threshold is not None and not 0 <= threshold <= 1:
            errors.append("pick.seisbench.detection_threshold must be between 0 and 1")
    if (config["associate"]["engine"] == "pyocto"
            and config["associate"]["pyocto"]["model_type"] not in ("1d_fmm", "0d")):
        errors.append("associate.engine=pyocto requires model_type=1d_fmm or 0d")
    station_sources = ("sac", "stationdat", "fdsn", "json")
    station_source = config["associate"].get("station_source", "sac")
    if station_source not in station_sources:
        errors.append(f"associate.station_source must be one of {', '.join(station_sources)}")
    if station_source == "stationdat" and not config["associate"].get("station_file"):
        errors.append("associate.station_source=stationdat requires associate.station_file")
    if station_source == "json" and not config["associate"].get("station_json_dir"):
        errors.append("associate.station_source=json requires associate.station_json_dir")
    if config["download"]["chunk_days"] != 1:
        errors.append("download.chunk_days must be 1 for the daily SAC/association contract")
    if config["download"]["workers"] < 1:
        errors.append("download.workers must be positive")
    if not config["download"].get("networks") or not config["download"].get("channels"):
        errors.append("download.networks and download.channels cannot be empty")
    minimum_length = config["download"]["restrictions"]["minimum_length"]
    if not 0 <= minimum_length <= 1:
        errors.append("download.restrictions.minimum_length must be between 0 and 1")
    if config["bootstrap"]["method"] != "hypodd_resampling":
        errors.append("Only bootstrap.method=hypodd_resampling is implemented")
    quality = config["absolute_uncertainty"]
    grades = quality["quality_grades"]
    for key in ("rms_s", "horizontal_km", "depth_km", "gap_deg",
                "minimum_observations"):
        values = grades[key]
        if len(values) != 3 or any(value < 0 for value in values):
            errors.append(f"absolute_uncertainty.quality_grades.{key} requires three nonnegative values")
        elif key == "minimum_observations" and not values[0] >= values[1] >= values[2]:
            errors.append("absolute_uncertainty.quality_grades.minimum_observations must be decreasing")
        elif key != "minimum_observations" and not values[0] <= values[1] <= values[2]:
            errors.append(f"absolute_uncertainty.quality_grades.{key} must be increasing")
    if quality["jackknife_sigma_multiplier"] <= 0:
        errors.append("absolute_uncertainty.jackknife_sigma_multiplier must be positive")
    expected_stages = ["download", "pick", "associate", "absolute", "magnitude",
                       "absolute_uncertainty", "relocate", "bootstrap"]
    if config["pipeline"]["stages"] != expected_stages:
        errors.append("pipeline.stages must match the supported stage order")
    if not config["pipeline"]["stop_on_error"] or not config["pipeline"]["save_resolved_config"]:
        errors.append("stop_on_error and save_resolved_config must be true")
    return errors


def unknown_key_errors(config: dict[str, Any]) -> list[str]:
    from difflib import get_close_matches
    schema=json.loads(SCHEMA_FILE.read_text())
    def keys(node):
        if node.get('additionalProperties') not in (None,False):
            return None
        props=dict(node.get('properties',{}))
        for parent in node.get('allOf',[]):
            if '$ref' in parent:
                props.update(schema['$defs'][parent['$ref'].split('/')[-1]].get('properties',{}))
        return {name:keys(child) for name,child in props.items()}
    known=keys(schema)
    errors = []
    def check(value, template, prefix=''):
        if not isinstance(value, dict) or not isinstance(template, dict):
            return
        for key, child in value.items():
            if not prefix and key == '_meta':
                continue
            path = f'{prefix}.{key}' if prefix else key
            if key not in template:
                suggestions = get_close_matches(key, template, n=1)
                hint = f'; did you mean {suggestions[0]}?' if suggestions else ''
                errors.append(f'Unknown configuration key {path}{hint}')
            else:
                check(child, template[key], path)
    check(config, known)
    return errors


def schema_errors(config: dict[str, Any]) -> list[str]:
    try:
        import jsonschema
    except ImportError:
        return ["jsonschema is required to validate configuration"]
    schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    return unknown_key_errors(config) + [f"{'.'.join(map(str, error.absolute_path))}: {error.message}".lstrip(": ")
            for error in sorted(validator.iter_errors(config), key=lambda e: list(e.path))]


def path_errors(config: dict[str, Any]) -> list[str]:
    checks = {
        "velocity_model.travel_time_file": config["velocity_model"]["travel_time_file"],
        "velocity_model.source_profile_file": config["velocity_model"].get("source_profile_file"),
        "relocate.hypodd.run_input_template": config["relocate"]["hypodd"]["run_input_template"],
        "relocate.hypodd.ph2dt_input": config["relocate"]["hypodd"]["ph2dt_input"],
        "relocate.hypodd.relocation_input": config["relocate"]["hypodd"]["relocation_input"],
    }
    python = config["runtime"]["python"]
    if not (Path(python).exists() if Path(python).is_absolute() else shutil.which(python)):
        checks["runtime.python"] = python
    if config["pick"]["enabled"]:
        if config["pick"]["engine"] == "phasenet":
            checks["runtime.phasenet_dir"] = config["runtime"]["phasenet_dir"]
            checks["pick.model_dir"] = config["pick"]["model_dir"]
    if config["absolute"].get("travel_time_file"):
        checks["absolute.travel_time_file"] = config["absolute"]["travel_time_file"]
    if config["absolute"]["station_delays"].get("file"):
        checks["absolute.station_delays.file"] = config["absolute"]["station_delays"]["file"]
    if config['associate'].get('station_delays_file'):
        checks['associate.station_delays_file'] = config['associate']['station_delays_file']
    errors = [f"{name} does not exist: {value}" for name, value in checks.items()
              if value and not Path(value).exists()]
    magnitude = config['magnitude']
    response = magnitude.get('response_file')
    if magnitude.get('enabled') and response:
        path = Path(response)
        auto_download = magnitude.get('response_download', {}).get('enabled')
        if path.is_dir() or (not auto_download and not path.is_file()):
            errors.append(f'magnitude.response_file must be an existing StationXML file: {path}')
    if config['velocity_model'].get('manifest_file'):
        # A validated source manifest is sufficient before the prepare/run command.
        checks_key = 'velocity_model.travel_time_file'
        errors = [e for e in errors if not e.startswith(checks_key + ' does not exist:')
                  and not e.startswith('velocity_model.source_profile_file does not exist:')]
    from pyquakeloc.model_spec import stage_model
    generated=stage_model(config,'absolute').get('travel_time_file')
    if generated==config['absolute'].get('travel_time_file'):
        errors=[e for e in errors if not e.startswith('absolute.travel_time_file does not exist:')]
    travel_time_path = Path(stage_model(config,'associate')['travel_time_file'])
    if travel_time_path.is_file():
        try:
            with travel_time_path.open("rb") as stream:
                nx, nz, delta = struct.unpack("iid", stream.read(16))
            expected_size = 16 + 2 * nx * nz * 8
            if nx < 2 or nz < 2 or delta <= 0 or travel_time_path.stat().st_size != expected_size:
                raise ValueError("invalid dimensions or file size")
            maximum_distance = (nx - 1) * delta
            maximum_depth = (nz - 1) * delta
            if config["associate"]["engine"] == "pyocto":
                pyocto = config["associate"]["pyocto"]
                for key in ("association_cutoff_distance_km", "location_cutoff_distance_km"):
                    if float(pyocto[key]) > maximum_distance + 1e-9:
                        errors.append(
                            f"associate.pyocto.{key}={pyocto[key]} exceeds travel-time "
                            f"table distance {maximum_distance:.3f} km")
                if float(pyocto["depth_range_km"][1]) > maximum_depth + 1e-9:
                    errors.append(
                        "associate.pyocto.depth_range_km exceeds travel-time table depth "
                        f"{maximum_depth:.3f} km")
            if config["absolute"]["enabled"] and stage_model(config,"absolute")["travel_time_file"]==str(travel_time_path):
                absolute_maximum = float(config["absolute"]["depth_range_km"][1])
                if absolute_maximum > maximum_depth + 1e-9:
                    errors.append(
                        f"absolute.depth_range_km exceeds travel-time table depth "
                        f"{maximum_depth:.3f} km")
        except (OSError, struct.error, ValueError) as exc:
            errors.append(f"velocity_model.travel_time_file is not a valid PyOcto 1-D table: "
                          f"{travel_time_path} ({exc})")
    return errors


