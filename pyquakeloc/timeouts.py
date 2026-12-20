"""Convert public timeout settings to subprocess timeout values."""
import math


def iteration_timeout(value):
    """Accept positive integer seconds or Inf; None disables subprocess timeout."""
    message = 'bootstrap.iteration_timeout_s must be a positive integer or Inf'
    if isinstance(value, bool) or value is None:
        raise ValueError(message)
    try:
        seconds = float(value)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError(message) from exc
    if seconds == math.inf:
        return None
    if not math.isfinite(seconds) or seconds <= 0 or not seconds.is_integer():
        raise ValueError(message)
    return int(seconds)


def timeout_setting(value):
    """Use a JSON-safe value in YAML, snapshots and provenance records."""
    seconds = iteration_timeout(value)
    return 'Inf' if seconds is None else seconds
