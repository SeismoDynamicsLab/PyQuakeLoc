"""Pipeline planning and execution."""

from __future__ import annotations

import os
import csv
import json
import shlex
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

STAGES = ("download", "pick", "associate", "absolute", "magnitude",
          "absolute_uncertainty", "relocate", "bootstrap")


@contextmanager
def pipeline_lock(config: dict):
    """Lock every actual shared output root, including data shared by profiles."""
    import fcntl
    import hashlib
    import tempfile
    from contextlib import ExitStack
    directories = {Path(config["project"]["output_dir"]).resolve()}
    for stage, key in (("download", "output_dir"), ("pick", "output_dir"),
                       ("associate", "output_dir"), ("relocate", "work_dir"),
                       ("bootstrap", "output_dir")):
        if config[stage]["enabled"]:
            directories.add(Path(config[stage][key]).resolve())
    for stage, key in (("absolute", "output_file"), ("magnitude", "output_file"),
                       ("absolute_uncertainty", "output_catalog_file")):
        if config[stage]["enabled"]:
            directories.add(Path(config[stage][key]).resolve().parent)
    # Partial runs also lock shared upstream roots while reading them.
    input_dirs = {
        "pick": [config["pick"]["input_dir"]],
        "associate": [config["associate"]["picks_dir"], config["download"]["output_dir"]],
        "absolute": [config["absolute"]["stations_dir"], Path(config["absolute"]["catalog_file"]).parent,
                     Path(config["absolute"]["assignments_file"]).parent],
        "magnitude": [config["magnitude"]["waveform_dir"], config["absolute"]["stations_dir"]],
        "relocate": [config["relocate"]["waveform_dir"], config["absolute"]["stations_dir"],
                     Path(config["magnitude"]["output_file"]).parent],
        "bootstrap": [config["bootstrap"]["relocation_dir"], Path(config["bootstrap"]["catalog_file"]).parent],
    }
    for stage, paths in input_dirs.items():
        if config[stage]["enabled"]:
            directories.update(Path(path).resolve() for path in paths)
    # All profiles share a per-user registry; read-only inputs are never touched.
    registry = Path(tempfile.gettempdir()) / f"pyquakeloc-locks-{os.getuid()}"
    registry.mkdir(mode=0o700, parents=True, exist_ok=True)
    with ExitStack() as stack:
        for directory in sorted(directories):
            key = hashlib.sha256(str(directory).encode()).hexdigest()
            handle = stack.enter_context((registry / key).open("a+", encoding="utf-8"))
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError(f"Another pyquakeloc run is using {directory}") from exc
            handle.seek(0)
            handle.truncate()
            handle.write(f"pid={os.getpid()} config={config.get('_meta', {}).get('sha256', 'unknown')}\n")
            handle.flush()
        yield


def _csv(values) -> str:
    return ",".join(map(str, values))


def stage_environment(config: dict, config_path: Path) -> dict[str, str]:
    root = Path(config["project"]["root"])
    region = config["region"]
    from pyquakeloc.model_spec import stage_model
    model = stage_model(config,"associate")
    absolute = config["absolute"]
    associate = config["associate"]
    association_params = associate[associate["engine"]]
    absolute_uncertainty = config["absolute_uncertainty"]
    relocate = config["relocate"]
    magnitude = config["magnitude"]
    bootstrap = config["bootstrap"]
    env = os.environ.copy()
    env.update({
        "SEISLOC_CONFIG": str(config_path),
        "SEISLOC_ROOT": str(root),
        "SEISLOC_PYTHON": config["runtime"]["python"],
        "SEISLOC_REGION_CODE": region["code"],
        "SEISLOC_REGION_LAT": str(region["center"]["latitude"]),
        "SEISLOC_REGION_LON": str(region["center"]["longitude"]),
        "SEISLOC_SEARCH_RADIUS_KM": str(region["search_radius_km"]),
        "SEISLOC_STATION_RADIUS_KM": str(region.get("station_radius_km", region["search_radius_km"])),
        "SEISLOC_START_TIME": region["start_time"],
        "SEISLOC_END_TIME": region["end_time"],
        "SEISLOC_WAVEFORM_DIR": config["download"]["output_dir"],
        "SEISLOC_PICK_ENGINE": config["pick"]["engine"],
        "SEISLOC_PICK_DIR": associate["picks_dir"],
        "SEISLOC_ASSOCIATE_DIR": associate["output_dir"],
        "SEISLOC_ASSOC_STATION_SOURCE": associate["station_source"],
        "SEISLOC_ASSOC_STATION_FILE": associate.get("station_file") or "",
        "SEISLOC_ASSOC_STATION_JSON_DIR": associate.get("station_json_dir") or "",
        "SEISLOC_ASSOC_STATION_BANDS": _csv(associate.get("station_bands") or ["HH"]),
        "SEISLOC_ASSOC_DEDUPLICATE_PICKS": (
            "1" if associate.get("deduplicate_physical_station_picks", True) else "0"),
        "SEISLOC_ASSOC_DUPLICATE_PICK_TOLERANCE_S": str(
            associate.get("duplicate_pick_tolerance_s", 0.3)),
        "SEISLOC_ASSOC_DEPTH_MIN_KM": str(association_params["depth_range_km"][0]),
        "SEISLOC_ASSOC_DEPTH_MAX_KM": str(association_params["depth_range_km"][1]),
        "SEISLOC_ASSOC_MIN_PICKS": str(association_params["minimum_picks"]),
        "SEISLOC_ASSOC_MIN_P_PICKS": str(association_params["minimum_p_picks"]),
        "SEISLOC_ASSOC_MIN_S_PICKS": str(association_params["minimum_s_picks"]),
        "SEISLOC_ASSOC_MIN_STATIONS": str(association_params["minimum_stations"]),
        "SEISLOC_ASSOC_MIN_P_AND_S_STATIONS": str(
            association_params.get("minimum_p_and_s_stations", 0)),
        "SEISLOC_ASSOC_CUTOFF_KM": str(association_params.get("association_cutoff_distance_km", 0)),
        "SEISLOC_ASSOC_LOCATION_CUTOFF_KM": str(
            association_params.get("location_cutoff_distance_km", 0)),
        "SEISLOC_ASSOC_TIME_BEFORE_S": str(association_params.get("time_before_s", 0)),
        "SEISLOC_ASSOC_TIME_SLICING_S": str(association_params.get("time_slicing_s", 300)),
        "SEISLOC_ASSOC_MIN_SCORE": str(association_params["minimum_pick_score"]),
        "SEISLOC_ASSOC_TOLERANCE_S": str(association_params.get("travel_time_tolerance_s", 0)),
        "SEISLOC_ASSOC_PICK_MATCH_S": str(association_params.get("pick_match_tolerance_s", 0)),
        "SEISLOC_ASSOC_MIN_NODE_KM": str(association_params.get("minimum_node_size_km", 0)),
        "SEISLOC_ASSOC_MIN_LOCATION_NODE_KM": str(association_params.get("minimum_location_node_size_km", 0)),
        "SEISLOC_ASSOC_SPLIT_DEPTH": str(association_params.get("location_split_depth", 0)),
        "SEISLOC_ASSOC_SPLIT_RETURN": str(association_params.get("location_split_return", 0)),
        "SEISLOC_ASSOC_REFINEMENT_ITERATIONS": str(association_params.get("refinement_iterations", 0)),
        "SEISLOC_ASSOC_MIN_INTEREVENT_S": str(association_params.get("minimum_interevent_time_s", 0)),
        "SEISLOC_ASSOC_MAX_PICK_OVERLAP": str(association_params.get("maximum_pick_overlap", 0)),
        "SEISLOC_ASSOC_THREADS": str(association_params.get("threads", association_params.get("ncpu", 1))),
        "SEISLOC_ASSOC_EDT_PICK_STD_S": str(association_params.get("edt_pick_std_s", 0)),
        "SEISLOC_ASSOC_MIN_PICK_FRACTION": str(association_params.get("minimum_pick_fraction", 0)),
        "SEISLOC_ASSOC_SURFACE_VP": str(
            config["associate"]["pyocto"]["receiver_elevation"].get("surface_vp_km_s")
            or model["surface_vp_km_s"]),
        "SEISLOC_ASSOC_SURFACE_VS": str(
            config["associate"]["pyocto"]["receiver_elevation"].get("surface_vs_km_s")
            or model["surface_vs_km_s"]),
        "SEISLOC_EXPECTED_DATES": _csv(_dates(config)),
        "SEISLOC_VELOCITY_MODEL": model["travel_time_file"],
        "SEISLOC_DOWNLOAD_PROVIDER": config["download"]["provider"],
        "SEISLOC_DOWNLOAD_NETWORKS": _csv(config["download"]["networks"]),
        "SEISLOC_DOWNLOAD_CHANNELS": _csv(config["download"]["channels"]),
        "SEISLOC_RELOCATE_DIR": relocate["work_dir"],
        "SEISLOC_ASSOC_CATALOG": (absolute["output_file"] if absolute["enabled"]
                                  else relocate["catalog_input"]),
        "SEISLOC_ASSOC_ASSIGNMENTS": relocate["assignments_input"],
        "SEISLOC_PHASE_FILE": relocate["phase_file"],
        "SEISLOC_STATION_FILE": relocate["station_file"],
        "SEISLOC_OFFICIAL_CATALOG": relocate.get("official_catalog_file") or "",
        "SEISLOC_MAGNITUDE_OUTPUT": magnitude["output_file"],
        "SEISLOC_RESPONSE_FILE": magnitude["response_file"] or "",
        "SEISLOC_BOOTSTRAP_OUTPUT": bootstrap["output_dir"],
        "SEISLOC_BOOTSTRAP_RELOCATION_DIR": bootstrap["relocation_dir"],
        "SEISLOC_BOOTSTRAP_CATALOG": bootstrap["catalog_file"],
        "SEISLOC_BOOTSTRAP_SAMPLES": str(bootstrap["samples"]),
        "SEISLOC_BOOTSTRAP_SEED": str(bootstrap["seed"]),
        "SEISLOC_ABSOLUTE_QUALITY_CATALOG": absolute_uncertainty["output_catalog_file"],
        "SL_NBOOT": str(bootstrap["samples"]),
        "SL_BOOT_SEED": str(bootstrap["seed"]),
    })
    env['PYTHONPATH'] = str(root.parent) + (os.pathsep + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
    return env


def _dates(config: dict) -> list[str]:
    start = datetime.fromisoformat(config["region"]["start_time"].replace("Z", "+00:00"))
    end = datetime.fromisoformat(config["region"]["end_time"].replace("Z", "+00:00"))
    values = []
    cursor = start
    while cursor < end:
        values.append(cursor.strftime("%Y%m%d"))
        cursor += timedelta(days=1)
    return values


def commands_for(stage: str, config: dict, config_path: Path) -> list[list[str]]:
    root = Path(config["project"]["root"])
    python = config["runtime"]["python"]
    if stage == "download":
        return [[python, str(root / "engines/1_download/download_waveforms.py"), "--config", str(config_path),
                 "--workers", str(config["download"]["workers"])]]
    if stage == "pick":
        return [[python, str(root / "adapter_cli.py"), "--config", str(config_path), "--stage", "pick"]]
    if stage == "associate":
        command = [python, str(root / "adapter_cli.py"), "--config", str(config_path),
                   "--stage", "associate", "--engine", config["associate"]["engine"]]
        return [command + ["--date", date] for date in _dates(config)] + [command + ["--merge"]]
    if stage == "absolute":
        from pyquakeloc.model_spec import stage_model
        a, model = config["absolute"], stage_model(config,"absolute")
        multistart = a["multistart"]
        uncertainty = a["uncertainty"]
        travel_time = a.get("travel_time_file") or model["travel_time_file"]
        surface_vp = a.get("surface_vp_km_s") or model["surface_vp_km_s"]
        surface_vs = a.get("surface_vs_km_s") or model["surface_vs_km_s"]
        cmd = [python, str(root / "absolute_runner.py"),
               "--catalog", a["catalog_file"], "--assignments", a["assignments_file"],
               "--engine", a.get("engine", "hypoinverse_style"),
               *[arg for key, value in a.get("hypoinverse", {}).items()
                 if value is not None
                 for arg in ("--hi-" + key.replace("_", "-"), str(value))],
               "--stations-root", a["stations_dir"], "--travel-time", travel_time,
               "--surface-vp", str(surface_vp),
               "--surface-vs", str(surface_vs),
               "--workers", str(a["workers"]),
               "--min-real-depth-km", str(a["depth_range_km"][0]),
               "--max-real-depth-km", str(a["depth_range_km"][1]),
               "--trial-depths-km", _csv(a["trial_depths_km"]),
               "--horizontal-offsets-km", _csv(a["horizontal_offsets_km"]),
               "--sigma-p", str(a["sigma_p_s"]), "--sigma-s", str(a["sigma_s_s"]),
               "--s-downweight-factor", str(a["s_downweight_factor"]),
               "--max-iterations", str(a["max_iterations"]),
               "--multistart-mode", multistart["mode"],
               "--depth-quantiles", _csv(multistart["depth_quantiles"]),
               "--horizontal-d2-factors", _csv(multistart["horizontal_d2_factors"]),
               "--maximum-horizontal-offset-km", str(multistart["maximum_horizontal_offset_km"]),
               "--trigger-gap-deg", str(multistart["trigger_gap_deg"]),
               "--trigger-condition", str(multistart["trigger_condition"]),
               "--trigger-shift-km", str(multistart["trigger_shift_km"]),
               "--trigger-rms-s", str(multistart["trigger_rms_s"]),
               "--station-jackknife", uncertainty["station_jackknife"],
               "--jackknife-minimum-stations", str(uncertainty["jackknife_minimum_stations"]),
               "--jackknife-maximum-runs", str(uncertainty["jackknife_maximum_runs"]),
               "--velocity-scale-factors", _csv(uncertainty["velocity_scale_factors"]),
               "--velocity-trigger-horizontal-km", str(uncertainty["velocity_trigger_horizontal_km"]),
               "--velocity-trigger-depth-km", str(uncertainty["velocity_trigger_depth_km"]),
               "--primary-solution", a["primary_solution"], "--output", a["output_file"]]
        delays = a["station_delays"]
        if delays["file"]:
            cmd += ["--station-delays", delays["file"], "--station-delay-version", str(delays["version"]),
                    "--station-delay-min-events", str(delays["minimum_events"]),
                    "--station-delay-max-mad-s", str(delays["maximum_mad_s"] or float("inf"))]
        return [cmd]
    if stage == "absolute_uncertainty":
        return [[python, str(root / "adapter_cli.py"), "--config", str(config_path),
                 "--stage", "quality"]]
    if stage in {"relocate", "magnitude", "bootstrap"}:
        return [[python, str(root / "adapter_cli.py"), "--config", str(config_path),
                 "--stage", stage]]
    raise ValueError(f"Unknown stage: {stage}")


STAGE_LABELS = {
    "download": "Download waveforms",
    "pick": "Phase picking",
    "associate": "Event association",
    "absolute": "Absolute location",
    "magnitude": "Magnitude calculation",
    "absolute_uncertainty": "Location quality",
    "relocate": "Relative relocation",
    "bootstrap": "Bootstrap uncertainty",
}


def _csv_rows(path: Path) -> int | None:
    if not path.is_file():
        return None
    with path.open(newline="", encoding="utf-8") as handle:
        return max(0, sum(1 for _ in csv.reader(handle)) - 1)


def stage_summary(config: dict, stage: str) -> str:
    """Return a short human-readable result summary for terminal progress."""
    if stage == "download":
        count = sum(len(list((Path(config["download"]["output_dir"]) / date).glob("*.sac")))
                    for date in _dates(config))
        return f"{count} SAC waveforms"
    if stage == "pick":
        count = sum((_csv_rows(Path(config["pick"]["output_dir"]) / date / "picks.csv") or 0)
                    for date in _dates(config))
        return f"{count} picks"
    if stage == "associate":
        count = _csv_rows(Path(config["associate"]["output_dir"]) / "catalog_merged.csv")
        return f"{count if count is not None else 0} associated events"
    if stage == "absolute":
        path = Path(config["absolute"]["output_file"])
        count = _csv_rows(path)
        return f"{count if count is not None else 0} events located"
    if stage == "magnitude":
        coverage = Path(config["magnitude"]["output_file"]).parent / "magnitude_coverage.json"
        if coverage.is_file():
            data = json.loads(coverage.read_text(encoding="utf-8"))
            return f"valid magnitudes {data.get('events_with_magnitude', 0)}/{data.get('events', 0)}"
        return "magnitude catalog written"
    if stage == "absolute_uncertainty":
        count = _csv_rows(Path(config["absolute_uncertainty"]["output_catalog_file"]))
        return f"quality analysis for {count if count is not None else 0} events"
    if stage == "relocate":
        path = Path(config["relocate"]["work_dir"]) / "hypoDD.reloc"
        count = len(path.read_text(encoding="utf-8").splitlines()) if path.is_file() else 0
        return f"{count} relocated events"
    if stage == "bootstrap":
        path = Path(config["bootstrap"]["output_dir"]) / "bootstrap_summary.json"
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            return f"successful trials {data.get('successful', 0)}/{data.get('requested', config['bootstrap']['samples'])}"
        return "Bootstrap results written"
    return "complete"


def format_command(command: list[str]) -> str:
    """Render a command with one option group per line."""
    tokens = [str(value) for value in command]
    option_indexes = [i for i, value in enumerate(tokens) if value.startswith("--")]
    if not option_indexes:
        return "    " + shlex.join(tokens)
    lines = ["    " + shlex.join(tokens[:option_indexes[0]])]
    for position, start in enumerate(option_indexes):
        end = option_indexes[position + 1] if position + 1 < len(option_indexes) else len(tokens)
        lines.append("      " + shlex.join(tokens[start:end]))
    return "\n".join(lines)


def selected_stages(start: str, end: str) -> tuple[str, ...]:
    if start not in STAGES or end not in STAGES:
        raise ValueError(f"Stages must be one of: {', '.join(STAGES)}")
    first, last = STAGES.index(start), STAGES.index(end)
    if first > last:
        raise ValueError("The start stage must not follow the end stage")
    return STAGES[first:last + 1]


def run_pipeline(config: dict, config_path: Path, start: str, end: str,
                 dry_run: bool = False, verbose: bool = False, resume: bool = False, lock_held: bool = False) -> None:
    env = stage_environment(config, config_path)
    env['PYQUAKELOC_TOTAL_DAYS'] = str(len(list(_dates(config))))
    stages = selected_stages(start, end)
    def execute():
        for number, stage in enumerate(stages, 1):
            if not config[stage]["enabled"]:
                print(f"[{number}/{len(stages)}] {STAGE_LABELS.get(stage, stage)} | disabled")
                continue
            if resume and not dry_run:
                from pyquakeloc import provenance
                try:
                    reusable = provenance.verify(config, stage)
                except (ValueError, KeyError, OSError):
                    reusable = False
                if reusable:
                    print(f'[{number}/{len(stages)}] {STAGE_LABELS.get(stage, stage)} | reused verified outputs', flush=True)
                    continue
            started = time.monotonic()
            log_path = (Path(config_path).parent / 'run.log' if config.get('_experiment') else Path(config['project']['output_dir']) / 'logs' / f'{stage}.log')
            label = STAGE_LABELS.get(stage, stage)
            print(f"[{number}/{len(stages)}] {label} | started", flush=True)
            if not dry_run:
                from pyquakeloc import provenance
                from pyquakeloc.contracts import atomic_json
                if stage=='magnitude' and config['magnitude'].get('response_download',{}).get('enabled'):
                    from pyquakeloc.response_metadata import ensure
                    from pyquakeloc.user_io import activity
                    with activity('Downloading instrument responses'):
                        ensure(config)
                from pyquakeloc.user_io import activity
                print('  Checking input files and upstream results...', flush=True)
                with activity('Input validation'):
                    verification_cache={}
                    verified = {dependency: provenance.verify(config, dependency, verification_cache)
                                for dependency in provenance.dependencies(config, stage)}
                    before = provenance.snapshot(provenance.inputs(config, stage))
                atomic_json(provenance.receipt_path(config, stage), {"status": "running", "resolved_config": config, "config_sha256": provenance.config_digest(config,stage)})
            try:
                commands = commands_for(stage, config, config_path)
                for command_number, command in enumerate(commands, 1):
                    if verbose or dry_run:
                        print(format_command(command), flush=True)
                    else:
                        print(f'  Log: {log_path}', flush=True)
                    if not dry_run:
                        log_path.parent.mkdir(parents=True, exist_ok=True)
                        with log_path.open('a', encoding='utf-8') as output:
                            from pyquakeloc.user_io import run_with_progress
                            run_with_progress(command, cwd=config['project']['root'], env=env,
                                              output=output, label=f'{label}: task {command_number}/{len(commands)}', started=started)
                if not dry_run:
                    with activity('Output validation'):
                        provenance.complete(config, stage, before, verified)
                elapsed = time.monotonic() - started
                summary = "" if dry_run else f" | {stage_summary(config, stage)}"
                print(f"[{number}/{len(stages)}] {label} [##################] | completed in {elapsed:.1f}s{summary}",
                      flush=True)
            except Exception as exc:
                if not dry_run:
                    atomic_json(provenance.receipt_path(config, stage),
                                {"status": "failed", "resolved_config": config, "config_sha256": provenance.config_digest(config,stage), "error": f"{type(exc).__name__}: {exc}"})
                elapsed = time.monotonic() - started
                print(f"[{number}/{len(stages)}] {label} | FAILED after {elapsed:.1f}s | log: {log_path}",
                      flush=True)
                detail = ''
                if log_path.is_file():
                    detail = '\n' + '\n'.join(log_path.read_text(errors='replace').splitlines()[-5:])
                raise ValueError(f'{label} failed. See {log_path}{detail}') from exc
    if dry_run or lock_held:
        execute()
    else:
        with pipeline_lock(config):
            execute()


def quality_command(config):
    root = Path(config["project"]["root"])
    python = config["runtime"]["python"]
    q = config["absolute_uncertainty"]
    grades = q["quality_grades"]
    return [
        python, str(root / "engines/4_absolute/analyze_uncertainty.py"),
        "--input", q["input_file"],
        "--output-catalog", q["output_catalog_file"],
        "--summary-json", q["summary_file"],
        "--metrics-csv", q["metrics_file"],
        "--jackknife-sigma-multiplier", str(q["jackknife_sigma_multiplier"]),
        "--grade-rms-s", _csv(grades["rms_s"]),
        "--grade-horizontal-km", _csv(grades["horizontal_km"]),
        "--grade-depth-km", _csv(grades["depth_km"]),
        "--grade-gap-deg", _csv(grades["gap_deg"]),
        "--grade-minimum-observations", _csv(grades["minimum_observations"]),
    ]
