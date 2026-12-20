"""Compact, shared display names; configuration keys remain unchanged."""
import re
import json
from functools import lru_cache
from pathlib import Path

OPTIONS = {
    'inputs.mode': ['local', 'fdsn'],
    'methods.picker': ['PhaseNet', 'EQTransformer', 'OBSTransformer'],
    'methods.association': ['pyocto', 'gamma'],
    'methods.relative_solver': ['lsqr', 'svd'],
    'methods.magnitude': ['local_magnitude', 'duration_magnitude'],
    'absolute.engine': ['hypoinverse_style'],
    **{'velocity_model.stages.'+s:['shared','0d','1d'] for s in ('associate','absolute','relocate')},
}
NAMES = {
    'hypoinverse': 'PQL-AbsLoc settings',
    'provider': 'FDSN service', 'networks': 'Networks', 'channels': 'Channel patterns',
    'waveform_dir': 'Waveform folder', 'station_file': 'Station metadata file',
    'response_file': 'Local StationXML file', 'response_provider': 'Response service', 'picks_dir': 'Existing phase picks',
    'model_cache_dir': 'Pretrained weights folder', 'output_dir': 'Results folder', 'run_id': 'Run ID (optional)',
    'file': 'Model file (YAML)', 'station_delays_file': 'Station travel-time corrections',
    'iteration_timeout_s': 'Trial timeout (s / Inf)',
    'station_delay_version': 'Correction version', 'pretrained': 'Pretrained weights',
    'start_time': 'Start time (UTC)', 'end_time': 'End time (UTC)',
    'latitude': 'Latitude (°)', 'longitude': 'Longitude (°)',
    'search_radius_km': 'Event radius (km)', 'station_radius_km': 'Station radius (km)',
    'depth_range_km': 'Source depth range (km)', 'minimum_node_size_km': 'Min node size (km)',
    'minimum_location_node_size_km': 'Min location cell (km)',
    'minimum_observations_per_pair': 'Min observations / pair',
    'minimum_stations_per_pair': 'Min stations / pair',
    'minimum_p_observations_per_pair': 'Min P observations / pair',
    'minimum_s_observations_per_pair': 'Min S observations / pair',
    'maximum_pair_lag_mad_s': 'Max pair lag MAD (s)',
    'maximum_pairing_allocation_gb': 'Pairing memory limit (GiB)',
    'minimum_pick_fraction': 'Min pick fraction',
    'maximum_horizontal_distance_km': 'Horizontal coverage (km)',
    'maximum_depth_km': 'Depth coverage (km)', 'spacing_km': 'Travel-time grid spacing (km)',
    'minimum_p_probability': 'Min P probability', 'minimum_s_probability': 'Min S probability',
    'threshold': 'Minimum correlation', 'p_threshold': 'P correlation threshold',
    's_threshold': 'S correlation threshold', 'ph2dt': 'ph2dt parameters',
    'control': 'hypoDD controls', 'ncpu': 'CPU processes', 'workers': 'Worker processes',
    'vp_km_s': 'Vp (km/s)', 'vs_km_s': 'Vs (km/s)', 'depth_km': 'Depth (km)',
    'scale': 'S-wave time scale', 'offset_s': 'S-wave time offset (s)',
    'cross_correlation': 'Cross-correlation', 'pyocto': 'PyOcto', 'gamma': 'GaMMA',
    'receiver_elevation': 'Receiver elevation', 'hypodd': 'ph2dt / hypoDD',
    'absolute_uncertainty': 'Location quality', 'p_window_s': 'P window (s)',
    's_window_s': 'S window (s)', 'snr': 'SNR',
}
PATH_NAMES = {
    'project.name': 'Project name',
    'inputs.mode': 'Data source',
    'methods.picker': 'Phase picker',
    'methods.association': 'Phase associator',
    'methods.relative_solver': 'Relocation solver',
    'methods.magnitude': 'Magnitude type',
    'stages.magnitude': 'Magnitude estimation',
    'stages.quality': 'Location quality assessment',
    'stages.relative': 'Relative relocation',
    'stages.bootstrap': 'Bootstrap resampling',
    'download.workers': 'Download workers',
    'associate.pyocto.threads': 'PyOcto threads',
    'associate.gamma.ncpu': 'GaMMA worker processes',
    'absolute.workers': 'Absolute location workers',
    'magnitude.workers': 'Magnitude workers',
    'associate.gamma.min_station_support': 'Nearby-station support threshold',
    'absolute.station_delays.minimum_events': 'Min events per station and phase',
    'absolute.station_delays.max_mad_s': 'Maximum correction MAD (s)',
    'absolute_uncertainty.quality_grades.rms_s': 'Travel-time RMS residual (s)',
    'absolute_uncertainty.quality_grades.horizontal_km': 'Horizontal uncertainty (km)',
    'absolute_uncertainty.quality_grades.depth_km': 'Depth uncertainty (km)',
    'absolute_uncertainty.quality_grades.gap_deg': 'Azimuthal gap (°)',
    'absolute_uncertainty.quality_grades.minimum_observations': 'Minimum phase observations',
    'magnitude.relocated_only': 'Relocated events only',
    'magnitude.md.fixed_rms_velocity_m_s': 'Fixed RMS velocity (m/s)',
    'magnitude.md.noise_gap_s': 'Gap before P arrival (s)',
    'magnitude.md.coefficients': 'Regional calibration coefficients',
    'magnitude.md.filter_hz': 'Bandpass range (Hz)',
    'magnitude.md.termination_mode': 'Coda-end detection method',
    'magnitude.md.noise_multiplier': 'Noise RMS multiplier',
    'magnitude.response_output': 'Response-removal output',
    'relocate.cross_correlation.resample_fs': 'Target sampling rate (Hz)',
    'relocate.cross_correlation.corr_method': 'Cross-correlation method',
    'relocate.cross_correlation.do_filter': 'Apply bandpass filter',
    'relocate.cross_correlation.do_resample': 'Resample waveforms',
    'relocate.cross_correlation.bandpass': 'Bandpass filter settings',
    'bootstrap.samples': 'Bootstrap trials',
    'bootstrap.seed': 'Random seed',
    'bootstrap.minimum_success_fraction': 'Min successful-trial fraction',
    'bootstrap.minimum_event_fraction': 'Min valid-trial fraction per event',
    'runtime.seisbench_environment': 'SeisBench Conda environment',
    'pick.sac_glob': 'SAC file pattern',
    'pick.highpass_filter_hz': 'High-pass cutoff (Hz)',
    'pick.format': 'Waveform format',
}
NAMES.update({
    'seisbench': 'SeisBench', 'station_bands': 'Channel prefixes',
    'chunk_days': 'Download chunk (days)',
    'md': 'Coda-duration magnitude (Md)',
})
NULL_PLACEHOLDERS = {
    'inputs.station_file': 'Use SAC coordinates',
    'inputs.response_file': 'Leave empty to download automatically',
    'inputs.model_cache_dir': 'Use default cache',
    'inputs.picks_dir': 'Run phase picking',
    'absolute.station_delays.max_mad_s': 'No MAD cutoff',
    'relocate.cross_correlation.p_threshold': 'Use minimum correlation',
    'relocate.cross_correlation.s_threshold': 'Use minimum correlation',
}
NOTES = {
    'minimum_node_size_km': 'PyOcto search subdivision size. Distinct from the travel-time table spacing.',
    'minimum_location_node_size_km': 'PyOcto location refinement size. Distinct from the event search radius.',
    'threshold': 'Raw waveform correlation threshold, before any downstream weighting.',
    'response_file': 'StationXML instrument responses must cover the channels and event times used for magnitude.',
    'station_delays_file': 'Optional station travel-time corrections; separate from physical velocities.',
    'maximum_pairing_allocation_gb': 'Memory guard for ph2dt pairing. Changing this limit does not reduce the allocation itself.',
    'depth_range_km': 'Allowed event solve depths, relative to mean sea level and positive down.',
    'control': 'Original hypoDD controls and complete iteration weight table. ISOLV and IDAT synchronize with Basic settings.',
    'ph2dt': 'Original seven-column ph2dt parameter format; preserve column order.',
    'spacing_km': 'Spacing of the shared travel-time table, not a PyOcto search cell size.',
}


def option_label(path, value):
    if path == 'inputs.mode':
        return {'local':'Local waveforms','fdsn':'FDSN download'}.get(value,str(value))
    return 'PQL-AbsLoc' if path == 'absolute.engine' and value == 'hypoinverse_style' else str(value)


def label(path):
    if path in PATH_NAMES:return PATH_NAMES[path]
    if path == 'absolute.engine':return 'Location method'
    key = path.rsplit('.', 1)[-1]
    if path.startswith('velocity_model.stages.'):return 'Velocity model'
    if path=='model.type':return 'Shared default model'
    if path.startswith('versions.inputs.'):return 'Input version'
    if path.startswith('versions.outputs.'):return 'Output version'
    if path.startswith('versions.notes.'):return 'Description'
    if key in NAMES:
        return NAMES[key]
    unit = ''
    for suffix, name in [('_km_s', 'km/s'), ('_km', 'km'), ('_s', 's'), ('_hz', 'Hz'),
                         ('_mb', 'MB'), ('_gb', 'GB')]:
        if key.endswith(suffix):
            key = key[:-len(suffix)]; unit = f' ({name})'; break
    words = key.replace('_', ' ')
    words = re.sub(r'\bminimum\b', 'min', words)
    words = re.sub(r'\bmaximum\b', 'max', words)
    words = words.replace('per pair', '/ pair')
    for word in ['p', 's', 'snr', 'mad', 'gpu', 'cpu', 'io', 'utc', 'rms', 'pca', 'dbscan']:
        words = re.sub(r'\b'+word+r'\b', word.upper(), words)
    return words[:1].upper() + words[1:] + unit


@lru_cache(maxsize=1)
def help_catalog():
    return json.loads(Path(__file__).with_name('parameter_help.json').read_text())


def help_text(path):
    entry=help_catalog().get(path)
    if entry is None:
        return f'Configuration key: {path}\n\nNo parameter-specific help is available for this additional configuration key. Consult the configuration reference before editing it.'
    parts=[f'Configuration key: {path}', 'Description\n'+entry['meaning'], 'Format\n'+entry['format']]
    if entry.get('unit'):parts.append('Unit: '+entry['unit'])
    if entry.get('constraints'):parts.append('Limits\n'+entry['constraints'])
    if 'example' in entry:
        value=entry['example']
        example=value.rstrip() if isinstance(value,str) and '\n' in value else json.dumps(value,ensure_ascii=True)
        parts.append('Example\n'+example)
    if entry.get('applies'):parts.append('Applies when\n'+entry['applies'])
    if entry.get('source'):parts.append('Source\n'+entry['source'])
    return '\n\n'.join(parts)
