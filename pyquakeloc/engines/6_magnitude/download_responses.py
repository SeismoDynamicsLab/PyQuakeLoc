#!/usr/bin/env python3
"""Download response-level StationXML for channels present in daily SAC files."""

import argparse
import os
from collections import defaultdict
from pathlib import Path

from obspy import Inventory, UTCDateTime
from obspy.clients.fdsn import Client


def waveform_contract(root: Path):
    stations = defaultdict(set)
    dates = []
    for path in root.glob("*/*.[sS][aA][cC]"):
        parts = path.name.split(".")
        if len(parts) < 6:
            continue
        date, network, station, location, channel = parts[:5]
        if len(date) == 8 and channel[-1:].upper() in {"E", "N", "1", "2"}:
            stations[network].add(station)
            dates.append(date)
    if not dates or not stations:
        raise RuntimeError(f"No horizontal daily SAC channels found below {root}")
    start = UTCDateTime(min(dates))
    end = UTCDateTime(max(dates)) + 86400
    return stations, start, end


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--waveform-dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--provider", default="NCEDC")
    args = parser.parse_args()

    stations, start, end = waveform_contract(Path(args.waveform_dir))
    inventory = Inventory(networks=[], source=f"{args.provider} FDSN response download")
    client = Client(args.provider, timeout=120)
    for network, codes in sorted(stations.items()):
        print(f"requesting {network}: {len(codes)} stations, {start.date} to {end.date}", flush=True)
        response = client.get_stations(
            network=network, station=",".join(sorted(codes)), location="*",
            channel="BH?,HH?,EH?,HN?", starttime=start, endtime=end,
            level="response",
        )
        inventory += response

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    inventory.write(str(temporary), format="STATIONXML", validate=True)
    os.replace(temporary, output)
    station_count = sum(len(network) for network in inventory)
    channel_count = sum(len(station) for network in inventory for station in network)
    print(f"wrote {output}: {station_count} stations, {channel_count} channel epochs")


if __name__ == "__main__":
    main()
