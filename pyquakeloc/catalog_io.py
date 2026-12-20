"""Explicit catalogs, station identities and legacy ph2dt input formats."""
from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd

from pyquakeloc.contracts import atomic_json, dates


def read_stations(config):
    by_day = {}
    for date in dates(config):
        path = Path(config['absolute']['stations_dir']) / date / 'station.dat'
        table = {}
        if path.exists():
            for line in path.read_text().splitlines():
                fields = line.split()
                if len(fields) >= 3:
                    table[fields[0]] = tuple(map(float, fields[1:3]))
        by_day[date] = table
    return by_day


def station_aliases(names):
    """Keep legal identities; use collision-free reversible aliases for longer ones."""
    names = sorted(set(names))
    aliases = {name: name for name in names if len(name) <= 7 and len(name.split('.')) == 2}
    used = set(aliases.values())
    number = 0
    for name in names:
        if name in aliases:
            continue
        while True:
            if number >= 65536:
                raise ValueError('Too many stations for the legacy A7 alias space')
            alias = f'QL.{number:04X}'
            number += 1
            if alias not in used:
                break
        aliases[name] = alias
        used.add(alias)
    return aliases


def phase_header(event, origin, *, legacy=False):
    """Legacy parser expects SScc digits, while ML/CC expect floating seconds."""
    if legacy:
        origin = origin.round('10ms')
        second = f'{origin.second:02d}{origin.microsecond // 10000:02d}'
    else:
        second = f'{origin.second + origin.microsecond / 1e6:09.6f}'
    return (f"# {origin.year} {origin.month} {origin.day} {origin.hour} {origin.minute} {second} "
            f"{float(event.latitude):.8f} {float(event.longitude):.8f} "
            f"{float(event.depth_km):.5f} 0.0 0.0 0.0 0.0 {int(event.idx)}\n"), origin


def write_inputs(catalog, assignments, station_days, phase_path, station_path,
                 *, aliases=None, legacy=False, round_origin=False):
    """Translate absolute picks at the boundary; preserve event IDs and absolute arrival."""
    aliases = aliases or {}
    lines, station_table, event_count, phase_count = [], {}, 0, 0
    if catalog['idx'].duplicated().any():
        raise ValueError('Input catalog has duplicate event IDs')
    valid_ids = set(catalog['idx'].astype(int))
    assignments = assignments[assignments['event_idx'].isin(valid_ids)].copy()
    assignments['physical_station'] = assignments['station'].map(lambda s: '.'.join(str(s).split('.')[:2]))
    assignments['sort_residual'] = pd.to_numeric(assignments['residual'], errors='coerce').abs().fillna(float('inf'))
    assignments = assignments.sort_values('sort_residual', kind='stable').drop_duplicates(
        ['event_idx', 'physical_station', 'phase'])
    groups = {int(i): group for i, group in assignments.groupby('event_idx')}
    missing = []
    for event in catalog.itertuples():
        origin = pd.to_datetime(event.time, utc=True)
        if round_origin:
            origin = origin.round('10ms')
        header, rounded_origin = phase_header(event, origin, legacy=legacy)
        observations = []
        group = groups.get(int(event.idx))
        if group is None:
            continue
        for row in group.itertuples():
            station = row.physical_station
            date = str(row.date)
            coordinates = station_days.get(date, {}).get(station)
            if coordinates is None:
                missing.append((date, station))
                continue
            previous = station_table.get(station)
            if previous is not None and previous != coordinates:
                raise ValueError(f'Station {station} moved during this run; split the time interval')
            absolute = (pd.to_datetime(row.pick_time, utc=True)
                        if hasattr(row, 'pick_time') and pd.notna(row.pick_time)
                        else pd.Timestamp(date, tz='UTC') + pd.Timedelta(seconds=float(row.time)))
            travel_time = (absolute - rounded_origin).total_seconds()
            if row.phase not in {'P', 'S'} or not 0 <= travel_time <= 200:
                continue
            residual = float(row.residual)
            weight = max(0.01, 1 - abs(residual) / 5) if math.isfinite(residual) else 1.0
            name = aliases.get(station, station)
            observations.append(f'{name} {travel_time:.6f} {weight:.6f} {row.phase}\n')
            station_table[station] = coordinates
        if observations:
            lines.append(header)
            lines.extend(observations)
            event_count += 1
            phase_count += len(observations)
    if missing:
        raise ValueError(f'Assigned station metadata missing; examples: {sorted(set(missing))[:5]}')
    if len(catalog) and not event_count:
        raise ValueError('No valid observations remain after input conversion')
    for path, text in ((Path(phase_path), ''.join(lines)),
                       (Path(station_path), ''.join(
                           f'{aliases.get(name, name)} {lat:.8f} {lon:.8f}\n'
                           for name, (lat, lon) in sorted(station_table.items())))):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + '.tmp')
        temporary.write_text(text)
        temporary.replace(path)
    return {'events': event_count, 'phases': phase_count, 'stations': len(station_table)}


def prepare(config, *, relocation=False):
    source = (config['absolute']['output_file'] if config['absolute']['enabled']
              else config['relocate']['catalog_input'])
    catalog = pd.read_csv(source)
    assignments = pd.read_csv(config['relocate']['assignments_input'])
    stations = read_stations(config)
    work = Path(config['relocate']['work_dir'])
    if relocation:
        ids = sorted(set(catalog['idx'].astype(int)))
        event_ids = {value: value for value in ids if value > 0}
        next_id = max([0, *event_ids.values()]) + 1
        for value in ids:
            if value <= 0:
                event_ids[value] = next_id
                next_id += 1
        atomic_json(work / 'event_aliases.json', {
            'original_to_solver': event_ids,
            'solver_to_original': {alias: value for value, alias in event_ids.items()}})
        catalog = catalog.copy()
        catalog['idx'] = catalog['idx'].map(event_ids)
        assignments = assignments[assignments['event_idx'].isin(event_ids)].copy()
        assignments['event_idx'] = assignments['event_idx'].map(event_ids)
        names = {'.'.join(str(s).split('.')[:2]) for s in assignments['station']}
        aliases = station_aliases(names)
        atomic_json(work / 'station_aliases.json', {'physical_to_alias': aliases,
                    'alias_to_physical': {alias: name for name, alias in aliases.items()}})
        phase = Path(config['relocate']['phase_file'])
        station = Path(config['relocate']['station_file'])
        counts = write_inputs(catalog, assignments, stations, phase, station, aliases=aliases, round_origin=True)
        # Only ph2dt receives SScc. CC/ML keep floating seconds. Relative times
        # are recalculated against the rounded origin to keep arrival times fixed.
        legacy = work / 'phase_ph2dt.dat'
        write_inputs(catalog, assignments, stations, legacy, station, aliases=aliases, legacy=True)
        atomic_json(work / 'input_contract.json', {**counts, 'phase_file': str(phase),
                    'ph2dt_phase_file': str(legacy), 'time_precision_s': 0.01})
        return counts, aliases, legacy
    counts = write_inputs(catalog, assignments, stations, config['magnitude']['phase_file'],
                          config['magnitude']['station_file'])
    return counts


def solver_event_ids(config, frame, *, column='id', reverse=False):
    """Translate legacy positive-only solver IDs at file boundaries."""
    path = Path(config['relocate']['work_dir']) / 'event_aliases.json'
    if not path.exists() or frame.empty:
        return frame
    mapping = json.loads(path.read_text())['solver_to_original' if reverse else 'original_to_solver']
    result = frame.copy()
    result[column] = [int(mapping.get(str(int(value)), value)) for value in result[column]]
    return result
