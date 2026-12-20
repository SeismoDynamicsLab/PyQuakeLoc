#!/usr/bin/env python3
"""Prepare hypoDD station.dat and phase.dat files from association outputs.

Station rows: STA LAT LON, with STA limited to A7.
Event headers: # YR MO DY HR MN SC LAT LON DEP MAG EH EZ RMS ID.
Observation rows: STA TT WGHT PHA.
Station sources include SAC, CSV, FDSN and JSON."""

import os
import glob
import json
import logging
import numpy as np
import pandas as pd
from pathlib import Path

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')

# ══════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════
ROOT = Path(os.environ.get("SEISLOC_ROOT", Path(__file__).resolve().parents[2]))
CATALOG_CSV = os.environ.get("SEISLOC_ASSOC_CATALOG", str(ROOT / "output/3_associate/catalog_merged.csv"))
ASSIGN_CSV = os.environ.get("SEISLOC_ASSOC_ASSIGNMENTS", str(ROOT / "output/3_associate/assignments_merged.csv"))

STATION_SOURCE = "sac"
SAC_DIR = os.environ.get("SEISLOC_WAVEFORM_DIR", str(ROOT / "Data/raw_waveform_sac"))
STA_CSV   = r""
JSON_DIR  = r""
FDSN_NET  = ""; FDSN_DATE = ""; FDSN_PROV = ""  # Retained for compatibility; not used here.

# Assignment times are seconds since the corresponding UTC midnight.
# Do not infer the time base from the first pick; that removes its travel time.
USE_DATE_MIDNIGHT_BEGIN = True

RELOCATE_DIR = Path(os.environ.get("SEISLOC_RELOCATE_DIR", ROOT / "output/5_relocate"))
OUT_PHASE = str(RELOCATE_DIR / "datas/phase.dat")
OUT_STA = str(RELOCATE_DIR / "datas/station.dat")
# ══════════════════════════════════════════════════════════════


# Normalize NET.STA to the legacy A7 station field.
def norm_sta(name):
    """Extract NET.STA and apply the legacy seven-character station limit."""
    s = ".".join(str(name).strip().split(".")[:2])
    return s[:7]  # hypoDD station names are limited to seven characters.


def validate_station_names(names):
    normalized = {}
    for name in names:
        physical = ".".join(str(name).strip().split(".")[:2])
        key = norm_sta(name)
        previous = normalized.setdefault(key, physical)
        if previous != physical:
            raise ValueError(
                f"hypoDD A7 station collision: {previous!r} and {physical!r} both map to {key!r}"
            )



def load_stations_sac(sac_dir):
    from obspy import read
    table = {}
    sac_files = sorted(glob.glob(os.path.join(sac_dir, "**", "*.sac"), recursive=True))
    if not sac_files:
        logging.warning(f"  未找到 SAC 文件: {sac_dir}")
    for f in sac_files:
        try:
            s = read(f, headonly=True)[0].stats
            h = getattr(s, 'sac', None)
            if h is None: continue
            lat, lon = getattr(h, 'stla', -12345), getattr(h, 'stlo', -12345)
            if lat == -12345 or lon == -12345: continue
            key = norm_sta(f"{s.network.strip()}.{s.station.strip()}")
            if key not in table:
                table[key] = (float(lat), float(lon))
        except Exception:
            continue
    return table

def load_stations_csv(path):
    df = pd.read_csv(path)
    col = 'id' if 'id' in df.columns else 'station_id'
    return {norm_sta(r[col]): (float(r['latitude']), float(r['longitude'])) for _, r in df.iterrows()}

def load_stations_fdsn(net, date, prov):
    from obspy.clients.fdsn import Client; from obspy import UTCDateTime
    inv = Client(prov).get_stations(network=net, starttime=UTCDateTime(date),
                                    endtime=UTCDateTime(date)+86400, level="station")
    return {norm_sta(f"{n.code}.{s.code}"): (s.latitude, s.longitude) for n in inv for s in n}

def load_stations_json(jdir):
    table = {}
    for jf in Path(jdir).glob("*.json"):
        key = norm_sta(jf.stem.strip().upper())
        try:
            info = json.load(open(jf))
            table[key] = (float(info["latitude"]), float(info["longitude"]))
        except Exception: continue
    return table

def load_stations(source):
    logging.info(f"加载台站 ({source})")
    if source == "sac":    t = load_stations_sac(SAC_DIR)
    elif source == "csv":  t = load_stations_csv(STA_CSV)
    elif source == "fdsn": t = load_stations_fdsn(FDSN_NET, FDSN_DATE, FDSN_PROV)
    elif source == "json": t = load_stations_json(JSON_DIR)
    else: raise ValueError(source)
    logging.info(f"  {len(t)} 个台站")
    return t


# Keep the best observation per event, physical station and phase.
def dedup_assignments(ass):
    ass = ass.copy()
    ass['net_sta'] = ass['station'].apply(norm_sta)

    if 'residual' in ass.columns:
        ass['abs_res'] = ass['residual'].abs().fillna(999)
    else:
        ass['abs_res'] = 0.0

    idx = ass.groupby(['event_idx', 'net_sta', 'phase'])['abs_res'].idxmin()
    deduped = ass.loc[idx].copy()

    logging.info(f"  去重: {len(ass)} → {len(deduped)} picks")
    return deduped


# Convert supported origin-time formats to a common representation.
def prepare_catalog(catalog):
    """Normalize catalog origins into origin_dt and origin_rel columns.

Strings represent absolute UTC timestamps; numeric values represent
relative seconds and require a separate daily time base."""
    cat = catalog.copy()

    if cat['time'].dtype == 'object':
        # Absolute UTC timestamp.
        cat['origin_dt'] = pd.to_datetime(cat['time'], utc=True)
    else:
        # Use a synthetic date when only relative seconds are available.
        logging.warning("  catalog.time 为相对秒, 需手动设置 begin_time")
        raise ValueError("catalog.time 是相对秒, 请设置 BEGIN_TIME 或使用绝对时间的 catalog")

    return cat


def detect_begin_time_per_day(catalog, assignments):
    """Infer a separate picker time base for each date; return date-to-epoch mappings."""
    cat = catalog.copy()
    cat['origin_dt'] = pd.to_datetime(cat['time'], utc=True)
    cat['origin_epoch'] = cat['origin_dt'].astype(np.int64) / 1e9

    day_begin = {}
    for date_str in sorted(cat['date'].unique()):
        if USE_DATE_MIDNIGHT_BEGIN:
            be = pd.Timestamp(str(date_str), tz='UTC').timestamp()
            day_begin[str(date_str)] = be
            logging.info(f"  {date_str} begin_time = {pd.Timestamp(be, unit='s', tz='UTC')}")
            continue

        day_cat = cat[cat['date'] == date_str]
        day_ass = assignments[assignments['date'] == date_str]

        estimates = []
        for evid in day_cat.index[:min(20, len(day_cat))]:
            ev_origin = day_cat.loc[evid, 'origin_epoch']
            ev_picks = day_ass[day_ass['event_idx'] == evid]
            if len(ev_picks) == 0:
                continue
            min_pt = ev_picks['time'].min()
            estimates.append(ev_origin - min_pt)

        if estimates:
            be = np.median(estimates)
            be = round(be / 60) * 60  # Round the inferred origin down to a minute.
            day_begin[str(date_str)] = be
            logging.info(f"  {date_str} begin_time = {pd.Timestamp(be, unit='s', tz='UTC')}")
        else:
            logging.warning(f"  {date_str} 无法推断 begin_time!")

    return day_begin



def write_station_dat(sta_table, out_path):
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    if not sta_table:
        raise RuntimeError("台站表为空，停止写 station.dat，避免生成空文件。")
    n = 0
    with open(out_path, "w") as f:
        for sta in sorted(sta_table):
            lat, lon = sta_table[sta]
            if lat == 0 and lon == 0:
                continue
            # Free-format station rows: STA LAT LON; STA is A7.
            f.write(f"{sta:<7s} {lat:.4f} {lon:.4f}\n")
            n += 1
    logging.info(f"✅ station.dat → {out_path} ({n} 台站)")



def write_phase_dat(catalog, assignments, sta_table, out_path, day_begin_map):
    """Write hypoDD event headers and STA TT WGHT PHA observations.

Travel time is the absolute pick time minus the event origin.
Convert relative picks using the time base for their event date."""
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    if not sta_table:
        raise RuntimeError("台站表为空，停止写 phase.dat，避免生成空文件。")

    cat = catalog.copy()
    cat['origin_dt'] = pd.to_datetime(cat['time'], utc=True)
    cat['origin_epoch'] = cat['origin_dt'].astype(np.int64) / 1e9

    n_ev = 0
    n_ph = 0
    n_skip_nobegin = 0
    sta_used = set()

    with open(out_path, "w") as fp:
        for evid in cat.index:
            ev = cat.loc[evid]
            picks = assignments[assignments['event_idx'] == evid]
            if len(picks) == 0:
                continue

            # Select the time base for the event date.
            date_str = str(ev['date'])
            if date_str not in day_begin_map:
                n_skip_nobegin += 1
                continue
            day_begin_epoch = day_begin_map[date_str]
            origin_epoch = ev['origin_epoch']

            dt = ev['origin_dt']
            sec = dt.second + dt.microsecond / 1e6

            # Collect valid observations before writing an event header.
            valid_picks = []
            for _, pk in picks.iterrows():
                pha = str(pk['phase']).strip().upper()
                if pha not in ('P', 'S'):
                    continue

                sta = pk['net_sta']
                if sta not in sta_table:
                    continue

                # Absolute pick time equals the daily time base plus relative seconds.
                pick_abs_epoch = day_begin_epoch + float(pk['time'])
                # TT = pick_abs - origin_abs
                tt = pick_abs_epoch - origin_epoch

                if tt < 0 or tt > 200:
                    continue

                
                wght = 1.0
                if 'residual' in pk.index:
                    try:
                        r = float(pk['residual'])
                        if np.isfinite(r):
                            wght = max(0.01, 1.0 - abs(r) / 5.0)
                    except Exception:
                        pass

                valid_picks.append((sta, tt, wght, pha))

            if not valid_picks:
                continue

            # Write an event header only when valid observations exist.
            fp.write(
                f"# {dt.year:4d} {dt.month:2d} {dt.day:2d} "
                f"{dt.hour:2d} {dt.minute:2d} {sec:7.4f}  "
                f"{ev['latitude']:.4f} {ev['longitude']:.4f} "
                f"{ev['depth_km']:.2f} "
                f"0.0 0.0 0.0 0.0 {evid:9d}\n"
            )

            for sta, tt, wght, pha in valid_picks:
                fp.write(f"{sta:<7s} {tt:7.3f} {wght:5.2f} {pha}\n")
                n_ph += 1
                sta_used.add(sta)

            n_ev += 1

    if n_skip_nobegin:
        logging.warning(f"  {n_skip_nobegin} 事件因日期无 begin_time 被跳过")
    if n_ev == 0 or n_ph == 0:
        raise RuntimeError("phase.dat 没有有效事件或相位，请检查台站名匹配和 begin_time。")
    logging.info(f"✅ phase.dat → {out_path}")
    logging.info(f"   {n_ev} 事件, {n_ph} 相位, {len(sta_used)} 台站")
    return sta_used



def diagnose():
    
    sta_file = set()
    with open(OUT_STA) as f:
        for line in f:
            p = line.strip().split()
            if p: sta_file.add(p[0])

    
    sta_phase = set()
    n_ev = 0
    tts = []
    with open(OUT_PHASE) as f:
        for line in f:
            if line.startswith('#'):
                n_ev += 1
            else:
                p = line.strip().split()
                if len(p) >= 4:
                    sta_phase.add(p[0])
                    try: tts.append(float(p[1]))
                    except: pass

    matched = sta_phase & sta_file
    missing = sta_phase - sta_file

    logging.info(f"\n🔍 格式检查:")
    logging.info(f"   phase.dat:   {n_ev} 事件, {len(tts)} 相位, {len(sta_phase)} 台站")
    logging.info(f"   station.dat: {len(sta_file)} 台站")
    logging.info(f"   匹配: {len(matched)}")

    if missing:
        logging.error(f"   ❌ phase 有但 station 无: {missing}")
    if len(matched) == 0:
        logging.error(f"   ❌ 完全不匹配!")

    
    long = [s for s in (sta_phase | sta_file) if len(s) > 7]
    if long:
        logging.warning(f"   ⚠️ 台站名 >7 字符 (超 A7): {long}")

    
    if tts:
        tts = np.array(tts)
        logging.info(f"\n📊 走时统计:")
        logging.info(f"   范围: {tts.min():.2f} ~ {tts.max():.2f} s")
        logging.info(f"   中位数: {np.median(tts):.2f} s")
        n_neg = (tts < 0).sum()
        n_big = (tts > 100).sum()
        if n_neg: logging.warning(f"   ⚠️ {n_neg} 条负走时!")
        if n_big: logging.warning(f"   ⚠️ {n_big} 条走时 >100s!")

    
    logging.info(f"\n📄 phase.dat 前15行:")
    with open(OUT_PHASE) as f:
        for i, line in enumerate(f):
            if i >= 15: break
            logging.info(f"   {line.rstrip()}")



if __name__ == "__main__":
    logging.info("=" * 55)
    logging.info("PyOcto → hypoDD 格式转换 (通用版)")
    logging.info("=" * 55)

    
    sta_table = load_stations(STATION_SOURCE)

    
    cat = pd.read_csv(CATALOG_CSV)
    if 'idx' in cat.columns:
        cat = cat.set_index('idx')
    ass = pd.read_csv(ASSIGN_CSV)
    validate_station_names(ass['station'].dropna().unique())
    ass['net_sta'] = ass['station'].apply(norm_sta)
    ass = dedup_assignments(ass)
    logging.info(f"  catalog: {len(cat)} 事件, assignments: {len(ass)} 条")

    
    day_begin_map = detect_begin_time_per_day(cat, ass)

    # 4. phase.dat
    sta_used = write_phase_dat(cat, ass, sta_table, OUT_PHASE, day_begin_map)

    # 5. station.dat
    sta_final = {k: v for k, v in sta_table.items() if k in sta_used}
    write_station_dat(sta_final, OUT_STA)

    
    diagnose()

    logging.info(f"\n✅ 完成!")
