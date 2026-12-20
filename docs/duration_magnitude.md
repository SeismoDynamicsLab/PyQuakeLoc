# Coda-duration magnitude (Md)

Select `methods.magnitude: duration_magnitude` in `config/basic.yaml`. The module uses existing absolute locations, phase and station files, daily SAC waveforms, and StationXML. The implementation is in `pyquakeloc/engines/6_magnitude/md.py`. The default local magnitude method remains available.

## Measurement and calibration

Duration is `F - P` in seconds, from the P arrival to the end of the coda. The single-coefficient-set expression is:

```text
Md = a + b * log10(F - P) + linear * (F - P) + distance * D + depth * Z
     + station_correction + component_correction
```

Here D is epicentral distance in km and Z is depth in km. See [HYPOINVERSE 1.40, Duration magnitude expressions](https://escweb.wr.usgs.gov/content/software/HYPOINVERSE/doc/hyp1.40.pdf) for the formula family.

The module removes the instrument response from vertical EHZ or HHZ traces to obtain velocity, applies the configured bandpass, and measures block RMS. It estimates pre-P noise from the median RMS. Under the default noise-relative settings, the search begins at least 10 seconds after P and, if an S arrival is available, 5 seconds after S. The first five-second interval that stays at or below three times the noise RMS defines the coda end. Alternatively select `fixed_velocity` and give a filtered RMS velocity threshold in m/s.

The noise-relative measurement differs from the historical NCSN coda threshold. Calibrate a region-specific relationship before comparing Md values with another catalog. Provide any station or component magnitude corrections yourself. Unspecified corrections are zero. Records with no measurable coda are rejected, and the overlap check can account for events recorded in the input phase file.

## Configuration and execution

Supply the calibration coefficients in `config/advanced.yaml`. The default `coefficients: null` requires the project to choose a calibration. The example below illustrates a historical CALNET formula from Lee et al. (1972). Its values are for testing the input format.

```yaml
magnitude:
  md:
    coefficients: {a: -0.87, b: 2.0, distance: 0.0035, depth: 0.0, linear: 0.0}
    channels: [EHZ, HHZ]
    termination_mode: noise_relative
    station_corrections: {}
    component_corrections: {}
```

Enable the magnitude stage and select `duration_magnitude` in the basic configuration. With completed absolute input, run:

```bash
python -m pyquakeloc run --config config/basic.yaml --from magnitude --to magnitude
```

## Main controls and outputs

| Setting | Purpose |
|---|---|
| `channels` | Ordered component preference |
| `filter_hz`, `filter_padding_s` | Waveform bandpass and additional read length for filtering |
| `noise_window_s`, `noise_gap_s` | Pre-P noise window and gap to the P arrival |
| `rms_window_s`, `hold_s` | Block RMS length and required quiet interval |
| `noise_multiplier`, `fixed_rms_velocity_m_s` | Relative or fixed threshold for the coda end |
| `minimum_duration_s`, `maximum_duration_s`, `after_s_s` | Duration bounds and post-S search delay |
| `overlap_guard_s` | Guard time before the next event's P arrival |
| `minimum_snr` | Minimum RMS signal-to-noise ratio |
| `station_corrections`, `component_corrections` | User-supplied magnitude adjustments, using station keys such as `NC.STA` or `NC.STA.LOC.EHZ` |
| `minimum_stations`, `station_outlier_mad_multiplier` | Minimum valid station count and outlier filtering |

Each station contributes once. The event magnitude is the median after station filtering and remains empty when too few valid stations contribute. Md runs serially by event. The existing `magnitude.workers` setting applies to ML. The workflow carries magnitude estimates from absolute to relative results.

Md output filenames end in `_md.csv`. Related station, failure, and JSON files record measured durations, thresholds, applied corrections, and diagnostics.
