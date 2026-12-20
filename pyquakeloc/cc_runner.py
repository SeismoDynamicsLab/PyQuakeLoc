"""Package CC launcher, derived from the bundled run_cc_new_assoc orchestration.

Only input configuration and process launching differ. All waveform processing,
correlation and quality gates use the audited engines/5_relocate/dd/cc.py.
"""
from pathlib import Path
from collections import OrderedDict
import argparse
import hashlib
import importlib.util
import json
import os
import pickle
import subprocess
import sys
import time

import yaml


def load_cc_module(package):
    cc_path = package / "dd" / "cc.py"
    spec = importlib.util.spec_from_file_location("dd_cc", cc_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_runtime_config():
    project_root = Path(os.environ.get("SEISLOC_ROOT", Path(__file__).resolve().parents[1]))
    package = project_root / "engines/5_relocate"
    config_path = os.environ.get("SEISLOC_CONFIG")
    config = {}
    if config_path and Path(config_path).is_file():
        config = yaml.safe_load(Path(config_path).read_text(encoding="utf-8")) or {}
    stage = config.get("relocate", {})
    work = Path(os.environ.get("SEISLOC_RELOCATE_DIR", stage.get("work_dir", project_root / "output/5_relocate")))
    waveform_root = Path(os.environ.get("SEISLOC_WAVEFORM_DIR", stage.get("waveform_dir", project_root / "Data/raw_waveform_sac")))
    return project_root, package, work, waveform_root, stage.get("cross_correlation", {})


def apply_config(cc, config):
    p = config.get("p_window_s", {"pre": 0.10, "post": 0.60, "search": 0.30})
    s = config.get("s_window_s", {"pre": 0.20, "post": 1.00, "search": 0.40})
    cc.CONFIG["W"] = "/".join(str(x) for x in (
        p["pre"], p["post"], p["search"], s["pre"], s["post"], s["search"]
    ))
    mapping = {
        "snr_enabled": "do_snr",
        "snr_threshold": "snr_threshold",
        "snr_noise_window_s": "snr_noise_window_s",
        "snr_signal_window_s": "snr_signal_window_s",
        "threshold": "cc_threshold",
        "peak_edge_margin_s": "peak_edge_margin_s",
        "peak_exclusion_s": "peak_exclusion_s",
        "minimum_peak_margin": "min_peak_margin",
        "minimum_observations_per_pair": "min_observations_per_pair",
        "minimum_stations_per_pair": "min_stations_per_pair",
        "minimum_p_observations_per_pair": "min_p_observations_per_pair",
        "minimum_s_observations_per_pair": "min_s_observations_per_pair",
        "maximum_pair_lag_mad_s": "max_pair_lag_mad_s",
        "maximum_magnitude_difference": "max_magnitude_difference",
        "require_pair_magnitudes": "require_pair_magnitudes",
    }
    for source, destination in mapping.items():
        if source in config:
            cc.CONFIG[destination] = config[source]
    # Apply in EVERY process, including isolated daily window workers.
    for key in ("p_channels", "s_channels", "do_filter", "bandpass", "do_resample",
                "resample_fs", "use_gpu", "gpu_device", "gpu_batch", "io_batch",
                "day_cache_mb", "corr_method"):
        if key in config:
            cc.CONFIG[key] = config[key]
    cc.CONFIG["channels"] = list(dict.fromkeys(
        cc.CONFIG["p_channels"] + cc.CONFIG["s_channels"]))
    phase_thresholds = dict(cc.CONFIG.get("phase_cc_thresholds", {}))
    for source, phase in (("p_threshold", "P"), ("s_threshold", "S")):
        value = config.get(source)
        if value is not None:
            phase_thresholds[phase] = float(value)
    cc.CONFIG["phase_cc_thresholds"] = phase_thresholds
    correction = config.get("max_correction_s")
    if correction:
        cc.CONFIG["max_correction"] = {"P": float(correction["p"]), "S": float(correction["s"])}
    noise = cc.CONFIG.get("snr_noise_window_s", [-1.5, -0.5])
    signals = cc.CONFIG.get("snr_signal_window_s", {"P": [0., .6], "S": [0., 1.]})
    if len(noise) != 2 or not noise[0] < noise[1] <= 0:
        raise ValueError("SNR noise window must end before or at the pick")
    for phase in ("P", "S"):
        win = signals[phase]
        if len(win) != 2 or not 0 <= win[0] < win[1]:
            raise ValueError("SNR signal window must start at or after the pick")
    if cc.CONFIG.get("snr_threshold", 3.) <= 0:
        raise ValueError("snr_threshold must be positive")


def file_digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def worker_main(args):
    project_root, package, _data_dir, waveform_root, config = load_runtime_config()
    cc = load_cc_module(package)
    apply_config(cc, config)
    phase_dict = cc.read_phase_file(args.phase_file)
    with open(args.records_pickle, "rb") as handle:
        records = pickle.load(handle)
    magnitude_file = config.get(
        "magnitude_file", project_root / "output/6_magnitude/catalog_final.csv"
    )
    if magnitude_file and not Path(magnitude_file).is_absolute():
        magnitude_file = project_root / magnitude_file
    magnitudes = cc.read_event_magnitudes(str(magnitude_file)) if magnitude_file else {}
    cc.process_all_pairs(
        phase_dict,
        records,
        waveform_root=str(waveform_root),
        out_file=args.output,
        wave_format=0,
        event_magnitudes=magnitudes,
    )
    return 0


def window_worker_main(args):
    _project_root, package, _data_dir, waveform_root, config = load_runtime_config()
    cc = load_cc_module(package)
    apply_config(cc, config)
    phase_dict = cc.read_phase_file(args.phase_file)
    with open(args.keys_pickle, "rb") as handle:
        keys = pickle.load(handle)
    # build_window_cache derives its unique windows from both sides of each
    # task. A self-pair represents exactly one requested event/station/phase
    # window without changing any preprocessing or SNR logic.
    tasks = [(event_id, event_id, station, phase)
             for event_id, station, phase in keys]
    preprocessor = cc.WaveformPreprocessor(cc.CONFIG)
    cache = cc.build_window_cache(
        phase_dict,
        tasks,
        waveform_root=str(waveform_root),
        channels=cc.CONFIG["channels"],
        wave_format=0,
        preproc=preprocessor,
    )
    target = Path(args.cache_output)
    temporary = target.with_suffix(target.suffix + ".tmp")
    with open(temporary, "wb") as handle:
        pickle.dump(cache, handle, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(temporary, target)
    target.with_suffix(".diagnostics.json").write_text(
        json.dumps(cc.LAST_WINDOW_DIAGNOSTICS, indent=2), encoding="utf-8")
    print(f"[cc-window-day] saved {len(cache)} usable windows -> {target}")
    return 0


def run_chunked_cc(
    cc, phase_dict, dt_records, phase_file, dt_file, out_file,
    waveform_root, config, package, data_dir,
):
    # Build every unique event/station/phase window exactly once. Each day is
    # preprocessed in an isolated child process, so full-day filtering buffers
    # are returned to the OS before the next day begins.
    pair_records = OrderedDict()
    for record in dt_records:
        pair_records.setdefault((record[0], record[1]), []).append(record)
    unique_keys = set()
    for records in pair_records.values():
        for event1, event2, station, phase in records:
            if event1 in phase_dict and event2 in phase_dict:
                if ((station, phase) in phase_dict[event1]["picks"]
                        and (station, phase) in phase_dict[event2]["picks"]):
                    unique_keys.add((event1, station, phase))
                    unique_keys.add((event2, station, phase))
    keys_by_day = OrderedDict()
    for key in sorted(
        unique_keys,
        key=lambda item: (
            phase_dict[item[0]]["origin_time"],
            str(item[1]),
            str(item[2]),
            str(item[0]),
        ),
    ):
        day = phase_dict[key[0]]["origin_time"].strftime("%Y%m%d")
        keys_by_day.setdefault(day, []).append(key)

    signature_payload = {
        "phase": file_digest(phase_file),
        "dte": file_digest(dt_file),
        "config": config,
        # Increment only when window values or quality gates change. Runtime
        # memory-management edits deliberately keep completed daily caches valid.
        "window_algorithm": "arrival-rms-strict-channel-complete-window-v4",
        "implementation": file_digest(package / "dd/cc.py"),
        "effective_config": cc.CONFIG,
        "waveforms": [(day, f.name, f.stat().st_size, f.stat().st_mtime_ns)
                      for day in keys_by_day
                      for f in sorted((waveform_root / day).glob("*.sac"))],
        "strategy": "isolated-day-window-cache-v1",
    }
    signature = hashlib.sha256(
        json.dumps(signature_payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()[:16]
    chunk_dir = data_dir / "cc_day_windows" / signature
    chunk_dir.mkdir(parents=True, exist_ok=True)
    print(
        f"Running memory-bounded CC: {len(pair_records)} event pairs, "
        f"{len(unique_keys)} unique windows across {len(keys_by_day)} days"
    )

    cache_outputs = []
    total_days = len(keys_by_day)
    from pyquakeloc.progress import emit
    emit('CC waveform days', 0, total_days)
    for day_index, (day, keys) in enumerate(keys_by_day.items(), start=1):
        keys_path = chunk_dir / f"{day}.keys.pickle"
        cache_path = chunk_dir / f"{day}.cache.pickle"
        done_path = chunk_dir / f"{day}.done"
        cache_outputs.append(cache_path)
        if done_path.exists() and cache_path.exists():
            emit('CC waveform days', day_index, total_days, 'reused '+str(day))
            print(f"[cc-window-day] reuse {day_index}/{total_days} {day}")
            continue
        with open(keys_path, "wb") as handle:
            pickle.dump(keys, handle, protocol=pickle.HIGHEST_PROTOCOL)
        print(
            f"[cc-window-day] run {day_index}/{total_days} {day}: "
            f"{len(keys)} requested windows",
            flush=True,
        )
        subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--window-worker",
                "--phase-file", str(phase_file),
                "--keys-pickle", str(keys_path),
                "--cache-output", str(cache_path),
            ],
            cwd=package / "dd",
            check=True,
        )
        done_path.touch()
        emit('CC waveform days', day_index, total_days, str(day))

    window_cache = {}
    for cache_path in cache_outputs:
        with open(cache_path, "rb") as handle:
            daily_cache = pickle.load(handle)
        overlap = window_cache.keys() & daily_cache.keys()
        if overlap:
            raise RuntimeError(f"Duplicate day-window cache keys: {len(overlap)}")
        window_cache.update(daily_cache)
    print(f"Loaded {len(window_cache)} usable preprocessed windows from disk")

    magnitude_file = config.get(
        "magnitude_file", Path(data_dir).parents[1] / "6_magnitude/catalog_final.csv"
    )
    if magnitude_file and not Path(magnitude_file).is_absolute():
        magnitude_file = Path(os.environ["SEISLOC_ROOT"]) / magnitude_file
    magnitudes = cc.read_event_magnitudes(str(magnitude_file)) if magnitude_file else {}
    cc.process_all_pairs(
        phase_dict,
        dt_records,
        waveform_root=str(waveform_root),
        out_file=str(out_file),
        wave_format=0,
        event_magnitudes=magnitudes,
        window_cache=window_cache,
    )
    print(f"Saved day-window CC output: {out_file}")


def main():
    project_root, package, data_dir, waveform_root, config = load_runtime_config()
    data_dir.mkdir(parents=True, exist_ok=True)
    os.chdir(package / "dd")

    cc = load_cc_module(package)
    apply_config(cc, config)

    # Keep the same production CC choices currently in dd/cc.py.
    # Event-pair CC output is for EDD/hypoDD: # EV1 EV2 OTC; STA DT WEIGHT PHASE.
    phase_file = data_dir / "phase.dat"
    dt_file = data_dir / "dte.ct"
    out_file = data_dir / "dte.cc"

    print("Loading phase.dat ...")
    t0 = time.time()
    phase_dict = cc.read_phase_file(str(phase_file))
    print("Events:", len(phase_dict), "time(s):", round(time.time() - t0, 1))

    print("Loading dte.ct ...")
    t0 = time.time()
    dt_records = cc.read_dt_file(str(dt_file))
    print("Records:", len(dt_records), "time(s):", round(time.time() - t0, 1))

    print("Running event-pair CC ...")
    magnitude_file = config.get("magnitude_file", project_root / "output/6_magnitude/catalog_final.csv")
    if magnitude_file and not Path(magnitude_file).is_absolute():
        magnitude_file = project_root / magnitude_file
    magnitudes = cc.read_event_magnitudes(str(magnitude_file)) if magnitude_file else {}
    if magnitudes:
        print("Loaded preliminary magnitudes:", len(magnitudes))
    else:
        print("No preliminary magnitude file; using waveform-only quality gates")
    run_chunked_cc(
        cc, phase_dict, dt_records, phase_file, dt_file, out_file,
        waveform_root, config, package, data_dir,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--window-worker", action="store_true")
    parser.add_argument("--phase-file")
    parser.add_argument("--records-pickle")
    parser.add_argument("--keys-pickle")
    parser.add_argument("--cache-output")
    parser.add_argument("--output")
    cli_args = parser.parse_args()
    if cli_args.window_worker:
        if not all((cli_args.phase_file, cli_args.keys_pickle, cli_args.cache_output)):
            parser.error(
                "--window-worker requires --phase-file, --keys-pickle, and --cache-output"
            )
        raise SystemExit(window_worker_main(cli_args))
    elif cli_args.worker:
        if not all((cli_args.phase_file, cli_args.records_pickle, cli_args.output)):
            parser.error("--worker requires --phase-file, --records-pickle, and --output")
        raise SystemExit(worker_main(cli_args))
    main()
