#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Estimate location spread through within-pair observation resampling.

Resample dte.ct/dte.cc observations with replacement within each event pair,
run hypoDD with the existing solver inputs, and aggregate latitude, longitude,
depth and origin-time spread. Write event_errors.csv and the enriched catalog.
The sample count is selected by SL_NBOOT or SEISLOC_BOOTSTRAP_SAMPLES."""
import os, sys, subprocess, time, math
from datetime import datetime, timedelta, timezone
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(os.environ.get("SEISLOC_ROOT", Path(__file__).resolve().parents[2]))
RELOC_PKG  = ROOT / "engines/5_relocate"
RELOC_WORK = Path(os.environ.get("SEISLOC_BOOTSTRAP_RELOCATION_DIR",
                                 os.environ.get("SEISLOC_RELOCATE_DIR",
                                                ROOT / "output/5_relocate")))
DATAS_SRC  = RELOC_WORK / "datas"                       # Source phase, event, station and differential-time files.
INPUTS_PKG = RELOC_WORK / "inputs"                      # Inputs generated for this run.
CAT_FINAL = Path(os.environ.get("SEISLOC_BOOTSTRAP_CATALOG",
                                os.environ.get("SEISLOC_MAGNITUDE_OUTPUT",
                                               ROOT / "output/6_magnitude/catalog_final.csv")))
OUT_DIR = Path(os.environ.get("SEISLOC_BOOTSTRAP_OUTPUT", ROOT / "output/7_bootstrap"))
OUT_DIR.mkdir(parents=True, exist_ok=True)

BOOT_WORK   = RELOC_WORK / "bootstrap_work"             # Temporary solver workspace.
BOOT_DATAS  = BOOT_WORK / "datas"
BOOT_OUT    = BOOT_WORK / "outputs"
BOOT_INP    = BOOT_WORK / "run_bootstrap.inp"

NBOOT = int(os.environ.get("SEISLOC_BOOTSTRAP_SAMPLES", os.environ.get("SL_NBOOT", "30")))
PY = os.environ.get("SEISLOC_PYTHON", sys.executable)
SEED = int(os.environ.get("SEISLOC_BOOTSTRAP_SEED", os.environ.get("SL_BOOT_SEED", "42")))
rng   = np.random.default_rng(SEED)



def parse_dt(path):
    """Return event-pair headers, their observations, and any trailing blank line."""
    groups, hdr, obs = [], None, []
    for ln in Path(path).read_text().splitlines():
        if ln.startswith('#'):
            if hdr is not None:
                groups.append((hdr, obs))
            hdr, obs = ln, []
        elif ln.strip():
            obs.append(ln)
    if hdr is not None:
        groups.append((hdr, obs))
    return groups


def resample_dt(groups, rng):
    """Resample observations with replacement within each pair, preserving its header."""
    out = []
    for hdr, obs in groups:
        if not obs:
            out.append((hdr, []))
            continue
        idx = rng.integers(0, len(obs), size=len(obs))
        out.append((hdr, [obs[i] for i in idx]))
    return out


def write_dt(groups, path):
    with open(path, "w") as f:
        for hdr, obs in groups:
            f.write(hdr + "\n")
            for ln in obs:
                f.write(ln + "\n")



BOOT_WORK.mkdir(parents=True, exist_ok=True)
BOOT_DATAS.mkdir(exist_ok=True)
BOOT_OUT.mkdir(exist_ok=True)
for fn in ("phase.dat", "event.dat", "event.sel", "station.dat"):
    src = DATAS_SRC / fn; dst = BOOT_DATAS / fn
    if dst.exists() or dst.is_symlink(): dst.unlink()
    os.symlink(src, dst)

BOOT_INP.write_text(f"""*************************
* RUN.INP — pyquakeloc bootstrap 工作区
**************************
* Input File Folder
{INPUTS_PKG}
* Data File Folder
{BOOT_DATAS}
* Output Folder
{BOOT_OUT}
**************************
* reloctype
1
* fileout
0
* makedata
0
* HYPOINVERSE
0
**************************
* noiseswitch
0
* noisediff
0
* stdcc
0.001
* stdt
0.01
**************************
* nboot

* nplot

**************************
""")

ct_groups = parse_dt(DATAS_SRC / "dte.ct")
cc_path = DATAS_SRC / "dte.cc"
cc_groups = parse_dt(cc_path) if cc_path.exists() else []
print(f"[1/3] dte.ct 事件对 {len(ct_groups)}, dte.cc 事件对 {len(cc_groups)}")



def read_reloc(p):
    """Return locations with an absolute UTC timestamp (safe across midnight)."""
    out = {}
    for ln in Path(p).read_text().splitlines():
        q = ln.split()
        if len(q) < 16:
            continue
        try:
            eid = int(q[0]); lat = float(q[1]); lon = float(q[2]); dep = float(q[3])
            year, month, day = int(q[10]), int(q[11]), int(q[12])
            h = int(q[13]); m = int(q[14]); s = float(q[15])
            t = (datetime(year, month, day, h, m, tzinfo=timezone.utc)
                 + timedelta(seconds=s)).timestamp()
            out[eid] = (lat, lon, dep, t)
        except Exception:
            continue
    return out



print(f"[2/3] 跑 {NBOOT} 次 bootstrap (每次 hypoDD ~40s, 合计约 {NBOOT*40//60} 分钟)")
samples = {}                                # {id: list[(lat,lon,dep,t)]}
t0 = time.time()
n_ok = 0
RELOC_PATH = BOOT_OUT / "EDD" / "tradouts" / "hypoDD.reloc"
for it in range(1, NBOOT + 1):
    # Resample observations and write the trial data.
    write_dt(resample_dt(ct_groups, rng), BOOT_DATAS / "dte.ct")
    if cc_groups:
        write_dt(resample_dt(cc_groups, rng), BOOT_DATAS / "dte.cc")
    # Run hypoDD without regenerating differential times through ph2dt.
    if RELOC_PATH.exists():
        RELOC_PATH.unlink()
    r = subprocess.run(
        [PY, str(RELOC_PKG / "run.py"), str(BOOT_INP), "0", "1"],
        cwd=str(BOOT_WORK), text=True, capture_output=True, timeout=600,
    )
    if r.returncode != 0 or not RELOC_PATH.exists():
        print(f"  iter {it:3d} FAIL rc={r.returncode}  {(r.stderr or '')[-160:].strip()}")
        continue
    locs = read_reloc(RELOC_PATH)
    for eid, v in locs.items():
        samples.setdefault(eid, []).append(v)
    n_ok += 1
    el = time.time() - t0
    eta = el / it * (NBOOT - it)
    print(f"  iter {it:3d}/{NBOOT}  matched={len(locs)}  elapsed={el/60:.1f}min  ETA={eta/60:.1f}min")

print(f"[3/3] 聚合 σ  (有效迭代 {n_ok}/{NBOOT})")
if n_ok < 3:
    sys.exit("有效迭代过少, 终止")

# Aggregate trial locations by event.
rows = []
for eid, vs in sorted(samples.items()):
    a = np.array(vs)        # (n, 4) = lat, lon, dep, t
    if len(a) < 3:
        continue
    lat0 = a[:, 0].mean()
    KLAT = 111.32
    KLON = 111.32 * math.cos(math.radians(lat0))
    sx_km = a[:, 1].std(ddof=1) * KLON                  # Convert longitude spread to kilometers.
    sy_km = a[:, 0].std(ddof=1) * KLAT                  # Convert latitude spread to kilometers.
    sz_km = a[:, 2].std(ddof=1)                          # Depth spread in kilometers.
    st_s  = a[:, 3].std(ddof=1)                          # Origin-time spread in seconds.
    rows.append({
        "id": eid, "n_boot": len(a),
        "sigma_x_km": round(sx_km, 3), "sigma_y_km": round(sy_km, 3),
        "sigma_h_km": round(math.hypot(sx_km, sy_km), 3),
        "sigma_z_km": round(sz_km, 3), "sigma_t_s": round(st_s, 3),
        "p16_lat": round(np.percentile(a[:, 0], 16), 6),
        "p84_lat": round(np.percentile(a[:, 0], 84), 6),
        "p16_lon": round(np.percentile(a[:, 1], 16), 6),
        "p84_lon": round(np.percentile(a[:, 1], 84), 6),
        "p16_dep_km": round(np.percentile(a[:, 2], 16), 3),
        "p84_dep_km": round(np.percentile(a[:, 2], 84), 3),
    })
err = pd.DataFrame(rows)
err_path = OUT_DIR / "event_errors.csv"
err.to_csv(err_path, index=False)
print(f"  每事件误差 → {err_path}  ({len(err)} 事件)")

# Attach uncertainty statistics to the final catalog.
cat = pd.read_csv(CAT_FINAL)
merged = cat.merge(err[["id", "n_boot", "sigma_h_km", "sigma_z_km", "sigma_t_s"]],
                   on="id", how="left")
out_csv = OUT_DIR / "catalog_final_with_err.csv"
merged.to_csv(out_csv, index=False)
print(f"  含误差最终目录 → {out_csv}  ({len(merged)} 事件)")

if len(err):
    print(f"\nσ 中位 (n={len(err)} 事件):  "
          f"水平 {err['sigma_h_km'].median()*1000:.0f} m   "
          f"深度 {err['sigma_z_km'].median()*1000:.0f} m   "
          f"时间 {err['sigma_t_s'].median()*1000:.0f} ms")
print("\n✅ 阶段⑥ Bootstrap 完成")
