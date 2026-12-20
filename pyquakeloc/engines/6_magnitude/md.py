#!/usr/bin/env python3
"""Coda-duration magnitude (F-P); automatic endpoints require regional calibration.

Formula follows HYPOINVERSE 1.40, chapter Duration magnitude expressions:
https://escweb.wr.usgs.gov/content/software/HYPOINVERSE/doc/hyp1.40.pdf
No NCSN gain corrections or legacy analogue endpoint thresholds are assumed.
"""
import argparse
import bisect
import csv
import importlib.util
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import obspy
import yaml
from obspy import UTCDateTime
from obspy.geodetics import locations2degrees

spec = importlib.util.spec_from_file_location("pyquakeloc_ml", Path(__file__).with_name("local_magnitude.py"))
ml = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = ml
spec.loader.exec_module(ml)


from md_config import validate_config


def duration_magnitude(duration_s, distance_km, depth_km, coefficients,
                       station_correction=0.0, component_correction=0.0):
    """MD = a + b log10(F-P) + linear*(F-P) + distance*D + depth*Z + corrections.

    D is epicentral distance (km), not hypocentral distance. F-P is seconds.
    """
    if not math.isfinite(duration_s) or duration_s <= 0:
        raise ValueError("invalid_duration")
    return (coefficients["a"] + coefficients["b"] * math.log10(duration_s)
            + coefficients["linear"] * duration_s
            + coefficients["distance"] * distance_km + coefficients["depth"] * depth_km
            + station_correction + component_correction)


def measure_coda(data, sampling_rate, p_index, search_index, noise_start, noise_end, md):
    """Trailing block-RMS envelope; first sustained quiet interval after S/search start.

    Returns endpoint at the START of the quiet interval, not after hold_s.
    An incomplete/overlapped tail is rejected, never assigned the window limit.
    """
    data = np.asarray(data, dtype=float)
    if not np.all(np.isfinite(data)):
        raise ValueError("invalid_waveform_samples")
    if not (0 <= noise_start < noise_end <= p_index < len(data)):
        raise ValueError("invalid_measurement_windows")
    width = max(1, round(md["rms_window_s"] * sampling_rate))
    noise = data[noise_start:noise_end]
    if len(noise) < width * 3:
        raise ValueError("noise_window_too_short")
    # Median block RMS prevents one isolated transient setting the whole noise floor.
    blocks = noise[:len(noise) // width * width].reshape(-1, width)
    noise_rms = float(np.median(np.sqrt(np.mean(blocks ** 2, axis=1))))
    if noise_rms <= 0 or not math.isfinite(noise_rms):
        raise ValueError("invalid_noise_floor")
    starts = np.arange(p_index, len(data) - width + 1, width)
    if not len(starts):
        raise ValueError("waveform_too_short")
    blocks = np.array([data[i:i + width] for i in starts])
    envelope = np.sqrt(np.mean(blocks ** 2, axis=1))
    threshold = (md["noise_multiplier"] * noise_rms if md["termination_mode"] == "noise_relative"
                 else md["fixed_rms_velocity_m_s"])
    snr = float(np.max(envelope) / noise_rms)
    if snr < md["minimum_snr"]:
        raise ValueError("snr_below_threshold")
    hold = math.ceil(md["hold_s"] * sampling_rate / width)
    search_index = max(search_index, p_index + math.ceil(md["minimum_duration_s"] * sampling_rate))
    for index in np.flatnonzero(starts >= search_index):
        if index + hold > len(envelope):
            break
        if (np.any(envelope[:index] > threshold)
                and np.all(envelope[index:index + hold] <= threshold)):
            duration = float((starts[index] - p_index) / sampling_rate)
            if duration > md["maximum_duration_s"]:
                break
            return {"duration_s": duration, "snr": snr,
                    "noise_rms_m_s": noise_rms, "termination_rms_m_s": threshold}
    raise ValueError("coda_end_not_observed")


def read_vertical(waveform_dir, station, start, end, channels):
    """Read across daily SAC boundaries without interpolating gaps or mixing channels."""
    network, code = station.split(".", 1)
    groups = defaultdict(list)
    day = UTCDateTime(start.year, start.month, start.day)
    while day <= end:
        date = day.strftime("%Y%m%d")
        paths = ml._component_map(Path(waveform_dir) / date, date, network, code)
        for (location, channel), path in paths.items():
            if channel in channels:
                groups[(location, channel)].append(path)
        day += 86400
    if not groups:
        raise FileNotFoundError("vertical_waveform_missing")
    failures = []
    for (location, channel), paths in sorted(groups.items(), key=lambda item: (
            channels.index(item[0][1]), item[0][0])):
        stream = obspy.Stream()
        try:
            for path in paths:
                stream += obspy.read(str(path), starttime=start, endtime=end)
            stream.merge(method=0, fill_value=None)
            if len(stream) != 1:
                raise ValueError("waveform_id_or_sample_rate_mismatch")
            trace = stream[0]
            if np.ma.isMaskedArray(trace.data) and np.any(np.ma.getmaskarray(trace.data)):
                raise ValueError("waveform_gap_or_conflicting_overlap")
            if trace.stats.starttime > start + trace.stats.delta or trace.stats.endtime < end - trace.stats.delta:
                raise ValueError("window_not_covered")
            return trace, location, channel
        except (ValueError, OSError) as exc:
            failures.append(str(exc))
    raise ValueError("vertical_candidates_rejected:" + ";".join(failures))


def calculate_station(event, station, coordinates, inventory, config, next_p=None):
    md = config["md"]
    if "P" not in event.picks[station]:
        raise ValueError("p_pick_missing")
    p = event.time + event.picks[station]["P"]
    distance = 111.19 * locations2degrees(event.latitude, event.longitude, *coordinates)
    if not config["minimum_distance_km"] <= distance <= config["maximum_distance_km"]:
        raise ValueError("distance_outside_range")
    noise_end = p - md["noise_gap_s"]
    noise_start = noise_end - md["noise_window_s"]
    search = p + md["minimum_duration_s"]
    if "S" in event.picks[station]:
        search = max(search, event.time + event.picks[station]["S"] + md["after_s_s"])
    end = p + md["maximum_duration_s"] + md["hold_s"] + md["rms_window_s"]
    capped = next_p is not None and next_p - md["overlap_guard_s"] < end
    if capped:
        end = next_p - md["overlap_guard_s"] - md["filter_padding_s"]
    if end <= search + md["hold_s"]:
        raise ValueError("next_event_overlap")
    padding = md["filter_padding_s"]
    trace, location, channel = read_vertical(config["waveform_dir"], station,
                                           noise_start - padding, end + padding, md["channels"])
    if md["filter_hz"][1] >= trace.stats.sampling_rate / 2:
        raise ValueError("filter_exceeds_nyquist")
    trace.detrend("demean").detrend("linear").taper(max_percentage=0.02)
    trace.remove_response(inventory=inventory, output="VEL", water_level=config["response_water_level"],
                          pre_filt=config["response_prefilter_hz"])
    # Causal filtering prevents the NEXT event leaking backwards into a quiet coda.
    trace.filter("bandpass", freqmin=md["filter_hz"][0], freqmax=md["filter_hz"][1],
                 corners=4, zerophase=False)
    trace.trim(noise_start, end)
    sample = lambda time: int(round((time - trace.stats.starttime) * trace.stats.sampling_rate))
    try:
        measured = measure_coda(trace.data, trace.stats.sampling_rate, sample(p), sample(search),
                                sample(noise_start), sample(noise_end), md)
    except ValueError as exc:
        if capped and str(exc) == "coda_end_not_observed":
            raise ValueError("next_event_overlap") from exc
        raise
    correction_key = f"{station}.{location}.{channel}"
    correction = md.get("station_corrections", {}).get(correction_key,
                 md.get("station_corrections", {}).get(station, 0.0))
    component = md.get("component_corrections", {}).get(channel, 0.0)
    magnitude = duration_magnitude(measured["duration_s"], distance, event.depth_km,
                                   md["coefficients"], correction, component)
    return {"event_id": event.event_id, "station": station, "location": location,
            "channel": channel, "magnitude_type": "Md", "magnitude": magnitude,
            "p_time": str(p), "coda_end_time": str(p + measured["duration_s"]),
            "distance_km": distance, "station_correction": correction,
            "component_correction": component, **measured}


def run(config, relocate_dir, event_ids=None):
    validate_config(config)
    if config.get("workers", 1) != 1:
        print("Md currently runs serially; magnitude.workers applies only to ML", flush=True)
    events = ml.load_events(config["phase_file"])
    stations = ml.load_stations(config["station_file"])
    inventory = obspy.read_inventory(config["response_file"])
    arrivals = defaultdict(list)
    for event in events:
        for station, picks in event.picks.items():
            if "P" in picks:
                arrivals[station].append(float(event.time + picks["P"]))
    for times in arrivals.values():
        times.sort()
    # Optional execution batches retain the FULL arrival context for overlap checks.
    if event_ids is not None:
        selected = set(event_ids)
        events = [event for event in events if event.event_id in selected]
        if not events:
            raise ValueError("No requested Md events found in the phase file")
    # Phase-file origin and relative picks define waveform timing together; do not
    # substitute a different origin without translating all relative pick times.
    catalog, measurements, failures, station_failures = [], [], Counter(), []
    for number, event in enumerate(events, 1):
        values, rows = [], []
        for station in sorted(event.picks):
            try:
                if station not in stations:
                    raise ValueError("station_metadata_missing")
                times = arrivals[station]
                p = float(event.time + event.picks[station].get("P", 0))
                previous = bisect.bisect_left(times, p) - 1
                noise_start = p - config["md"]["noise_gap_s"] - config["md"]["noise_window_s"]
                if previous >= 0 and times[previous] >= noise_start:
                    raise ValueError("previous_event_in_noise_window")
                index = bisect.bisect_right(times, p)
                next_p = UTCDateTime(times[index]) if index < len(times) else None
                row = calculate_station(event, station, stations[station], inventory, config, next_p)
                rows.append(row)
                values.append((station, row["magnitude"]))
            except Exception as exc:
                reason = str(exc) if isinstance(exc, (ValueError, FileNotFoundError)) else type(exc).__name__
                failures[reason] += 1
                station_failures.append({"event_id": event.event_id, "station": station, "reason": reason})
        kept, median, mad = ml._robust_station_summary(values, config["station_outlier_mad_multiplier"])
        accepted = {station for station, _ in kept}
        for row in rows:
            row["used_in_event_magnitude"] = row["station"] in accepted
        measurements.extend(rows)
        valid = len(kept) >= config["minimum_stations"]
        catalog.append({"id": event.event_id, "time": str(event.time), "latitude": event.latitude,
                        "longitude": event.longitude, "depth_km": event.depth_km,
                        "mag": median if valid else "", "magnitude_type": "Md", "mag_nsta": len(kept),
                        "mag_std": float(np.std([v for _, v in kept])) if kept else "",
                        "mag_mad": mad if kept else "", "location_source": "absolute",
                        "magnitude_quality": "ok" if valid else "insufficient_stations"})
        if number % 25 == 0 or number == len(events):
            print(f"Md: {number}/{len(events)}", flush=True)
    output = Path(config["output_file"])
    output.parent.mkdir(parents=True, exist_ok=True)
    def write_csv(path, rows, fields):
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
    write_csv(output, catalog, list(catalog[0]))
    station_fields = ["event_id", "station", "location", "channel", "magnitude_type", "magnitude",
                      "p_time", "coda_end_time", "distance_km", "station_correction", "component_correction",
                      "duration_s", "snr", "noise_rms_m_s", "termination_rms_m_s", "used_in_event_magnitude"]
    write_csv(output.with_name(output.stem + "_stations.csv"), measurements, station_fields)
    write_csv(output.with_name(output.stem + "_failures.csv"), station_failures, ["event_id", "station", "reason"])
    diagnostics = {"status": "complete", "event_count": len(events),
                   "events_with_magnitude": sum(row["mag"] != "" for row in catalog),
                   "failure_counts": dict(failures), "parameters": config,
                   "calibration_note": "Automatic coda endpoints and coefficients need independent regional validation; not a reproduction of NCSN Md."}
    output.with_suffix(".json").write_text(json.dumps(diagnostics, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Md catalog: {output}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, help="Resolved workflow YAML")
    args = parser.parse_args()
    full = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    run(full["magnitude"], full["relocate"]["work_dir"])
