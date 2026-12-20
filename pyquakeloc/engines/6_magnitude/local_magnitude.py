#!/usr/bin/env python3
"""Robust, response-corrected local-magnitude calculation for pyquakeloc."""

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import obspy
import yaml
from obspy import UTCDateTime, read
from obspy.geodetics import locations2degrees


PAZ_WA = {
    "poles": [-6.283 + 4.7124j, -6.283 - 4.7124j],
    "zeros": [0j], "gain": 1, "sensitivity": 2080,
}


@dataclass
class Event:
    event_id: int
    time: UTCDateTime
    latitude: float
    longitude: float
    depth_km: float
    picks: dict[str, dict[str, float]] = field(default_factory=lambda: defaultdict(dict))


def parse_origin_time(year, month, day, hour, minute, second_field):
    """Parse a floating-point seconds field without losing its fraction."""
    return UTCDateTime(int(year), int(month), int(day), int(hour), int(minute), 0) + float(second_field)


def load_stations(path: str | Path) -> dict[str, tuple[float, float]]:
    stations = {}
    with Path(path).open(encoding="utf-8") as stream:
        for line in stream:
            parts = line.split()
            if len(parts) >= 3 and "." in parts[0]:
                stations[parts[0]] = (float(parts[1]), float(parts[2]))
    return stations


def load_events(path: str | Path) -> list[Event]:
    events, current = [], None
    with Path(path).open(encoding="utf-8") as stream:
        for line in stream:
            parts = line.split()
            if not parts:
                continue
            if parts[0] == "#":
                if len(parts) < 15:
                    raise ValueError(f"Invalid phase event header: {line.rstrip()}")
                current = Event(
                    event_id=int(parts[14]),
                    time=parse_origin_time(*parts[1:7]),
                    latitude=float(parts[7]), longitude=float(parts[8]), depth_km=float(parts[9]),
                )
                events.append(current)
            else:
                if current is None or len(parts) < 4:
                    raise ValueError(f"Pick appears before event header: {line.rstrip()}")
                phase = parts[3].upper()
                if phase in {"P", "S"}:
                    current.picks[parts[0]][phase] = float(parts[1])
    if not events:
        raise ValueError(f"No events found in phase file: {path}")
    return events


def inventory_station_keys(inventory) -> set[str]:
    return {f"{network.code}.{station.code}" for network in inventory for station in network}


def waveform_horizontal_station_keys(waveform_dir: str | Path,
                                     component_pairs: list[list[str]]) -> set[str]:
    components = defaultdict(set)
    for path in Path(waveform_dir).glob("*/*.[sS][aA][cC]"):
        parts = path.name.split(".")
        if len(parts) < 6:
            continue
        _, network, station, location, channel = parts[:5]
        components[(network, station, location, channel[:-1].upper())].add(channel[-1:].upper())
    pairs = {(str(first).upper(), str(second).upper()) for first, second in component_pairs}
    return {f"{network}.{station}" for (network, station, _, _), suffixes in components.items()
            if any({first, second} <= suffixes for first, second in pairs)}


def validate_response_coverage(events: list[Event], inventory, minimum: float,
                               waveform_stations: set[str] | None = None) -> dict:
    phase_stations = {station for event in events for station in event.picks}
    required = sorted(phase_stations if waveform_stations is None
                      else phase_stations & waveform_stations)
    without_horizontals = sorted(phase_stations - set(required))
    available = inventory_station_keys(inventory)
    covered = sorted(set(required) & available)
    missing = sorted(set(required) - available)
    fraction = len(covered) / len(required) if required else 0.0
    report = {
        "required_station_count": len(required), "covered_station_count": len(covered),
        "station_coverage_fraction": fraction, "minimum_required_fraction": minimum,
        "missing_stations": missing, "covered_stations": covered,
        "phase_stations_without_horizontal_waveforms": without_horizontals,
    }
    if fraction < minimum:
        raise RuntimeError(
            f"Instrument-response station coverage is {len(covered)}/{len(required)} "
            f"({fraction:.1%}), below the required {minimum:.1%}. "
            f"Missing examples: {', '.join(missing[:10])}"
        )
    return report


def _component_map(directory: Path, date: str, network: str, station: str) -> dict[tuple[str, str], Path]:
    result = {}
    for path in directory.glob(f"{date}.{network}.{station}.*.*.[sS][aA][cC]"):
        parts = path.name.split(".")
        if len(parts) < 6:
            continue
        location, channel = parts[-3], parts[-2].upper()
        result[(location, channel)] = path
    return result


def find_horizontal_pair(waveform_dir: str | Path, event_time: UTCDateTime,
                         station: str, component_pairs: list[list[str]]):
    network, station_code = station.split(".", 1)
    date = event_time.strftime("%Y%m%d")
    components = _component_map(Path(waveform_dir) / date, date, network, station_code)
    candidates = []
    for (location, channel), first in components.items():
        for first_suffix, second_suffix in component_pairs:
            if not channel.endswith(str(first_suffix).upper()):
                continue
            other = channel[:-1] + str(second_suffix).upper()
            second = components.get((location, other))
            if second:
                # Prefer broadband/high-gain channels over accelerometers, then stable lexical order.
                rank = 0 if channel[:2] in {"HH", "BH", "EH"} else 1
                candidates.append((rank, location, channel, first, second))
    candidates.sort(key=lambda item: (item[0], item[1], item[2]))
    return (candidates[0][3], candidates[0][4]) if candidates else (None, None)


def hutton_boore_1987(amplitude_mm: float, hypocentral_distance_km: float) -> float:
    # Hutton & Boore (1987), southern California: -logA0 = 1.110*log10(r/100) + 0.00189*(r-100) + 3.
    return (math.log10(amplitude_mm)
            + 1.110 * math.log10(hypocentral_distance_km / 100.0)
            + 0.00189 * (hypocentral_distance_km - 100.0) + 3.0)


def bakun_joyner_1984(amplitude_mm: float, hypocentral_distance_km: float) -> float:
    # Bakun & Joyner (1984), central/northern California: -logA0 = log10(r/100) + 0.00301*(r-100) + 3
    # (geometric-spreading exponent n=1.0, anelastic term K=0.00301 km^-1).
    return (math.log10(amplitude_mm)
            + 1.000 * math.log10(hypocentral_distance_km / 100.0)
            + 0.00301 * (hypocentral_distance_km - 100.0) + 3.0)


# Registry of implemented -logA0 relations, selected by magnitude.attenuation_relation.
ATTENUATION_RELATIONS = {
    "hutton_boore_1987": hutton_boore_1987,
    "bakun_joyner_1984": bakun_joyner_1984,
}


HORIZONTAL_AMPLITUDE_METHODS = ("mean", "max", "vector")


def _horizontal_amplitude(first: np.ndarray, second: np.ndarray, method: str = "mean") -> float:
    # Per-component zero-to-peak amplitude, then combine. Simulated Wood-Anderson traces are
    # in metres; the * 1000 converts the combined amplitude to millimetres for -logA0.
    peak_first = float(np.ptp(first)) / 2.0
    peak_second = float(np.ptp(second)) / 2.0
    if method == "mean":
        amplitude = (peak_first + peak_second) / 2.0
    elif method == "max":
        amplitude = max(peak_first, peak_second)
    elif method == "vector":
        count = min(first.size, second.size)
        amplitude = float(np.max(np.sqrt(first[:count] ** 2 + second[:count] ** 2)))
    else:
        raise ValueError(f"unknown horizontal_amplitude_method {method!r}; "
                         f"choose from {list(HORIZONTAL_AMPLITUDE_METHODS)}")
    return float(amplitude * 1000.0)


def _robust_station_summary(values: list[tuple[str, float]], multiplier: float):
    if not values:
        return [], float("nan"), float("nan")
    magnitudes = np.asarray([value for _, value in values], dtype=float)
    median = float(np.median(magnitudes))
    mad = float(np.median(np.abs(magnitudes - median)))
    if len(values) >= 3 and mad > 0:
        limit = multiplier * 1.4826 * mad
        values = [item for item in values if abs(item[1] - median) <= limit]
        magnitudes = np.asarray([value for _, value in values], dtype=float)
        median = float(np.median(magnitudes))
        mad = float(np.median(np.abs(magnitudes - median)))
    return values, median, mad


def calculate_station_magnitude(event: Event, station: str, station_location,
                                inventory, config: dict):
    st_lat, st_lon = station_location
    epicentral = 111.19 * locations2degrees(event.latitude, event.longitude, st_lat, st_lon)
    distance = math.hypot(epicentral, event.depth_km)
    if not config["minimum_distance_km"] <= distance <= config["maximum_distance_km"]:
        raise ValueError("distance_outside_range")

    picks = event.picks[station]
    if "S" in picks:
        arrival = event.time + picks["S"]
    elif "P" in picks and config["allow_p_pick_fallback"]:
        delay = distance * (1.0 / config["fallback_vs_km_s"] - 1.0 / config["fallback_vp_km_s"])
        arrival = event.time + picks["P"] + delay
    else:
        raise ValueError("no_s_window")

    first_path, second_path = find_horizontal_pair(
        config["waveform_dir"], event.time, station, config["horizontal_component_pairs"])
    if first_path is None:
        raise FileNotFoundError("horizontal_pair_missing")

    signal_start = arrival - config["signal_start_before_s"]
    signal_end = signal_start + config["signal_window_s"]
    noise_end = signal_start - config["noise_gap_s"]
    noise_start = noise_end - config["noise_window_s"]
    traces = []
    for path in (first_path, second_path):
        stream = read(str(path), starttime=noise_start, endtime=signal_end)
        if not stream:
            raise ValueError("empty_waveform")
        trace = stream[0]
        trace.detrend("demean")
        trace.detrend("linear")
        trace.remove_response(
            inventory=inventory, output=config["response_output"],
            water_level=config["response_water_level"], pre_filt=config["response_prefilter_hz"],
        )
        paz_wa = {**PAZ_WA, "sensitivity": config["wood_anderson_gain"]}
        trace.simulate(paz_remove=None, paz_simulate=paz_wa, taper=True, taper_fraction=0.02)
        traces.append(trace)

    noise = [trace.copy().trim(noise_start, noise_end).data for trace in traces]
    signal = [trace.copy().trim(signal_start, signal_end).data for trace in traces]
    if any(array.size < 2 for array in noise + signal):
        raise ValueError("window_not_covered")
    noise_rms = math.sqrt(float(np.mean(noise[0] ** 2) + np.mean(noise[1] ** 2)))
    signal_peak = max(float(np.max(np.abs(signal[0]))), float(np.max(np.abs(signal[1]))))
    snr = signal_peak / noise_rms if noise_rms > 0 else float("inf")
    if snr < config["minimum_snr"]:
        raise ValueError("snr_below_threshold")
    amplitude = _horizontal_amplitude(signal[0], signal[1], config["horizontal_amplitude_method"])
    if not np.isfinite(amplitude) or amplitude <= 0:
        raise ValueError("invalid_amplitude")
    attenuation = ATTENUATION_RELATIONS[config["attenuation_relation"]]
    return attenuation(amplitude, distance), snr, amplitude, distance


def calculate_event_magnitude(event: Event, stations: dict, inventory, config: dict):
    """Calculate one event independently so it can run in a worker process."""
    values, measurements, failures = [], [], Counter()
    for station in sorted(event.picks):
        if station not in stations:
            failures["station_metadata_missing"] += 1
            continue
        try:
            magnitude, snr, amplitude, distance = calculate_station_magnitude(
                event, station, stations[station], inventory, config)
            values.append((station, magnitude))
            measurements.append({"event_id": event.event_id, "station": station,
                                 "magnitude": magnitude, "snr": snr,
                                 "amplitude_mm": amplitude, "distance_km": distance})
        except (FileNotFoundError, ValueError) as exc:
            failures[str(exc)] += 1
        except Exception as exc:  # ObsPy response errors are retained by type for diagnosis.
            failures[f"response_or_waveform:{type(exc).__name__}"] += 1
    kept, median, mad = _robust_station_summary(values, config["station_outlier_mad_multiplier"])
    kept_stations = {station for station, _ in kept}
    for measurement in measurements:
        measurement["used_in_event_magnitude"] = measurement["station"] in kept_stations
    nsta = len(kept)
    quality = "ok" if nsta >= config["minimum_stations"] else "insufficient_stations"
    result = {
        "mag": median if quality == "ok" else "", "mag_nsta": nsta,
        "mag_std": float(np.std([value for _, value in kept])) if kept else "",
        "mag_mad": mad if kept else "", "magnitude_quality": quality,
        "failure_counts": dict(failures),
    }
    return event.event_id, result, measurements, dict(failures)


_WORKER_STATIONS = None
_WORKER_INVENTORY = None
_WORKER_CONFIG = None


def _initialize_magnitude_worker(stations: dict, config: dict):
    """Load the StationXML once in each process rather than once per event."""
    global _WORKER_STATIONS, _WORKER_INVENTORY, _WORKER_CONFIG
    _WORKER_STATIONS = stations
    _WORKER_CONFIG = config
    _WORKER_INVENTORY = obspy.read_inventory(config["response_file"])


def _calculate_event_worker(event: Event):
    return calculate_event_magnitude(
        event, _WORKER_STATIONS, _WORKER_INVENTORY, _WORKER_CONFIG)


def load_locations(absolute_path: str | Path, relocate_dir: str | Path,
                   include_relocated: bool = False):
    locations = {}
    absolute_path = Path(absolute_path)
    if absolute_path.is_file():
        with absolute_path.open(encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                locations[int(row["idx"])] = {
                    "time": row["time"], "latitude": float(row["latitude"]),
                    "longitude": float(row["longitude"]), "depth_km": float(row["depth_km"]),
                    "x_m": "", "y_m": "", "z_m": "", "cluster": "",
                    "location_source": "absolute", "reloc_file": "",
                }
    reloc_path = Path(relocate_dir) / "outputs/EDD/tradouts/hypoDD.reloc"
    if include_relocated and reloc_path.is_file():
        for line in reloc_path.open(encoding="utf-8"):
            parts = line.split()
            if len(parts) != 18 and len(parts) < 24:
                continue
            event_id = int(parts[0])
            second = float(parts[15])
            timestamp = UTCDateTime(int(parts[10]), int(parts[11]), int(parts[12]),
                                    int(parts[13]), int(parts[14]), 0) + second
            locations[event_id] = {
                "time": timestamp.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                "latitude": float(parts[1]), "longitude": float(parts[2]),
                "depth_km": float(parts[3]), "x_m": float(parts[4]),
                "y_m": float(parts[5]), "z_m": float(parts[6]),
                "location_source": "relative", "reloc_file": reloc_path.name,
                "cluster": parts[23] if len(parts) >= 24 else parts[17],
            }
    return locations


def run(config: dict, relocate_dir: str | Path):
    if config["attenuation_relation"] not in ATTENUATION_RELATIONS:
        raise ValueError(
            f"unknown magnitude.attenuation_relation {config['attenuation_relation']!r}; "
            f"choose from {sorted(ATTENUATION_RELATIONS)}")
    if config["horizontal_amplitude_method"] not in HORIZONTAL_AMPLITUDE_METHODS:
        raise ValueError(
            f"unknown magnitude.horizontal_amplitude_method {config['horizontal_amplitude_method']!r}; "
            f"choose from {list(HORIZONTAL_AMPLITUDE_METHODS)}")
    if not (config["wood_anderson_gain"] > 0):
        raise ValueError("magnitude.wood_anderson_gain must be positive")
    output = Path(config["output_file"])
    output.parent.mkdir(parents=True, exist_ok=True)
    diagnostics_path = output.with_name("magnitude_diagnostics.json")
    stations_path = output.with_name("catalog_station_magnitudes.csv")
    events = load_events(config["phase_file"])
    locations = load_locations(
        config["absolute_catalog_file"], relocate_dir,
        include_relocated=bool(config.get("relocated_only", False)),
    )
    input_event_count = len(events)
    if config.get("relocated_only", False):
        relocated_events = []
        for event in events:
            location = locations.get(event.event_id, {})
            if location.get("location_source") != "relative":
                continue
            # Magnitude windows and hypocentral distances must use the relocated
            # origin, not merely write relocated coordinates to the final CSV.
            event.time = UTCDateTime(location["time"])
            event.latitude = location["latitude"]
            event.longitude = location["longitude"]
            event.depth_km = location["depth_km"]
            relocated_events.append(event)
        events = relocated_events
        if not events:
            raise RuntimeError("relocated_only=true but no relocated events were found")
        print(f"magnitude selection: {len(events)}/{input_event_count} relocated events", flush=True)
    stations = load_stations(config["station_file"])
    inventory = obspy.read_inventory(config["response_file"])
    waveform_stations = waveform_horizontal_station_keys(
        config["waveform_dir"], config["horizontal_component_pairs"])

    try:
        coverage = validate_response_coverage(
            events, inventory, config["response_minimum_station_coverage"], waveform_stations)
    except RuntimeError as exc:
        phase_stations = {station for event in events for station in event.picks}
        required = sorted(phase_stations & waveform_stations)
        available = inventory_station_keys(inventory)
        coverage = {
            "status": "failed", "error": str(exc), "required_station_count": len(required),
            "covered_station_count": len(set(required) & available),
            "station_coverage_fraction": (len(set(required) & available) / len(required)
                                          if required else 0.0),
            "minimum_required_fraction": config["response_minimum_station_coverage"],
            "missing_stations": sorted(set(required) - available),
            "phase_stations_without_horizontal_waveforms": sorted(phase_stations - waveform_stations),
        }
        diagnostics_path.write_text(json.dumps(coverage, indent=2, ensure_ascii=False), encoding="utf-8")
        raise

    results, measurements, failure_totals = {}, [], Counter()

    def collect(iterator):
        for number, (event_id, result, event_measurements, failures) in enumerate(iterator, 1):
            results[event_id] = result
            measurements.extend(event_measurements)
            failure_totals.update(failures)
            if number % 25 == 0 or number == len(events):
                print(f"magnitude: {number}/{len(events)} events", flush=True)

    workers = min(int(config.get("workers", 1)), len(events))
    print(f"magnitude workers: {workers}", flush=True)
    if workers == 1:
        collect(calculate_event_magnitude(event, stations, inventory, config) for event in events)
    else:
        with ProcessPoolExecutor(
                max_workers=workers,
                initializer=_initialize_magnitude_worker,
                initargs=(stations, config)) as executor:
            collect(executor.map(_calculate_event_worker, events, chunksize=1))

    fields = ["id", "time", "latitude", "longitude", "depth_km", "x_m", "y_m", "z_m",
              "mag", "mag_nsta", "mag_std", "mag_mad", "magnitude_quality",
              "location_source", "cluster", "reloc_file"]
    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for event in events:
            location = locations.get(event.event_id, {
                "time": event.time.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                "latitude": event.latitude, "longitude": event.longitude,
                "depth_km": event.depth_km, "x_m": "", "y_m": "", "z_m": "",
                "location_source": "phase", "cluster": "", "reloc_file": "",
            })
            writer.writerow({"id": event.event_id, **location,
                             **{key: value for key, value in results[event.event_id].items()
                                if key != "failure_counts"}})
    with stations_path.open("w", newline="", encoding="utf-8") as stream:
        fields = ["event_id", "station", "magnitude", "snr", "amplitude_mm", "distance_km",
                  "used_in_event_magnitude"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(measurements)
    diagnostics = {
        "status": "complete", "response_coverage": coverage, "event_count": len(events),
        "input_event_count": input_event_count,
        "relocated_only": bool(config.get("relocated_only", False)),
        "events_with_magnitude": sum(value["mag"] != "" for value in results.values()),
        "station_measurement_count": len(measurements), "failure_counts": dict(failure_totals),
        "parameters": {key: config[key] for key in (
            "attenuation_relation", "horizontal_amplitude_method", "wood_anderson_gain",
            "minimum_snr", "minimum_stations", "minimum_distance_km",
            "maximum_distance_km", "signal_window_s", "noise_window_s", "workers")},
    }
    diagnostics_path.write_text(json.dumps(diagnostics, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"magnitude catalog: {output} ({diagnostics['events_with_magnitude']}/{len(events)} with ML)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, help="Resolved pyquakeloc YAML configuration")
    args = parser.parse_args()
    config_path = Path(args.config)
    full = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    run(full["magnitude"], full["relocate"]["work_dir"])


if __name__ == "__main__":
    main()
