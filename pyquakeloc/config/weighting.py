"""Read native ph2dt and hypoDD parameter lines from the existing YAML file."""
from math import isfinite
from .common import ConfigError, STAGE_DIR, read_yaml


def _rows(text, name):
    if not isinstance(text, str):
        raise ConfigError(f'{name} must use native .inp text inside a YAML | block')
    rows = []
    for number, line in enumerate(text.splitlines(), 1):
        value = line.strip()
        if not value or value.startswith('*'):
            continue
        try:
            row = [float(v) for v in value.split()]
        except ValueError as exc:
            raise ConfigError(f'{name}, line {number}: expected space-separated numbers') from exc
        if not all(isfinite(v) for v in row):
            raise ConfigError(f'{name}, line {number}: all values must be finite')
        rows.append(row)
    return rows


def _integer(value, name, minimum=0):
    if value != int(value) or value < minimum:
        raise ConfigError(f'{name} must be an integer >= {minimum}')
    return int(value)


def parse_ph2dt(text):
    rows = _rows(text, 'relocate.hypodd.ph2dt')
    if len(rows) != 1 or len(rows[0]) != 7:
        raise ConfigError('ph2dt needs exactly seven values: MINWGHT MAXDIST MAXSEP MAXNGH MINLNK MINOBS MAXOBS')
    weight, distance, separation, neighbors, links, minimum, maximum = rows[0]
    if weight < 0 or distance <= 0 or separation <= 0:
        raise ConfigError('ph2dt MINWGHT must be nonnegative; MAXDIST and MAXSEP must be positive')
    integers = [_integer(v, name, 1) for v, name in zip(
        (neighbors, links, minimum, maximum), ('MAXNGH', 'MINLNK', 'MINOBS', 'MAXOBS'))]
    if minimum > maximum:
        raise ConfigError('ph2dt MINOBS cannot exceed MAXOBS')
    # The unchanged multi-method reader expects an eighth station-pair distance.
    # It is unused for event pairing; insert its existing value at the API boundary.
    return dict(min_weight=weight, max_distance_km=distance,
                max_event_separation_km=separation, max_station_separation_km=2.0,
                max_neighbors=integers[0], min_links=integers[1],
                min_observations_per_pair=integers[2], max_observations_per_pair=integers[3])


def parse_hypodd(text):
    rows = _rows(text, 'relocate.hypodd.control')
    if len(rows) < 5 or [len(row) for row in rows[:3]] != [3, 2, 3]:
        raise ConfigError('hypoDD starts with IDAT IPHA DIST; OBSCC OBSCT; ISTART ISOLV NSET')
    idat, ipha, distance = rows[0]
    obscc, obsct = rows[1]
    istart, isolv, nset = rows[2]
    for v, name, choices in [(idat, 'IDAT', (1, 2, 3)), (ipha, 'IPHA', (1, 2, 3)),
                             (istart, 'ISTART', (1, 2)), (isolv, 'ISOLV', (1, 2))]:
        if v not in choices:
            raise ConfigError(f'hypoDD {name} must be one of {choices}')
    nset = _integer(nset, 'NSET', 1)
    if distance <= 0:
        raise ConfigError('hypoDD DIST must be positive')
    obscc, obsct = _integer(obscc, 'OBSCC'), _integer(obsct, 'OBSCT')
    if len(rows) < nset + 4:
        raise ConfigError('hypoDD NSET does not match the weighting rows followed by CID')
    weights = rows[3:3 + nset]
    for i, row in enumerate(weights, 1):
        if len(row) != 10:
            raise ConfigError(f'hypoDD weighting row {i} needs 10 values: NITER WTCCP WTCCS WRCC WDCC WTCTP WTCTS WRCT WDCT DAMP')
        row[0] = _integer(row[0], 'NITER', 1)
        if any(row[k] < 0 for k in (1, 2, 5, 6, 9)):
            raise ConfigError('hypoDD phase weights and DAMP must be nonnegative')
    cidrow = rows[3 + nset]
    if len(cidrow) != 1:
        raise ConfigError('hypoDD expects a single CID after NSET weighting rows')
    cid = _integer(cidrow[0], 'CID')
    ids = [_integer(v, 'ID', 1) for row in rows[4 + nset:] for v in row]
    return dict(IDAT=int(idat), IPHA=int(ipha), DIST=distance, OBSCC=obscc, OBSCT=obsct,
                ISTART=int(istart), ISOLV=int(isolv), NSET=nset, WEIGHTING=weights, CID=cid, ID=ids)


def basic_hypodd_control(solver, use_cc):
    text = read_yaml(STAGE_DIR / 'relocate.yaml')['relocate']['hypodd']['control']
    lines = text.splitlines()
    indices = [i for i, line in enumerate(lines) if line.strip() and not line.lstrip().startswith('*')]
    fields = lines[indices[0]].split()
    fields[0] = '3' if use_cc else '2'
    lines[indices[0]] = ' '.join(fields)
    fields = lines[indices[2]].split()
    fields[1] = '1' if solver == 'svd' else '2'
    lines[indices[2]] = ' '.join(fields)
    return '\n'.join(lines) + '\n'
