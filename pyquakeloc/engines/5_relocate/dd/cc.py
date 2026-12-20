#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Normalized cross-correlation with standard hypoDD differential-time output.

Bucket complete windows by phase, sampling rate, shape and shift.
Cache daily traces with an LRU policy and correlate on CPU or GPU.
Pair headers contain # ID1 ID2 OTC; observation rows contain
STA DT WGHT PHA, with WGHT equal to the squared correlation coefficient."""

import os, glob, gc, time, warnings, csv, ctypes, json
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

from collections import defaultdict, Counter, OrderedDict
import numpy as np
try:
    import torch
except Exception:          # Use NumPy on CPU when Torch is unavailable.
    torch = None
warnings.filterwarnings("ignore")

try:
    import cupy as cp
except Exception:
    cp = None

from obspy import read, UTCDateTime
from tqdm import tqdm


CONFIG = {
    # P and S windows: pre/post/search, in seconds.
    "W": "0.10/0.60/0.30/0.20/1.00/0.40",

    # Correlation backend: sliding_window (Torch) or fft (CuPy).
    "corr_method": "sliding_window",
    "cc_threshold": 0.75,
    # Optional phase-specific thresholds. Missing values fall back to
    # cc_threshold so existing profiles preserve their behavior.
    "phase_cc_thresholds": {},
    # Maximum correction to the PhaseNet pick, not the final differential time.
    "max_correction": {"P": 0.30, "S": 0.40},
    "peak_edge_margin_s": 0.05,
    "peak_exclusion_s": 0.12,
    "min_peak_margin": 0.05,

    # Event-pair quality gates applied after individual correlations.
    "min_observations_per_pair": 4,
    "min_stations_per_pair": 3,
    "min_p_observations_per_pair": 0,
    "min_s_observations_per_pair": 0,
    "max_pair_lag_mad_s": 0.15,
    "max_magnitude_difference": 1.5,
    "require_pair_magnitudes": True,

    
    "do_filter": True,
    "bandpass": [1.0, 10.0, 4, True],  # fmin,fmax,corners,zerophase
    "use_wavelet_denoising": False,
    "adaptive_filter": False,
    "do_snr": True,
    "snr_threshold": 3.0,
    # RMS amplitude ratio, measured relative to the picked arrival (seconds).
    "snr_noise_window_s": [-1.5, -0.5],
    "snr_signal_window_s": {"P": [0.0, 0.6], "S": [0.0, 1.0]},

    # Resample to a common rate before batching windows.
    "do_resample": True,
    "resample_fs": 100.0,

    
    "use_cache": True,          # Cache the full requested windows.
    "cache_snr_gate": False,    # Apply the SNR gate while constructing the cache when enabled.
    # P uses vertical components. S uses horizontal components first.
    # PhaseNet production picks use only HH/EH SAC files. Cross-correlation
    # must use the same channel families; do not fall back to BH or wildcards.
    "p_channels": ["HHZ","EHZ"],
    "s_channels": ["HHN","HHE","EHN","EHE"],
    "channels": ["HHZ","EHZ"],

    # GPU
    "use_gpu": False,           # CPU uses the NumPy correlation implementation.
    "gpu_device": 0,
    "gpu_vec": True,            # Vectorize GPU batches.
    "use_double_precision": False,

    "gpu_batch": 4096,          # Maximum observations in one shape bucket per batch.
    "io_batch": 4000,           # Disk I/O batch size when window caching is disabled.
    "gc_interval": 200,

    "day_cache_mb": 512.0,      # Keep enough headroom for the 48k-window production run on 12GB RAM.
    "print_cache_mem": True,
    "debug_gpu": False,
}


def parse_W(wstr: str):
    wbp, wap, wfp, wbs, was, wfs = map(float, wstr.split("/"))
    return wbp, wap, wfp, wbs, was, wfs


def read_event_magnitudes(path):
    """Read optional preliminary magnitudes keyed by event id."""
    if not path or not os.path.isfile(path):
        return {}
    values = {}
    with open(path, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            event_id = row.get("id", row.get("idx"))
            magnitude = row.get("mag", row.get("magnitude"))
            try:
                values[str(int(float(event_id)))] = float(magnitude)
            except (TypeError, ValueError):
                continue
    return values


def pair_magnitude_allowed(event1, event2, magnitudes):
    """Return whether an event pair passes the optional magnitude gate."""
    limit = CONFIG.get("max_magnitude_difference")
    if not magnitudes or limit is None:
        return True
    has_both = str(event1) in magnitudes and str(event2) in magnitudes
    if CONFIG.get("require_pair_magnitudes", False) and not has_both:
        return False
    return (not has_both
            or abs(magnitudes[str(event1)] - magnitudes[str(event2)]) <= limit)

def channels_for_phase(ph):
    """Return preferred SAC channel patterns for a phase."""
    if str(ph).upper().startswith("S"):
        return CONFIG.get("s_channels") or CONFIG.get("channels")
    return CONFIG.get("p_channels") or CONFIG.get("channels")

def wavelet_denoise(data, wavelet="db4", level=4):
    try:
        import pywt
        coeffs = pywt.wavedec(data, wavelet, level=level)
        sigma = np.median(np.abs(coeffs[-1])) / 0.6745
        thr = sigma * np.sqrt(2 * np.log(len(data)))
        coeffs_d = [coeffs[0]] + [pywt.threshold(c, thr, "soft") for c in coeffs[1:]]
        out = pywt.waverec(coeffs_d, wavelet)[: len(data)]
        return out
    except Exception:
        return data

def adaptive_filter(data, fs, snr):
    from scipy import signal
    if snr < 5:
        sos = signal.butter(4, [0.5, 8.0], btype="band", fs=fs, output="sos")
    elif snr < 10:
        sos = signal.butter(4, [0.8, 10.0], btype="band", fs=fs, output="sos")
    else:
        sos = signal.butter(3, [1.0, 15.0], btype="band", fs=fs, output="sos")
    return signal.sosfilt(sos, data)

def calc_snr_enhanced(data, fs, noise_len=1.0, signal_len=1.0):
    npts = len(data)
    noise_n  = min(int(noise_len*fs),  npts//3)
    signal_n = min(int(signal_len*fs), npts//3)
    if npts < (noise_n + signal_n) or noise_n == 0 or signal_n == 0:
        return 0.0
    noise_rms  = np.sqrt(np.mean(data[:noise_n]**2))
    signal_rms = np.sqrt(np.mean(data[-signal_n:]**2))
    snr_rms  = signal_rms / (noise_rms + 1e-12)
    noise_pk  = np.max(np.abs(data[:noise_n]))
    signal_pk = np.max(np.abs(data[-signal_n:]))
    snr_peak = signal_pk / (noise_pk + 1e-12)
    noise_E  = np.sum(data[:noise_n]**2)
    signal_E = np.sum(data[-signal_n:]**2)
    snr_E = signal_E / (noise_E + 1e-12)
    return 0.5*snr_rms + 0.3*snr_peak + 0.2*snr_E


def init_gpu():
    if torch is None or not CONFIG["use_gpu"] or not torch.cuda.is_available():
        return None
    dev = torch.device(f"cuda:{CONFIG['gpu_device']}")
    torch.cuda.set_device(dev)
    torch.cuda.empty_cache()
    if CONFIG.get("debug_gpu"):
        print("GPU:", torch.cuda.get_device_name(dev))
    if cp is not None:
        try:
            cp.cuda.Device(CONFIG["gpu_device"]).use()
        except Exception as e:
            print("CuPy device switch failed:", e)
    return dev


class WaveformPreprocessor:
    def __init__(self, cfg): self.cfg = cfg
    def process(self, tr):
        tr.detrend("demean"); tr.detrend("linear")
        if self.cfg.get("do_resample", False):
            fs_tgt = float(self.cfg["resample_fs"])
            if abs(float(tr.stats.sampling_rate) - fs_tgt) > 1e-6:
                tr.resample(fs_tgt)
        if self.cfg.get("do_filter", False):
            fmin, fmax, corners, zp = self.cfg["bandpass"]
            tr.filter("bandpass", freqmin=fmin, freqmax=fmax, corners=corners, zerophase=zp)
        if self.cfg.get("use_wavelet_denoising", False):
            tr.data = wavelet_denoise(tr.data)
        if self.cfg.get("adaptive_filter", False):
            snr = calc_snr_enhanced(tr.data, tr.stats.sampling_rate)
            tr.data = adaptive_filter(tr.data, tr.stats.sampling_rate, snr)
        tr.data = tr.data.astype(np.float32, copy=False)
        return tr


def gpu_correlate_batch_fft(templates_np, signals_np):
    """Compute batched CuPy FFT NCC with independent sliding-window normalization."""
    assert cp is not None, "CuPy not available"
    dtype = cp.float64 if CONFIG["use_double_precision"] else cp.float32
    T = cp.asarray(templates_np, dtype=cp.float64)  # Use float64 cumulative sums to limit cancellation error.
    S = cp.asarray(signals_np,   dtype=cp.float64)
    B, L1 = T.shape; _, L2 = S.shape
    tot = L2 - L1 + 1
    if tot <= 0:
        return cp.asnumpy(cp.zeros((B, 1), dtype=cp.float32))

    # Normalize the template.
    T0 = T - T.mean(axis=1, keepdims=True)
    T_energy = cp.sqrt(cp.sum(T0 ** 2, axis=1, keepdims=True))
    T_energy = cp.maximum(T_energy, 1e-12)
    T_norm = T0 / T_energy
    T_norm_sum = cp.sum(T_norm, axis=1)  # (B,)

    # Compute sliding signal statistics with cumulative sums.
    cs = cp.cumsum(S, axis=1)
    cs2 = cp.cumsum(S ** 2, axis=1)
    # Prepend zero for window differences.
    z = cp.zeros((B, 1), dtype=cp.float64)
    cs = cp.concatenate([z, cs], axis=1)
    cs2 = cp.concatenate([z, cs2], axis=1)
    win_sum = cs[:, L1:L1+tot] - cs[:, :tot]
    win_sum2 = cs2[:, L1:L1+tot] - cs2[:, :tot]
    win_mean = win_sum / L1
    win_var = win_sum2 / L1 - win_mean ** 2
    win_var = cp.maximum(win_var, 0.0)
    win_std = cp.sqrt(win_var * L1)

    # Compute cross-correlation through the FFT.
    fft_size = int(2 ** np.ceil(np.log2(L1 + L2 - 1)))
    Tf = cp.fft.fft(T_norm.astype(dtype), fft_size, axis=1)
    Sf = cp.fft.fft(S.astype(dtype), fft_size, axis=1)
    raw = cp.real(cp.fft.ifft(Sf * cp.conj(Tf), axis=1))[:, :tot]

    # Remove the local signal mean contribution.
    raw -= win_mean * T_norm_sum[:, None]

    # Normalize each valid window.
    ncc = cp.where(win_std > 1e-12, raw / win_std, 0.0)
    return cp.asnumpy(ncc.astype(cp.float32))

def _gpu_cross_one(template, signal, device, init_bs=2048):
    n1, n2 = len(template), len(signal)
    tot = n2 - n1 + 1
    if tot <= 0: return np.zeros(1, dtype=np.float32)
    t = torch.tensor(template, dtype=torch.float32, device=device)
    s = torch.tensor(signal,   dtype=torch.float32, device=device)
    t0 = t - t.mean()
    tstd = torch.sqrt(torch.sum(t0**2))
    if float(tstd) == 0.0: return np.zeros(tot, dtype=np.float32)
    tnorm = t0 / tstd
    out = torch.zeros(tot, dtype=torch.float32, device=device)
    bs, min_bs, i = init_bs, 64, 0
    while i < tot:
        try:
            j = min(i + bs, tot)
            win = torch.stack([s[k:k+n1] for k in range(i, j)], dim=0)
            w0 = win - win.mean(dim=1, keepdim=True)
            wstd = torch.sqrt(torch.sum(w0**2, dim=1))
            val = torch.zeros(j - i, dtype=torch.float32, device=device)
            valid = wstd != 0
            if valid.any():
                num = torch.sum(w0[valid] * tnorm, dim=1)
                denom = wstd[valid]                # tnorm already contains the inverse template standard deviation.
                val[valid] = num / denom
            out[i:j] = val
            i = j
        except RuntimeError as e:
            if "out of memory" in str(e) and bs > min_bs:
                torch.cuda.empty_cache(); bs //= 2
            else:
                raise e
    return out.detach().cpu().numpy()

def gpu_correlate_batch_sliding(templates_np, signals_np, device):
    res = []
    for i in range(len(templates_np)):
        try:
            res.append(_gpu_cross_one(templates_np[i], signals_np[i], device, init_bs=2048))
        except Exception:
            res.append(cpu_correlate_fft(templates_np[i], signals_np[i]))
    return np.stack(res, axis=0)

def cpu_correlate_fft(template, signal):
    """Compute normalized cross-correlation with independent sliding-window normalization."""
    n = len(template)
    m = len(signal)
    tot = m - n + 1
    if tot <= 0:
        return np.zeros(1, dtype=np.float32)
    t0 = template - np.mean(template)
    t_energy = np.sqrt(np.sum(t0 ** 2))
    if t_energy < 1e-12:
        return np.zeros(tot, dtype=np.float32)
    t_norm = t0 / t_energy
    # Compute local means and energies from cumulative sums.
    cs = np.cumsum(np.concatenate(([0.0], signal.astype(np.float64))))
    cs2 = np.cumsum(np.concatenate(([0.0], (signal.astype(np.float64)) ** 2)))
    win_sum = cs[n:] - cs[:tot]
    win_sum2 = cs2[n:] - cs2[:tot]
    win_mean = win_sum / n
    win_var = win_sum2 / n - win_mean ** 2
    win_var = np.maximum(win_var, 0.0)
    win_std = np.sqrt(win_var * n)  # sqrt(sum((x-mean)^2)) = sqrt(n * var)
    # Compute valid-mode FFT correlation.
    from scipy.signal import fftconvolve
    raw = fftconvolve(signal, t_norm[::-1], mode="valid")
    # Remove the local signal mean contribution.
    raw -= win_mean * np.sum(t_norm)
    # Normalize each valid window.
    ncc = np.where(win_std > 1e-12, raw / win_std, 0.0)
    return ncc.astype(np.float32)

def parabolic_subsample(y, i):
    if i <= 0 or i >= len(y)-1: return float(i), float(y[i])
    y1, y2, y3 = y[i-1], y[i], y[i+1]
    a = (y1 - 2*y2 + y3)/2.0; b = (y3 - y1)/2.0
    if a == 0: return float(i), float(y2)
    i_float = i - b/(2*a); peak = y2 - (b*b)/(4*a)
    peak = min(peak, 1.0)
    return float(i_float), float(peak)


def evaluate_correlation(correlation, fs, shift_sec, phase):
    """Validate a correlation peak and return its pick correction."""
    if correlation is None or len(correlation) == 0:
        return None, "empty"
    peak_index = int(np.argmax(correlation))
    edge = max(1, int(round(CONFIG["peak_edge_margin_s"] * fs)))
    if peak_index <= edge or peak_index >= len(correlation) - 1 - edge:
        return None, "edge_peak"

    peak_float, peak_value = parabolic_subsample(correlation, peak_index)
    phase_key = "S" if str(phase).upper().startswith("S") else "P"
    threshold = CONFIG.get("phase_cc_thresholds", {}).get(
        phase_key, CONFIG["cc_threshold"])
    if peak_value < threshold:
        return None, "low_cc"

    exclusion = max(1, int(round(CONFIG["peak_exclusion_s"] * fs)))
    outside = np.ones(len(correlation), dtype=bool)
    outside[max(0, peak_index - exclusion):min(len(correlation), peak_index + exclusion + 1)] = False
    second_peak = float(np.max(correlation[outside])) if np.any(outside) else -1.0
    if peak_value - second_peak < CONFIG["min_peak_margin"]:
        return None, "ambiguous_peak"

    real_shift = peak_float / fs - shift_sec
    if abs(real_shift) > CONFIG["max_correction"][phase_key]:
        return None, "large_correction"
    return (real_shift, float(peak_value)), None


def filter_pair_items(items):
    """Apply phase consistency and minimum-link requirements to one event pair."""
    consistent = []
    for phase in ("P", "S"):
        group = [item for item in items if str(item[1]).upper().startswith(phase)]
        if not group:
            continue
        if len(group) >= 3:
            corrections = np.asarray([item[5] for item in group], float)
            center = float(np.median(corrections))
            mad = float(1.4826 * np.median(np.abs(corrections - center)))
            if mad > CONFIG["max_pair_lag_mad_s"]:
                continue
        consistent.extend(group)
    if len(consistent) < CONFIG["min_observations_per_pair"]:
        return []
    if len({item[0] for item in consistent}) < CONFIG["min_stations_per_pair"]:
        return []
    phase_counts = Counter(
        "S" if str(item[1]).upper().startswith("S") else "P"
        for item in consistent)
    if phase_counts["P"] < CONFIG.get("min_p_observations_per_pair", 0):
        return []
    if phase_counts["S"] < CONFIG.get("min_s_observations_per_pair", 0):
        return []
    return consistent


def read_phase_file(phase_file):
    phase, cur = {}, None
    with open(phase_file, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            s = line.strip()
            if not s: continue
            if s.startswith("#"):
                parts = s.split()
                parts = parts[1:] if parts[0] == "#" else parts
                if len(parts) < 7: cur = None; continue
                eid = parts[-1]
                try:
                    y, m, d = int(parts[0]), int(parts[1]), int(parts[2])
                    h, mi = int(parts[3]), int(parts[4]); sec = float(parts[5])
                    ot = UTCDateTime(y, m, d, h, mi, sec)
                    phase[eid] = {"origin_time": ot, "picks": {}}
                    cur = eid
                except Exception:
                    cur = None
            else:
                if cur is None: continue
                parts = s.split()
                if len(parts) >= 4:
                    try:
                        sta, pick, ph = parts[0], float(parts[1]), parts[3]
                        phase[cur]["picks"][(sta, ph)] = pick
                    except Exception:
                        pass
    return phase

def read_dt_file(dt_file):
    """Read event1, event2, station and phase tasks from a differential-time file."""
    recs, cur = [], None
    with open(dt_file, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            s = line.strip()
            if not s: continue
            if s.startswith("#"):
                parts = s.split()
                if len(parts) >= 3: cur = (parts[1], parts[2])
            else:
                if cur:
                    parts = s.split()
                    if len(parts) >= 5:
                        try:
                            recs.append((cur[0], cur[1], parts[0], parts[4]))
                        except Exception:
                            pass
    return recs


_DIR_LIST_CACHE, _FILE_CACHE = {}, {}
def _list_day(d):
    if d in _DIR_LIST_CACHE: return _DIR_LIST_CACHE[d]
    try: lst = os.listdir(d)
    except Exception: lst = []
    _DIR_LIST_CACHE[d] = lst; return lst

def _try_pattern(day_dir, station, chan_pattern):
    pat1 = f"*{station}*{chan_pattern}*.sac"
    hits = glob.glob(os.path.join(day_dir, pat1))
    if not hits:
        hits = glob.glob(os.path.join(day_dir, pat1.upper()))
    return hits[0] if hits else None

def _extract_station_code(station: str) -> str:
    """Extract the station code from a physical or extended SEED identifier."""
    if "." in station:
        parts = station.split(".")
        # The station code is the second field of NET.STA.LOC.CHAN.
        return parts[1] if len(parts) >= 2 and parts[1] else parts[0]
    return station


def find_sac_file(day_dir, station, channels):
    """Exact DATE.NET.STA.LOC.CHA.sac matching; reject ambiguous locations."""
    parts = str(station).split(".")
    network, sta = (parts[0], parts[1]) if len(parts) >= 2 else (None, parts[0])
    location = parts[2] if len(parts) >= 3 else None
    requested_channel = parts[3] if len(parts) >= 4 else None
    files = sorted(_list_day(day_dir))
    for channel in channels:
        if requested_channel and not channel.startswith(requested_channel):
            continue
        hits = []
        for fn in files:
            fields = fn.split(".")
            if (len(fields) == 6 and fields[-1].lower() == "sac"
                    and fields[2] == sta and fields[4] == channel
                    and (network is None or fields[1] == network)
                    and (location is None or fields[3] == location)):
                hits.append(os.path.join(day_dir, fn))
        if len(hits) > 1:
            raise ValueError(f"Ambiguous waveform identity: {station} {channel} {day_dir}")
        if hits:
            return hits[0]
    return None


DAY_CACHE = OrderedDict()
DAY_CACHE_MB = 0.0

def release_day_cache():
    """Drop full-day traces and return fragmented NumPy buffers to the OS."""
    global DAY_CACHE_MB
    DAY_CACHE.clear()
    DAY_CACHE_MB = 0.0
    gc.collect()
    try:
        ctypes.CDLL(None).malloc_trim(0)
    except (AttributeError, OSError):
        pass

def _evict_until_fits(need_mb: float):
    global DAY_CACHE_MB
    max_mb = float(CONFIG["day_cache_mb"])
    while DAY_CACHE and (DAY_CACHE_MB + need_mb > max_mb):
        _, tr_old = DAY_CACHE.popitem(last=False)
        DAY_CACHE_MB -= tr_old.data.nbytes / (1024**2)

def get_day_trace(day_dir: str, station: str, channels, preproc):
    sta_key = str(station)
    key = (day_dir, sta_key, tuple(channels))
    if key in DAY_CACHE:
        tr = DAY_CACHE.pop(key); DAY_CACHE[key] = tr
        return tr

    fn = find_sac_file(day_dir, station, channels)
    if not fn:
        return None
    tr = read(fn, format="SAC")[0].copy()
    fields = os.path.basename(fn).split('.')
    expected = '.'.join(fields[1:5])
    if tr.id != expected:
        raise ValueError(f"SAC header/file identity mismatch: {tr.id} != {expected}")
    tr = preproc.process(tr)
    tr.data = tr.data.astype(np.float32, copy=False)

    size_mb = tr.data.nbytes / (1024**2)
    _evict_until_fits(size_mb)
    DAY_CACHE[key] = tr

    global DAY_CACHE_MB
    DAY_CACHE_MB += size_mb
    return tr

def slice_array_from_trace(tr, abs_start, abs_end):
    fs = tr.stats.sampling_rate
    if (abs_start < tr.stats.starttime or
            abs_end > tr.stats.starttime + len(tr.data)/fs):
        return None, int(round(fs))
    i0 = int(round((abs_start - tr.stats.starttime) * fs))
    i1 = int(round((abs_end   - tr.stats.starttime) * fs))
    if i1 <= i0 or i0 < 0 or i1 > len(tr.data):
        return None, int(round(fs))
    if np.ma.is_masked(tr.data[i0:i1]) or not np.all(np.isfinite(tr.data[i0:i1])):
        return None, int(round(fs))
    # A slice view keeps the entire daily trace array alive.
    # Copy the small window so the daily LRU cache can release full traces.
    return tr.data[i0:i1].copy(), int(round(fs))


def arrival_snr(tr, arrival, phase):
    """RMS(signal)/RMS(pre-arrival noise); None means invalid coverage."""
    phase = "S" if str(phase).upper().startswith("S") else "P"
    a, b = CONFIG["snr_noise_window_s"]
    c, d = CONFIG["snr_signal_window_s"][phase]
    noise, _ = slice_array_from_trace(tr, arrival + a, arrival + b)
    signal, _ = slice_array_from_trace(tr, arrival + c, arrival + d)
    if noise is None or signal is None:
        return None
    nr = np.sqrt(np.mean(noise.astype(np.float64)**2))
    sr = np.sqrt(np.mean(signal.astype(np.float64)**2))
    # A zero-filled noise interval is not evidence of infinite SNR.
    if nr <= np.finfo(float).tiny:
        return None
    return float(sr / nr)


def extract_pick_window(tr, arrival, phase):
    pre, post, shift = parse_W(CONFIG["W"])[:3] if phase.upper() == "P" else parse_W(CONFIG["W"])[3:]
    template, fs = slice_array_from_trace(tr, arrival-pre, arrival+post)
    start = tr.stats.starttime + round((arrival-pre-tr.stats.starttime)*fs)/fs
    shift = round(shift*fs)/fs
    if template is None:
        return None, "incomplete_window"
    signal, fs2 = slice_array_from_trace(tr, start-shift, start+len(template)/fs+shift)
    if template is None or signal is None or fs != fs2:
        return None, "incomplete_window"
    if len(template) != round((pre+post)*fs) or len(signal) != len(template)+2*round(shift*fs):
        return None, "window_length"
    snr = arrival_snr(tr, arrival, phase)
    if CONFIG.get("do_snr", False) or CONFIG.get("cache_snr_gate", False):
        if snr is None:
            return None, "invalid_snr_window"
        if snr < CONFIG["snr_threshold"]:
            return None, "snr_low"
    # Preserve sub-sample alignment of both actual extracted window starts.
    offset = float(start - (arrival-pre))
    return dict(fs=fs, template=template, signal=signal, shift_sec=shift,
                ph=phase.upper(), channel_id=tr.id, start_offset_s=offset, snr=snr), None


def build_window_cache(phase_dict, tasks, waveform_root, channels, wave_format, preproc):
    wbp, wap, wfp, wbs, was, wfs = parse_W(CONFIG["W"])
    uniq = set()
    for e1, e2, sta, ph in tasks:
        uniq.add((e1, sta, ph)); uniq.add((e2, sta, ph))
    # Keep all windows backed by the same daily station trace contiguous.  The
    # previous set order repeatedly evicted and re-read full-day SAC traces,
    # making results reproducible but I/O needlessly dominant.
    uniq = sorted(uniq, key=lambda item: (
        phase_dict[item[0]]["origin_time"].strftime("%Y%m%d"),
        str(item[1]), str(item[2]).upper(), str(item[0])))

    cache, stats = {}, Counter()
    miss_log, low_snr_log = [], []

    active_group = None
    for index, (eid, sta, ph) in enumerate(tqdm(uniq, desc="cache windows (day-LRU)")):
        try:
            if (eid, sta, ph) in cache: continue
            ot = phase_dict[eid]["origin_time"]; pt = phase_dict[eid]["picks"][(sta, ph)]
            event_day = ot.strftime("%Y%m%d")
            # uniq is ordered by day then station. Once a station group is
            # finished it is never revisited, so retaining its 15–24 h trace
            # only increases allocator fragmentation and OOM risk.
            group = (event_day, str(sta))
            if active_group is not None and group != active_group:
                release_day_cache()
            active_group = group
            if index and index % 50 == 0:
                gc.collect()
                try:
                    ctypes.CDLL(None).malloc_trim(0)
                except (AttributeError, OSError):
                    pass
            abs_t = ot + pt
            if ph.upper() == "P":
                pre_sec, post_sec, shift_sec = wbp, wap, wfp
            else:
                pre_sec, post_sec, shift_sec = wbs, was, wfs

            day_dir = os.path.join(waveform_root, event_day) if (wave_format == 0) \
                      else os.path.join(waveform_root, str(eid))

            base_tr = get_day_trace(day_dir, sta, channels_for_phase(ph), preproc)
            if base_tr is None:
                stats["miss_file"] += 1; miss_log.append((eid, sta, ph, day_dir)); continue

            window, reason = extract_pick_window(base_tr, abs_t, ph)
            if window is None:
                stats[reason] += 1
                miss_log.append((eid, sta, ph, reason))
                continue
            cache[(eid, sta, ph)] = window
            stats["cached"] += 1
        except Exception:
            stats["error"] += 1
            continue

    release_day_cache()
    if CONFIG.get("print_cache_mem", True):
        print(f"Day-cache in RAM: ~{DAY_CACHE_MB:.1f} MB ; items={len(DAY_CACHE)}")
    total_elems = sum(len(v["template"]) + len(v["signal"]) for v in cache.values())
    print("Window-cache size:", len(cache), "items ; ~%.1f MB" % (total_elems*4.0/(1024**2)))
    print("Cache diagnostics:", dict(stats))

    # The caller saves this beside each daily cache, never in the shared code directory.
    global LAST_WINDOW_DIAGNOSTICS
    LAST_WINDOW_DIAGNOSTICS = {"counts": dict(stats), "failures": miss_log}

    return cache


def process_all_pairs(phase_dict, dt_records, waveform_root=".", out_file="dt.cc",
                      channels=None, wave_format=0, event_magnitudes=None,
                      window_cache=None):
    if channels is None: channels = CONFIG["channels"]
    device = init_gpu()
    preproc = WaveformPreprocessor(CONFIG)
    wbp, wap, wfp, wbs, was, wfs = parse_W(CONFIG["W"])

    # Assemble observations with available waveform windows.
    tasks = []
    magnitude_rejected = 0
    event_magnitudes = event_magnitudes or {}
    max_magnitude_difference = CONFIG.get("max_magnitude_difference")
    for e1, e2, sta, ph in dt_records:
        if e1 in phase_dict and e2 in phase_dict \
           and (sta, ph) in phase_dict[e1]["picks"] and (sta, ph) in phase_dict[e2]["picks"]:
            if max_magnitude_difference is not None and not pair_magnitude_allowed(
                    e1, e2, event_magnitudes):
                magnitude_rejected += 1
                continue
            tasks.append((e1, e2, sta, ph))
    print("Total pairs:", len(tasks))
    if event_magnitudes:
        print("Magnitude-filtered observations:", magnitude_rejected)
    if not tasks:
        with open(out_file, "w", encoding="utf-8"):
            pass
        print("No usable pairs. Wrote empty file to avoid reusing stale output:", out_file)
        return

    cache = {}
    if CONFIG["use_cache"]:
        cache = (window_cache if window_cache is not None else
                 build_window_cache(
                     phase_dict, tasks, waveform_root, channels, wave_format, preproc
                 ))

    results = defaultdict(list)
    rejection_stats = Counter()

    # key = (ph, fs, Ltemp_eff, Lsig_eff, shift_tick)
    buffers = {}

    def flush_key(key):
        buf = buffers.pop(key, None)
        if not buf or not buf["temp"]: return
        fs = key[1]; shift_tick = key[4]
        shift_sec = shift_tick / fs

        # Split batches when waveform shapes differ.
        t_shapes_ok = len(set([len(a) for a in buf["temp"]])) == 1
        s_shapes_ok = len(set([len(a) for a in buf["sig"]])) == 1
        if not (t_shapes_ok and s_shapes_ok):
            submap = {}
            for i in range(len(buf["temp"])):
                kt = (len(buf["temp"][i]), len(buf["sig"][i]))
                submap.setdefault(kt, []).append(i)
            for _, idxs in submap.items():
                t_np = np.stack([buf["temp"][j] for j in idxs], axis=0)
                s_np = np.stack([buf["sig"][j]  for j in idxs], axis=0)
                _do_corr_batch(t_np, s_np, buf, idxs, fs, shift_sec, device, results)
        else:
            t_np = np.stack(buf["temp"], axis=0)
            s_np = np.stack(buf["sig"],  axis=0)
            _do_corr_batch(t_np, s_np, buf, range(len(buf["temp"])), fs, shift_sec, device, results)

        if device is not None and cp is not None:
            try: cp.get_default_memory_pool().free_all_blocks()
            except Exception: pass
        gc.collect()

    def _do_corr_batch(t_np, s_np, buf, idx_iter, fs, shift_sec, device, results):
        
        if device is not None and CONFIG.get("gpu_vec", True):
            if CONFIG["corr_method"] == "sliding_window":
                corr_batch = gpu_correlate_batch_sliding(t_np, s_np, device)
            else:
                if cp is None:
                    corr_batch = np.array([cpu_correlate_fft(t_np[i], s_np[i]) for i in range(t_np.shape[0])],
                                          dtype=object)
                else:
                    corr_batch = gpu_correlate_batch_fft(t_np, s_np)
        else:
            corr_batch = np.array([cpu_correlate_fft(t_np[i], s_np[i]) for i in range(t_np.shape[0])],
                                  dtype=object)

        for j, i in enumerate(idx_iter):
            cc = corr_batch[j]
            evaluated, reason = evaluate_correlation(cc, fs, shift_sec, buf["meta"][i][3])
            if evaluated is None:
                rejection_stats[reason] += 1
                continue
            real_shift, cc_peak = evaluated
            e1, e2, sta, ph, pt1, pt2, offset_delta = buf["meta"][i]
            real_shift += offset_delta
            dT = (pt1 - pt2) - real_shift
            half = cc_peak/2.0; idx = np.where(cc > half)[0]
            unc = ((idx[-1] - idx[0]) / fs) / 4.0 if idx.size > 1 else 1.0/fs  # Internal diagnostics; not written to dt.cc.
            results[(e1, e2)].append(
                (sta, ph, dT, float(cc_peak), float(unc), float(real_shift))
            )

    max_gpub = CONFIG["gpu_batch"]

    if CONFIG["use_cache"]:
        
        for (e1, e2, sta, ph) in tqdm(tasks, desc="pairing+correlate (buffering)"):
            k1, k2 = (e1, sta, ph), (e2, sta, ph)
            if k1 not in cache or k2 not in cache:
                rejection_stats["missing_window"] += 1
                continue
            c1, c2 = cache[k1], cache[k2]
            if not c1.get("channel_id") or c1.get("channel_id") != c2.get("channel_id"):
                rejection_stats["channel_mismatch"] += 1
                continue
            if c1["fs"] != c2["fs"]: continue
            fs = c1["fs"]

            template = c1["template"]
            signal   = c2["signal"]
            Ltemp_eff = len(template)
            Lsig_eff  = len(signal)
            if Ltemp_eff < 8 or Lsig_eff <= Ltemp_eff + 1:
                continue

            shift_tick = int(round(c2["shift_sec"] * fs))
            key = (ph, fs, Ltemp_eff, Lsig_eff, shift_tick)
            if key not in buffers: buffers[key] = {"temp": [], "sig": [], "meta": []}
            buffers[key]["temp"].append(template.astype(np.float32, copy=False))
            buffers[key]["sig"].append(signal.astype(np.float32, copy=False))
            pt1 = phase_dict[e1]["picks"][(sta, ph)]; pt2 = phase_dict[e2]["picks"][(sta, ph)]
            buffers[key]["meta"].append((e1, e2, sta, ph, pt1, pt2,
                                         c2.get("start_offset_s", 0.)-c1.get("start_offset_s", 0.)))

            if len(buffers[key]["temp"]) >= max_gpub:
                flush_key(key)
        for key in list(buffers.keys()): flush_key(key)
    else:
        
        for bi in tqdm(range(0, len(tasks), CONFIG["io_batch"]), desc="I/O+correlate"):
            batch = tasks[bi: bi + CONFIG["io_batch"]]
            for (e1, e2, sta, ph) in batch:
                try:
                    ot1 = phase_dict[e1]["origin_time"]; pt1 = phase_dict[e1]["picks"][(sta, ph)]
                    ot2 = phase_dict[e2]["origin_time"]; pt2 = phase_dict[e2]["picks"][(sta, ph)]
                    if ph.upper() == "P": pre, post, shift = parse_W(CONFIG["W"])[:3]
                    else:                 pre, post, shift = parse_W(CONFIG["W"])[3:]

                    d1 = os.path.join(waveform_root, ot1.strftime("%Y%m%d")) if wave_format == 0 else os.path.join(waveform_root, str(e1))
                    d2 = os.path.join(waveform_root, ot2.strftime("%Y%m%d")) if wave_format == 0 else os.path.join(waveform_root, str(e2))
                    phase_channels = channels_for_phase(ph)
                    tr1 = get_day_trace(d1, sta, phase_channels, preproc)
                    tr2 = get_day_trace(d2, sta, phase_channels, preproc)
                    if tr1 is None or tr2 is None: continue

                    c1, reason1 = extract_pick_window(tr1, ot1+pt1, ph)
                    c2, reason2 = extract_pick_window(tr2, ot2+pt2, ph)
                    if c1 is None or c2 is None:
                        rejection_stats[reason1 or reason2] += 1
                        continue
                    if c1["channel_id"] != c2["channel_id"]:
                        rejection_stats["channel_mismatch"] += 1
                        continue
                    template, signal = c1["template"], c2["signal"]
                    fs1, fs2 = c1["fs"], c2["fs"]
                    if fs1 != fs2:
                        continue
                    fs = int(fs1)
                    Ltemp_eff = len(template); Lsig_eff = len(signal)
                    if Ltemp_eff < 8 or Lsig_eff <= Ltemp_eff + 1:
                        continue

                    shift_tick = int(round(c2["shift_sec"] * fs))
                    key = (ph, fs, Ltemp_eff, Lsig_eff, shift_tick)
                    if key not in buffers: buffers[key] = {"temp": [], "sig": [], "meta": []}
                    buffers[key]["temp"].append(template.astype(np.float32, copy=False))
                    buffers[key]["sig"].append(signal.astype(np.float32, copy=False))
                    buffers[key]["meta"].append((e1, e2, sta, ph, pt1, pt2,
                                                 c2["start_offset_s"]-c1["start_offset_s"]))

                    if len(buffers[key]["temp"]) >= max_gpub:
                        flush_key(key)
                except Exception:
                    continue
            for key in list(buffers.keys()): flush_key(key)

    
    pair_filtered = {}
    rejected_pairs = 0
    for pair, items in results.items():
        kept = filter_pair_items(items)
        if kept:
            pair_filtered[pair] = kept
        else:
            rejected_pairs += 1
    results = pair_filtered
    total_ok = sum(len(v) for v in results.values())
    highq = sum(1 for v in results.values() for it in v if it[3] >= 0.8)
    print("Summary")
    print("  total pairs:", len(tasks))
    print("  successful pairs:", total_ok)
    print("  high quality (cc>=0.8):", highq)
    print("  retained event pairs:", len(results))
    print("  rejected event pairs:", rejected_pairs)
    print("  individual rejection reasons:", dict(rejection_stats))
    with open(str(out_file)+'.quality.json', 'w', encoding='utf-8') as handle:
        json.dump(dict(candidate_observations=len(tasks),
                       candidate_event_pairs=len({(t[0],t[1]) for t in tasks}),
                       retained_observations=total_ok, retained_event_pairs=len(results),
                       rejection_counts=dict(rejection_stats), config=CONFIG), handle, indent=2)

    with open(out_file, "w", encoding="utf-8") as f:
        for (ev1, ev2), items in results.items():
            if not items:
                continue
            # Pair header: # ID1 ID2 OTC; use zero when no origin correction is supplied.
            f.write(f"# {ev1} {ev2} 0.0\n")

            # Observation: STA DT WGHT PHA, with WGHT = cc squared in [0, 1].
            items.sort(key=lambda x: x[3], reverse=True)
            for st, ph, dt_cc, ccv, _unc, _real_shift in items:
                w = max(ccv, 0.0) ** 2
                if w > 1.0: w = 1.0
                f.write(f"{st} {dt_cc:.4f} {w:.4f} {ph}\n")

    print("Saved:", out_file)


if __name__ == "__main__":
    
    phase_file    = os.environ.get("SEISLOC_PHASE_FILE", "phase.dat")
    dt_file       = os.environ.get("SEISLOC_DTCT_FILE", "dte.ct")
    waveform_root = os.environ.get("SEISLOC_WAVEFORM_DIR", ".")
    out_file      = os.environ.get("SEISLOC_DTCC_FILE", "dte.cc")
    wave_format   = 0   # Layout 0 uses YYYYMMDD directories; layout 1 uses event-ID directories.

    if torch.cuda.is_available():
        print("CUDA:", torch.version.cuda, "| GPU:", torch.cuda.get_device_name(0))
    else:
        print("CUDA not available -> CPU fallback")

    print("Loading phase.dat ...")
    t0 = time.time(); phase_dict = read_phase_file(phase_file)
    print("Events:", len(phase_dict), "time(s):", round(time.time()-t0, 1))

    print("Loading dt.ct ...")
    t0 = time.time(); dt_records = read_dt_file(dt_file)
    print("Records:", len(dt_records), "time(s):", round(time.time()-t0, 1))

    print("\n=== Start processing ===")
    t0 = time.time()
    process_all_pairs(
        phase_dict, dt_records,
        waveform_root=waveform_root,
        out_file=out_file,
        channels=CONFIG["channels"],
        wave_format=wave_format,
    )
    el = time.time()-t0
    if el > 0:
        print("Elapsed(s):", round(el,1), "Speed(pairs/s):", round(len(dt_records)/el,1))
    print("Done.")
