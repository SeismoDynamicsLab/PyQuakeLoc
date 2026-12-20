"""Lightweight configuration validation for coda-duration magnitude."""
import math
from pathlib import Path

def validate_config(config):
    md = config.get("md", {})
    coefficients = md.get("coefficients")
    if not isinstance(coefficients, dict):
        raise ValueError("magnitude.md.coefficients must explicitly supply a, b, distance, depth, linear")
    for key in ("a", "b", "distance", "depth", "linear"):
        if not isinstance(coefficients.get(key), (int, float)) or not math.isfinite(coefficients[key]):
            raise ValueError(f"invalid Md coefficient: {key}")
    for key in ("noise_window_s", "noise_gap_s", "rms_window_s", "hold_s",
                "minimum_duration_s", "maximum_duration_s", "minimum_snr", "filter_padding_s"):
        if not isinstance(md.get(key), (int, float)) or not math.isfinite(md[key]) or md[key] <= 0:
            raise ValueError(f"magnitude.md.{key} must be finite and positive")
    if md["maximum_duration_s"] <= md["minimum_duration_s"] + md["hold_s"]:
        raise ValueError("Md maximum duration must exceed minimum duration plus hold")
    band = md.get("filter_hz", [])
    if len(band) != 2 or not 0 < band[0] < band[1]:
        raise ValueError("magnitude.md.filter_hz must be [positive_low, higher_high]")
    if md.get("termination_mode") not in ("noise_relative", "fixed_velocity"):
        raise ValueError("Md termination_mode must be noise_relative or fixed_velocity")
    if not isinstance(md.get("noise_multiplier"), (int, float)) or not math.isfinite(md["noise_multiplier"]) or md["noise_multiplier"] <= 1:
        raise ValueError("Md noise_multiplier must exceed 1")
    fixed = md.get("fixed_rms_velocity_m_s")
    if md.get("termination_mode") == "fixed_velocity" and (
            not isinstance(fixed, (int, float)) or not math.isfinite(fixed) or fixed <= 0):
        raise ValueError("fixed_velocity needs fixed_rms_velocity_m_s > 0")
    for key in ("after_s_s", "overlap_guard_s"):
        if not isinstance(md.get(key), (int, float)) or not math.isfinite(md[key]) or md[key] < 0:
            raise ValueError(f"Md {key} must be finite and nonnegative")
    channels = md.get("channels")
    if not isinstance(channels, list) or not channels or any(
            not isinstance(channel, str) or len(channel) != 3 or not channel.endswith("Z")
            for channel in channels):
        raise ValueError("Md channels must list vertical channels in preference order")
    for mapping in ("station_corrections", "component_corrections"):
        if not isinstance(md.get(mapping, {}), dict) or any(
                not isinstance(v, (int, float)) or not math.isfinite(v)
                for v in md.get(mapping, {}).values()):
            raise ValueError(f"Md {mapping} must map names to finite magnitude corrections")
    # Protect the existing ML product: an Md run must have an explicit, distinct name.
    output = Path(config["output_file"])
    if not output.stem.lower().endswith("_md") or output.suffix.lower() != ".csv":
        raise ValueError("Md output_file must end in _md.csv to keep ML products separate")
    if config.get("relocated_only", False):
        raise ValueError("Compute Md from the absolute phase file, then inherit it into relocation")
