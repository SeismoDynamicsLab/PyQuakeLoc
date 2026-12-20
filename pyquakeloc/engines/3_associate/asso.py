#!/usr/bin/env python3
"""PyOcto phase association with SAC, FDSN, JSON or station.dat metadata."""

import os
import json
import datetime
import logging
import gc
import time
import numpy as np
import pandas as pd
import pyocto
from pyproj import Proj
from pathlib import Path
from collections import defaultdict

from pick_utils import deduplicate_physical_station_picks


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(levelname)s %(message)s'
)

SL = Path(os.environ.get("SEISLOC_ROOT", Path(__file__).resolve().parents[2]))
SAC_BASE_DIR = Path(os.environ.get("SEISLOC_WAVEFORM_DIR", SL / "Data/raw_waveform_sac"))
PICKS_BASE_DIR = Path(os.environ.get("SEISLOC_PICK_DIR", SL / "Data/phasenet_output"))
OUT_BASE_DIR = Path(os.environ.get("SEISLOC_ASSOCIATE_DIR", SL / "output/3_associate"))
VEL_TT_DIR = Path(os.environ.get("SEISLOC_VELOCITY_MODEL", ""))

# All travel-time tables use depth below mean sea level. PyOcto applies its official
# surface-velocity extrapolation to receivers above the surface.
ELEVATION_SURFACE_VP = float(os.environ.get("SEISLOC_ASSOC_SURFACE_VP", "5.0"))
ELEVATION_SURFACE_VS = float(os.environ.get("SEISLOC_ASSOC_SURFACE_VS", "3.0"))

# Station metadata source, selected by associate.station_source.
# "sac": extract coordinates and elevations from SAC headers.
# "fdsn": query station metadata using the configured networks.
# "json": read station JSON files.
# "stationdat": read a whitespace-delimited station.dat file.
STATION_SOURCES = ("sac", "fdsn", "json", "stationdat")
STATION_SOURCE = os.environ.get("SEISLOC_ASSOC_STATION_SOURCE", "sac")
if STATION_SOURCE not in STATION_SOURCES:
    raise ValueError(
        f"unknown associate.station_source {STATION_SOURCE!r}; choose from {list(STATION_SOURCES)}")


STATION_JSON_DIR = Path(os.environ.get("SEISLOC_ASSOC_STATION_JSON_DIR") or (SL / "stations"))
STATION_DAT_FILE = Path(os.environ.get("SEISLOC_ASSOC_STATION_FILE") or (SL / "stations/station.dat"))
STATION_BANDS = [band for band in os.environ.get("SEISLOC_ASSOC_STATION_BANDS", "HH").split(",") if band]
# FDSN station query inherits the region's networks and the download provider.
FDSN_STATION_NETWORK = os.environ.get("SEISLOC_DOWNLOAD_NETWORKS") or "*"
FDSN_STATION_PROVIDER = os.environ.get("SEISLOC_DOWNLOAD_PROVIDER") or "NCEDC"
FDSN_STATION_CHANNEL = os.environ.get("SEISLOC_DOWNLOAD_CHANNELS") or "HH?,EH?"


EXPORT_STATION_DAT = True    # Export the station table after association.





def load_stations_from_sac(sac_dir: str, network_filter=None) -> pd.DataFrame:
    """Read SAC station coordinates and elevation.

Use KNETWK, KSTNM, KHOLE and the first two KCMPNM characters to
construct NET.STA.LOC.BAND identities matching picker station IDs.
STLA/STLO contain degrees and STEL contains elevation in meters."""
    from obspy import read

    import glob
    sac_files = sorted(
        glob.glob(os.path.join(sac_dir, "*.sac"))
        + glob.glob(os.path.join(sac_dir, "*.SAC"))
    )

    if not sac_files:
        raise FileNotFoundError(f"未找到 SAC 文件: {sac_dir}")

    station_dict = {}  # key: station_id → {lat, lon, elev}

    for sac_path in sac_files:
        try:
            st = read(sac_path, headonly=True)
            tr = st[0]
            stats = tr.stats

            net = getattr(stats, 'network', '').strip()
            sta = getattr(stats, 'station', '').strip()
            loc = getattr(stats, 'location', '').strip()
            cha = getattr(stats, 'channel', '').strip()

            sac_header = getattr(stats, 'sac', None)
            if sac_header is not None:
                lat = getattr(sac_header, 'stla', None)
                lon = getattr(sac_header, 'stlo', None)
                elev = getattr(sac_header, 'stel', 0.0)
            else:
                lat = getattr(stats, 'sac', {}).get('stla', None)
                lon = getattr(stats, 'sac', {}).get('stlo', None)
                elev = 0.0

            if lat is None or lon is None:
                continue
            if lat == -12345.0 or lon == -12345.0:
                logging.warning(f"  台站坐标未定义: {net}.{sta} in {os.path.basename(sac_path)}")
                continue

            if network_filter and net not in network_filter:
                continue

            # Elevation in meters; use zero when SAC leaves it undefined.
            if elev in (None, -12345.0):
                elev_m = 0.0
            else:
                elev_m = float(elev)

            band = cha[:2] if len(cha) >= 2 else cha
            station_id = f"{net}.{sta}.{loc}.{band}"

            if station_id not in station_dict:
                station_dict[station_id] = {
                    'id': station_id,
                    'longitude': float(lon),
                    'latitude': float(lat),
                    'elevation': elev_m,
                    'p_residual': 0.0,
                    's_residual': 0.0,
                    'network': net,
                    'station_name': sta,
                }

        except Exception as e:
            logging.warning(f"  读取失败: {os.path.basename(sac_path)} → {e}")
            continue

    if not station_dict:
        raise RuntimeError("未能从任何 SAC 文件中提取台站信息！请检查 SAC 头段是否包含 STLA/STLO。")

    df = pd.DataFrame(list(station_dict.values()))

    logging.info(f"✅ 从 SAC 头段提取台站: {len(df)} 个")
    logging.info(f"   台网: {df['network'].unique().tolist()}")
    logging.info(f"   纬度范围: {df['latitude'].min():.4f} ~ {df['latitude'].max():.4f}")
    logging.info(f"   经度范围: {df['longitude'].min():.4f} ~ {df['longitude'].max():.4f}")
    logging.info(f"   海拔范围: {df['elevation'].min():.0f} ~ {df['elevation'].max():.0f} m "
                 f"(中位 {df['elevation'].median():.0f} m)")

    return df[['id', 'longitude', 'latitude', 'elevation', 'p_residual', 's_residual']]



def load_stations_from_fdsn(network="*", start_time=None,
                            channel="HH?,EH?", provider="NCEDC") -> pd.DataFrame:
    """Query station metadata from the selected FDSN provider."""
    from obspy.clients.fdsn import Client
    from obspy import UTCDateTime

    client = Client(provider)
    if not start_time:
        raise ValueError("FDSN station loading requires start_time")
    t = UTCDateTime(start_time)

    inventory = client.get_stations(
        network=network,
        channel=channel,
        starttime=t,
        endtime=t + 86400,
        level="channel"
    )

    recs = []
    seen = set()
    for net_obj in inventory:
        for sta_obj in net_obj:
            for cha_obj in sta_obj:
                location = str(cha_obj.location_code or "").strip()
                band = str(cha_obj.code)[:2]
                station_id = f"{net_obj.code}.{sta_obj.code}.{location}.{band}"
                if station_id in seen:
                    continue
                seen.add(station_id)
                recs.append({
                    'id': station_id,
                    'longitude': sta_obj.longitude,
                    'latitude': sta_obj.latitude,
                    'elevation': sta_obj.elevation,
                    'p_residual': 0.0,
                    's_residual': 0.0,
                })

    df = pd.DataFrame(recs)
    logging.info(f"✅ FDSN ({provider}) 下载台站: {len(df)} 个")
    return df



def load_stations_from_json(station_dir: str) -> pd.DataFrame:
    """Read station JSON files from station_dir."""
    recs = []
    for fn in os.listdir(station_dir):
        if not fn.lower().endswith(".json"):
            continue
        path = os.path.join(station_dir, fn)
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        name = os.path.splitext(fn)[0].strip().upper()
        parts = name.split(".")
        if len(parts) == 2:
            net, sta = parts
            loc, band = "", "DH"
        elif len(parts) == 3:
            net, sta, third = parts
            loc, band = "", third[:2]
        elif len(parts) >= 4:
            net, sta = parts[0], parts[1]
            loc = parts[2]
            band = parts[3][:2]
        else:
            continue

        station_id = f"{net}.{sta}.{loc}.{band}"
        recs.append({
            "id": station_id,
            "longitude": float(data["longitude"]),
            "latitude": float(data["latitude"]),
            "elevation": 0.0,
            "p_residual": 0.0,
            "s_residual": 0.0,
        })

    df = pd.DataFrame(recs).drop_duplicates('id', keep='first')
    logging.info(f"✅ JSON 加载台站: {len(df)} 条")
    return df[['id', 'longitude', 'latitude', 'elevation', 'p_residual', 's_residual']]



def load_stations_from_dat(dat_file: str, bands=None,
                           default_elevation: float = 0.0) -> pd.DataFrame:
    """Read station.dat rows: NET.STA latitude longitude [elevation_m].

When bands are supplied, expand each physical station into
NET.STA..BAND identities. Otherwise retain NET.STA.
Use default_elevation when the optional elevation column is absent."""
    dat_path = Path(dat_file)
    if not dat_path.exists():
        raise FileNotFoundError(f"台站文件不存在: {dat_path}")

    recs = []
    seen = set()
    n_skipped = 0

    with open(dat_path, 'r', encoding='utf-8') as f:
        for line_no, raw_line in enumerate(f, 1):
            line = raw_line.strip().replace('\r', '')
            if not line or line.startswith('#'):
                continue

            parts = line.split()
            if len(parts) < 3:
                logging.warning(f"  station.dat 第{line_no}行格式异常 (字段不足3): {line}")
                n_skipped += 1
                continue

            name = parts[0].strip()
            try:
                lat = float(parts[1])
                lon = float(parts[2])
                elev = float(parts[3]) if len(parts) >= 4 else default_elevation
            except ValueError:
                logging.warning(f"  station.dat 第{line_no}行数值解析失败: {line}")
                n_skipped += 1
                continue

            # Validate geographic coordinates.
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                logging.warning(f"  station.dat 第{line_no}行坐标超限: lat={lat}, lon={lon}")
                n_skipped += 1
                continue

            # Parse the physical NET.STA identity.
            name_parts = name.split('.')
            if len(name_parts) >= 2:
                net = name_parts[0]
                sta = '.'.join(name_parts[1:])  # Accept NET.STA and extended SEED identifiers.
            else:
                net = ''
                sta = name

            if bands:
                # Expand one record for each configured channel band.
                for band in bands:
                    station_id = f"{net}.{sta}..{band}"
                    if station_id in seen:
                        continue
                    seen.add(station_id)
                    recs.append({
                        'id': station_id,
                        'longitude': lon,
                        'latitude': lat,
                        'elevation': elev,
                        'p_residual': 0.0,
                        's_residual': 0.0,
                    })
            else:
                # Keep NET.STA when no bands are requested.
                station_id = name
                if station_id in seen:
                    continue
                seen.add(station_id)
                recs.append({
                    'id': station_id,
                    'longitude': lon,
                    'latitude': lat,
                    'elevation': elev,
                    'p_residual': 0.0,
                    's_residual': 0.0,
                })

    if not recs:
        raise RuntimeError(f"未能从 {dat_path} 中读取到任何有效台站！")

    df = pd.DataFrame(recs)

    if n_skipped > 0:
        logging.warning(f"  跳过 {n_skipped} 行无效数据")

    logging.info(f"✅ station.dat 加载台站: {len(df)} 条 (来自 {len(seen)} 个台站)")
    logging.info(f"   纬度范围: {df['latitude'].min():.4f} ~ {df['latitude'].max():.4f}")
    logging.info(f"   经度范围: {df['longitude'].min():.4f} ~ {df['longitude'].max():.4f}")
    if bands:
        logging.info(f"   频带展开: {bands}")

    return df[['id', 'longitude', 'latitude', 'elevation', 'p_residual', 's_residual']]



def export_stations_to_dat(stations: pd.DataFrame, output_path: str,
                           with_elevation: bool = False):
    """Export unique physical stations as NET.STA latitude longitude [elevation_m].

Strip location and channel-band suffixes before deduplicating rows."""
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Drop location and band codes to recover the physical station.
    seen = {}
    for _, row in stations.iterrows():
        sid = row['id']
        parts = sid.split('.')

        if len(parts) >= 2:
            # "CI.ACP..BH" → "CI.ACP", "5B.1107" → "5B.1107"
            net_sta = f"{parts[0]}.{parts[1]}"
        else:
            net_sta = sid

        if net_sta not in seen:
            seen[net_sta] = row

    with open(out_path, 'w', encoding='utf-8') as f:
        for net_sta, row in sorted(seen.items()):
            lat = row['latitude']
            lon = row['longitude']
            if with_elevation and 'elevation' in row.index:
                elev = row['elevation']
                f.write(f"{net_sta}  {lat:.6f}  {lon:.6f}  {elev:.1f}\n")
            else:
                f.write(f"{net_sta}  {lat:.6f}  {lon:.6f}\n")

    logging.info(f"✅ 已导出台站文件: {out_path} ({len(seen)} 个台站)")



def load_stations(source="sac", **kwargs) -> pd.DataFrame:
    """Load station metadata using the configured SAC, FDSN, JSON or station.dat source."""
    source = source.lower().strip()

    if source == "sac":
        df = load_stations_from_sac(
            sac_dir=kwargs.get("sac_dir"),
            network_filter=kwargs.get("network_filter", None),
        )
    elif source == "fdsn":
        df = load_stations_from_fdsn(
            network=kwargs.get("network", "CI"),
            start_time=kwargs.get("start_time", "2024-02-12"),
            channel=kwargs.get("channel", "HH*,BH*,EH*,HN*"),
            provider=kwargs.get("provider", "SCEDC"),
        )
    elif source == "json":
        df = load_stations_from_json(
            station_dir=kwargs.get("station_dir", STATION_JSON_DIR),
        )
    elif source == "stationdat":
        df = load_stations_from_dat(
            dat_file=kwargs.get("dat_file", STATION_DAT_FILE),
            bands=kwargs.get("bands", None),
            default_elevation=kwargs.get("default_elevation", 0.0),
        )
    else:
        raise ValueError(
            f"未知台站来源: '{source}'\n"
            f"支持的选项: 'sac', 'fdsn', 'json', 'stationdat'"
        )

    logging.info(f"  台站 id 示例: {df['id'].values[:3].tolist()}")
    return df



def diagnose_station_pick_match(stations: pd.DataFrame, picks: pd.DataFrame):
    """Compare station identities against picker IDs to detect mismatched formats."""
    sta_ids = set(stations['id'].values)
    pick_ids = set(picks['station'].unique())

    matched = sta_ids & pick_ids
    only_in_stations = sta_ids - pick_ids
    only_in_picks = pick_ids - sta_ids

    logging.info(f"\n🔍 台站-Picks 匹配诊断:")
    logging.info(f"   台站表中: {len(sta_ids)} 个台站")
    logging.info(f"   Picks 中: {len(pick_ids)} 个台站")
    logging.info(f"   ✅ 匹配成功: {len(matched)} 个")

    if only_in_picks:
        logging.warning(f"   ⚠️ Picks 中有但台站表中无: {len(only_in_picks)} 个")
        samples = sorted(only_in_picks)[:5]
        logging.warning(f"      示例: {samples}")

    if only_in_stations:
        logging.info(f"   ℹ️ 台站表中有但无 picks: {len(only_in_stations)} 个 (正常)")

    if len(matched) == 0:
        logging.error("   ❌ 无任何匹配！请检查 station_id 格式。")
        logging.error(f"      台站表示例: {sorted(sta_ids)[:3]}")
        logging.error(f"      Picks 示例: {sorted(pick_ids)[:3]}")
        raise RuntimeError("台站与 picks 的 station_id 完全不匹配!")

    matched_picks = picks[picks['station'].isin(matched)]
    logging.info(f"   匹配 picks 数: {len(matched_picks)} / {len(picks)} "
                 f"({100*len(matched_picks)/len(picks):.1f}%)")

    return matched



def load_picks_table(picks_csv: str) -> tuple:
    """Read the common picks.csv format and return (picks_df, begin_time)."""
    df = pd.read_csv(picks_csv)

    df['station'] = df['station_id'].astype(str).str.strip()
    df['phase'] = df['phase_type'].astype(str).str.upper().str.strip()
    minimum_score = float(os.environ.get("SEISLOC_ASSOC_MIN_SCORE", "0"))
    if "phase_score" in df.columns:
        df = df[pd.to_numeric(df["phase_score"], errors="coerce") >= minimum_score]

    bt = pd.to_datetime(df['begin_time'], utc=True, errors='coerce')
    pt = pd.to_datetime(df['phase_time'], utc=True, errors='coerce')
    begin_time = bt.min()
    if pd.isna(begin_time):
        raise ValueError(f"picks.csv has no valid begin_time values: {picks_csv}")

    df["time"] = (pt - begin_time).dt.total_seconds()
    df = df[np.isfinite(df["time"])]
    df = df[(df["time"] >= 0.0) & (df["time"] < 24 * 3600)]

    if os.environ.get("SEISLOC_ASSOC_DEDUPLICATE_PICKS", "1") == "1":
        before = len(df)
        df = deduplicate_physical_station_picks(
            df, station_column="station", phase_column="phase",
            time_column="phase_time", score_column="phase_score",
            tolerance_s=float(os.environ.get(
                "SEISLOC_ASSOC_DUPLICATE_PICK_TOLERANCE_S", "0.3")))
        logging.info("物理台站近同时相拾取去重: %d → %d", before, len(df))

    picks = df[['station', 'phase', 'time']].copy()
    picks = picks[picks['phase'].isin(['P', 'S'])].reset_index(drop=True)
    if picks.empty:
        raise ValueError(f"picks.csv has no usable P/S picks after filtering: {picks_csv}")

    logging.info(f"✅ PhaseNet 拾取载入: {len(picks)} 条 "
                 f"(P: {(picks['phase']=='P').sum()}, S: {(picks['phase']=='S').sum()})")
    logging.info(f"   begin_time = {begin_time}")

    return picks, begin_time




REGION_CENTER_LAT = float(os.environ.get("SEISLOC_REGION_LAT", "0"))
REGION_CENTER_LON = float(os.environ.get("SEISLOC_REGION_LON", "0"))
SEARCH_RADIUS_KM = float(os.environ.get("SEISLOC_SEARCH_RADIUS_KM", "50"))



def build_associator() -> pyocto.OctoAssociator:

    dlat = SEARCH_RADIUS_KM / 111.0
    dlon = SEARCH_RADIUS_KM / (111.0 * np.cos(np.radians(REGION_CENTER_LAT)))
    search_lat = (REGION_CENTER_LAT - dlat, REGION_CENTER_LAT + dlat)
    search_lon = (REGION_CENTER_LON - dlon, REGION_CENTER_LON + dlon)

    _lat_hemi = 'N' if REGION_CENTER_LAT >= 0 else 'S'
    _lon_hemi = 'E' if REGION_CENTER_LON >= 0 else 'W'
    logging.info(f"   区域中心: {abs(REGION_CENTER_LAT):.3f}°{_lat_hemi}, "
                 f"{abs(REGION_CENTER_LON):.3f}°{_lon_hemi}")
    logging.info(f"   搜索半径: {SEARCH_RADIUS_KM} km")
    logging.info(f"   搜索区域: lat {search_lat}, lon {search_lon}")

    logging.info(
        "Receiver elevation: official PyOcto surface extrapolation "
        f"(Vp={ELEVATION_SURFACE_VP:.4f}, Vs={ELEVATION_SURFACE_VS:.4f} km/s)"
    )
    vel_model = pyocto.associator.VelocityModel1D(
        path=str(VEL_TT_DIR),
        tolerance=float(os.environ.get("SEISLOC_ASSOC_TOLERANCE_S", "1.0")),
        association_cutoff_distance=float(os.environ.get("SEISLOC_ASSOC_CUTOFF_KM", "100")),
        location_cutoff_distance=float(os.environ.get("SEISLOC_ASSOC_LOCATION_CUTOFF_KM", "100")),
        surface_p_velocity=ELEVATION_SURFACE_VP,
        surface_s_velocity=ELEVATION_SURFACE_VS,
    )

    # vel_model = pyocto.associator.VelocityModel0D(
    #     p_velocity=6.0,
    #     s_velocity=3.45,
    
    #     location_cutoff_distance=200,
    
    # )

    # Event depths are physical depths below mean sea level.
    z_real_min = float(os.environ.get("SEISLOC_ASSOC_DEPTH_MIN_KM", "0"))
    z_real_max = float(os.environ.get("SEISLOC_ASSOC_DEPTH_MAX_KM", "30"))
    assoc = pyocto.OctoAssociator.from_area(
        lat=search_lat,
        lon=search_lon,
        zlim=(z_real_min, z_real_max),

        time_before=float(os.environ.get("SEISLOC_ASSOC_TIME_BEFORE_S", "120")),
        time_slicing=float(os.environ.get("SEISLOC_ASSOC_TIME_SLICING_S", "300")),
        velocity_model=vel_model,

        n_picks=int(os.environ.get("SEISLOC_ASSOC_MIN_PICKS", "6")),
        n_p_picks=int(os.environ.get("SEISLOC_ASSOC_MIN_P_PICKS", "3")),
        n_s_picks=int(os.environ.get("SEISLOC_ASSOC_MIN_S_PICKS", "2")),
        n_p_and_s_picks=int(os.environ.get("SEISLOC_ASSOC_MIN_P_AND_S_STATIONS", "0")),

        min_node_size=float(os.environ.get("SEISLOC_ASSOC_MIN_NODE_KM", "5")),
        min_node_size_location=float(os.environ.get("SEISLOC_ASSOC_MIN_LOCATION_NODE_KM", "0.8")),
        pick_match_tolerance=float(os.environ.get("SEISLOC_ASSOC_PICK_MATCH_S", "1.0")),

        location_split_depth=int(os.environ.get("SEISLOC_ASSOC_SPLIT_DEPTH", "12")),
        location_split_return=int(os.environ.get("SEISLOC_ASSOC_SPLIT_RETURN", "8")),
        refinement_iterations=int(os.environ.get("SEISLOC_ASSOC_REFINEMENT_ITERATIONS", "8")),

        min_interevent_time=float(os.environ.get("SEISLOC_ASSOC_MIN_INTEREVENT_S", "3.0")),
        max_pick_overlap=int(os.environ.get("SEISLOC_ASSOC_MAX_PICK_OVERLAP", "4")),

        n_threads=int(os.environ.get("SEISLOC_ASSOC_THREADS", "8")),
        exponential_edt=True,
        edt_pick_std=float(os.environ.get("SEISLOC_ASSOC_EDT_PICK_STD_S", "0.8")),
        min_pick_fraction=float(os.environ.get("SEISLOC_ASSOC_MIN_PICK_FRACTION", "0.15")),

        # second_pass_overwrites={
        #     "n_picks": 6,
        #     "n_p_picks": 2,
        #     "n_s_picks": 1,
        #     "n_p_and_s_picks": 1,
        #     "pick_match_tolerance": 2.0,
        # },
    )

    logging.info("✅ OctoAssociator 构建完成")
    return assoc



def associate_and_save(picks: pd.DataFrame,
                       stations: pd.DataFrame,
                       assoc: pyocto.OctoAssociator,
                       begin_time,
                       out_dir: Path = None):
    """Associate picks and save physical mean-sea-level event depths."""

    stations_xy = assoc.transform_stations(stations)

    events, assignments = assoc.associate(picks, stations_xy)

    if len(events) == 0:
        logging.warning("⚠️ 未检测到任何事件")
        return

    events = assoc.transform_events(events)

    # PyOcto's n_p_and_s_picks means stations that have both phases; it is not
    # a general unique-station threshold. Enforce associate.pyocto.minimum_stations
    # explicitly on the returned assignments.
    if {"event_idx", "station"} <= set(assignments.columns):
        physical = assignments["station"].astype(str).map(
            lambda value: ".".join(value.split(".")[:2]))
        station_counts = physical.groupby(assignments["event_idx"]).nunique()
        minimum_stations = int(os.environ.get("SEISLOC_ASSOC_MIN_STATIONS", "1"))
        valid_ids = set(station_counts[station_counts >= minimum_stations].index)
        events = events[events["idx"].isin(valid_ids)].copy()
        assignments = assignments[assignments["event_idx"].isin(valid_ids)].copy()
        if events.empty:
            raise RuntimeError("PyOcto events did not pass the configured unique-station threshold")

    if "time" in events.columns:
        if np.issubdtype(events["time"].dtype, np.number):
            events["time"] = begin_time + pd.to_timedelta(events["time"], unit="s")
        else:
            events["time"] = pd.to_datetime(events["time"], utc=True)

    if "depth" in events.columns and "depth_km" not in events.columns:
        events = events.rename(columns={"depth": "depth_km"})
    elif "depth_km" not in events.columns and "z" in events.columns:
        events["depth_km"] = events["z"]

    logging.info(f"\n📊 关联结果:")
    logging.info(f"   事件总数: {len(events)}")
    logging.info(f"   拾取数范围: {events['picks'].min()}-{events['picks'].max()}")
    logging.info(f"   平均拾取: {events['picks'].mean():.1f}")
    logging.info(f"   深度范围: {events['depth_km'].min():.2f}-{events['depth_km'].max():.2f} km")

    cols = [c for c in ["idx", "time", "latitude", "longitude", "depth_km",
                        "x", "y", "z", "picks"] if c in events.columns]
    events[cols].to_csv(out_dir / "catalog_pyocto.csv", index=False)
    assignments.to_csv(out_dir / "assignments_pyocto.csv", index=False)

    logging.info(f"\n💾 结果已保存至: {out_dir}")



def process_one_date(date_str: str, station_df_cache: pd.DataFrame = None):
    """Associate observations and write outputs for one date."""
    t_total = time.time()

    SAC_DATA_DIR = SAC_BASE_DIR / date_str
    PHASENET_PICKS = PICKS_BASE_DIR / date_str / 'picks.csv'
    OUT_DIR = OUT_BASE_DIR / date_str

    # A failed or skipped rerun must never leave a previous run's catalog in place.
    for stale_name in ("catalog_pyocto.csv", "assignments_pyocto.csv", "station.dat"):
        stale = OUT_DIR / stale_name
        if stale.exists():
            stale.unlink()

    # Only the SAC source requires a daily waveform directory.
    if STATION_SOURCE == "sac" and not SAC_DATA_DIR.exists():
        raise FileNotFoundError(f"SAC 目录不存在: {SAC_DATA_DIR}")
    if not PHASENET_PICKS.exists():
        raise FileNotFoundError(f"picks.csv 不存在: {PHASENET_PICKS}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)

    logging.info("=" * 60)
    logging.info(f"PyOcto 震相关联 — {date_str}")
    logging.info("=" * 60)

    
    t0 = time.time()
    if station_df_cache is not None:
        station_df = station_df_cache.copy()
        logging.info(f"✅ 复用缓存台站: {len(station_df)} 个")
    else:
        STATION_KWARGS = {
            "sac": dict(sac_dir=SAC_DATA_DIR),
            "fdsn": dict(network=FDSN_STATION_NETWORK,
                         start_time=f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}",
                         channel=FDSN_STATION_CHANNEL,
                         provider=FDSN_STATION_PROVIDER),
            "json": dict(station_dir=STATION_JSON_DIR),
            "stationdat": dict(
                dat_file=STATION_DAT_FILE,
                bands=STATION_BANDS,
                default_elevation=0.0,
            ),
        }
        station_df = load_stations(STATION_SOURCE, **STATION_KWARGS.get(STATION_SOURCE, {}))
    logging.info(f"⏱️ 台站加载: {time.time()-t0:.1f}s")

    
    t0 = time.time()
    pick_df, begin_time = load_picks_table(str(PHASENET_PICKS))
    expected_begin = pd.Timestamp(date_str, tz="UTC")
    if abs((begin_time - expected_begin).total_seconds()) > 1.0:
        raise ValueError(
            f"Picker begin_time {begin_time} is not UTC midnight for {date_str}; "
            "downstream differential-time conversion requires daily UTC files"
        )
    logging.info(f"⏱️ Picks加载: {time.time()-t0:.1f}s")

    
    matched_ids = diagnose_station_pick_match(station_df, pick_df)

    station_df = station_df[station_df["id"].isin(matched_ids)].copy()
    logging.info(f"🧹 过滤后仅保留活跃台站: {len(station_df)} 个")

    pick_df = pick_df[pick_df["station"].isin(set(station_df["id"]))].copy()

    
    if EXPORT_STATION_DAT:
        export_stations_to_dat(
            station_df,
            output_path=OUT_DIR / "station.dat",
            with_elevation=True,
        )

    
    t0 = time.time()
    associator = build_associator()
    logging.info(f"⏱️ 构建关联器: {time.time()-t0:.1f}s")

    
    t0 = time.time()
    associate_and_save(pick_df, station_df, associator, begin_time, out_dir=OUT_DIR)
    logging.info(f"⏱️ 关联计算: {time.time()-t0:.1f}s")

    logging.info(f"⏱️ {date_str} 总耗时: {time.time()-t_total:.1f}s")

    
    del pick_df, station_df, associator
    gc.collect()


def merge_all_days():
    """Merge existing daily catalogs and assignments with globally unique event IDs."""
    expected_raw = os.environ.get("SEISLOC_EXPECTED_DATES", "")
    for merged_name in ("catalog_merged.csv", "assignments_merged.csv"):
        merged_path = OUT_BASE_DIR / merged_name
        if merged_path.exists():
            merged_path.unlink()
    expected_dates = {item for item in expected_raw.split(",") if item}
    if expected_dates:
        catalog_files = sorted(
            OUT_BASE_DIR / date / "catalog_pyocto.csv"
            for date in expected_dates
            if (OUT_BASE_DIR / date / "catalog_pyocto.csv").is_file()
        )
    else:
        catalog_files = sorted(OUT_BASE_DIR.glob("*/catalog_pyocto.csv"))

    if not catalog_files:
        raise RuntimeError("未找到当前配置日期范围内的任何 catalog_pyocto.csv")

    cat_dfs = []
    asgn_dfs = []

    for cat_f in catalog_files:
        date_tag = cat_f.parent.name
        asgn_f = cat_f.parent / "assignments_pyocto.csv"

        try:
            cat = pd.read_csv(cat_f)
            cat["date"] = date_tag
            cat_dfs.append(cat)
        except Exception as e:
            logging.warning(f"读取失败: {cat_f} → {e}")
            continue

        if asgn_f.exists():
            try:
                asgn = pd.read_csv(asgn_f)
                asgn["date"] = date_tag
                asgn_dfs.append(asgn)
            except Exception as e:
                logging.warning(f"读取失败: {asgn_f} → {e}")

    if not cat_dfs:
        logging.warning("⚠️ 无有效目录可合并")
        return

    # Merge daily catalogs and assign global event IDs.
    merged_cat = pd.concat(cat_dfs, ignore_index=True)
    merged_cat = merged_cat.sort_values("time").reset_index(drop=True)

    # Remove duplicate events using time, distance and depth together.
    dup_indices = set()
    if "latitude" in merged_cat.columns and "longitude" in merged_cat.columns:
        merged_cat["_t"] = pd.to_datetime(merged_cat["time"], utc=True)
        dup_mask = (
            (merged_cat["_t"].diff().dt.total_seconds().abs() < 2.0) &
            (merged_cat["latitude"].diff().abs() < 0.01) &
            (merged_cat["longitude"].diff().abs() < 0.01)
        )
        if "depth_km" in merged_cat.columns:
            dup_mask &= merged_cat["depth_km"].diff().abs() < 2.0
        n_dup = int(dup_mask.sum())
        if n_dup > 0:
            dup_rows = merged_cat[dup_mask]
            dup_indices = set(zip(dup_rows["date"], dup_rows["idx"]))
            merged_cat = merged_cat[~dup_mask].reset_index(drop=True)
            logging.info(f"   去除跨天重复: {n_dup} 个")
        merged_cat = merged_cat.drop(columns=["_t"])

    # Map (date, daily event ID) to the merged event ID.
    # Daily PyOcto IDs restart at zero.
    # Include the date in the key to prevent cross-day ID collisions.
    idx_map = dict(zip(
        zip(merged_cat["date"], merged_cat["idx"]),
        merged_cat.index,
    ))
    merged_cat["idx"] = merged_cat.index.astype(int)
    assert merged_cat["idx"].is_unique, "❌ 合并后 idx 不唯一, 合并逻辑有 bug"
    assert (merged_cat["idx"] == range(len(merged_cat))).all(), "❌ idx 不连续 0..N-1"

    if asgn_dfs:
        merged_asgn = pd.concat(asgn_dfs, ignore_index=True)
        keys = list(zip(merged_asgn["date"], merged_asgn["event_idx"]))

        if dup_indices:
            keep_mask = pd.Series(
                [k not in dup_indices for k in keys],
                index=merged_asgn.index,
            )
            merged_asgn = merged_asgn[keep_mask].reset_index(drop=True)
            keys = [k for k, keep in zip(keys, keep_mask) if keep]

        merged_asgn["event_idx"] = [idx_map.get(k, -1) for k in keys]
        merged_asgn = merged_asgn[merged_asgn["event_idx"] >= 0].reset_index(drop=True)

        asgn_path = OUT_BASE_DIR / "assignments_merged.csv"
        merged_asgn.to_csv(asgn_path, index=False)
        logging.info(f"📋 合并 assignments: {len(merged_asgn)} 条")
        logging.info(f"💾 已保存至: {asgn_path}")

    cat_path = OUT_BASE_DIR / "catalog_merged.csv"
    merged_cat.to_csv(cat_path, index=False)
    logging.info(f"\n📋 合并目录: {len(merged_cat)} 个事件, 来自 {len(cat_dfs)} 天")
    logging.info(f"   idx 范围: {merged_cat['idx'].min()} – {merged_cat['idx'].max()}  (唯一, 连续)")
    logging.info(f"💾 已保存至: {cat_path}")


if __name__ == '__main__':
    
    # python asso.py YYYYMMDD associates one day.
    # python asso.py --merge merges existing daily outputs.
    import argparse
    parser = argparse.ArgumentParser(description="PyOcto 单日关联 / 合并")
    parser.add_argument("date", nargs="?",
                        help="YYYYMMDD; 缺省时只做 --merge")
    parser.add_argument("--merge", action="store_true",
                        help="合并所有已存在的日次关联结果 (catalog_pyocto.csv) 为 catalog_merged.csv")
    args = parser.parse_args()

    if not args.date and not args.merge:
        parser.error("需提供 YYYYMMDD 或 --merge (或两者同时)")

    if args.date:
        if not (args.date.isdigit() and len(args.date) == 8):
            parser.error(f"日期格式错误: '{args.date}', 应为 YYYYMMDD")
        try:
            process_one_date(args.date, station_df_cache=None)
        except Exception as e:
            logging.error(f"❌ 处理 {args.date} 失败: {e}")
            raise

    if args.merge:
        merge_all_days()
