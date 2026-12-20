"""Resolve layered configuration and connect stage file contracts."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import shlex
import sys
from pathlib import Path
from typing import Any
import yaml
from .common import ConfigError, CONFIG_DIR, STAGE_DIR, read_yaml, deep_merge, set_nested, _resolve_values, _is_path_key, _parse_time
from .validation import schema_errors, semantic_errors, path_errors
from .path_defaults import PATH_DEFAULTS
from .tracing import record_layer, record_value

def _resolve_legacy(profile: str | Path, overrides: list[str] | None = None, *, _project_layers=None) -> dict[str, Any]:
    profile_path = Path(profile)
    if not profile_path.suffix:
        profile_path = CONFIG_DIR / "profiles" / f"{profile_path}.yaml"
    elif not profile_path.is_absolute():
        profile_path = profile_path.resolve()

    sources = [CONFIG_DIR / "default.yaml", *sorted(STAGE_DIR.glob("*.yaml"))]
    profile_data = read_yaml(profile_path) if _project_layers is None else {'profile': {'region': 'template'}, 'overrides': {}}
    region_name = profile_data.get("profile", {}).get("region")
    if not region_name:
        raise ConfigError(f"profile.region is required: {profile_path}")
    region_path = CONFIG_DIR / "regions" / f"{region_name}.yaml"
    sources.append(region_path)

    config: dict[str, Any] = {}
    history = {}
    for source in sources:
        values=read_yaml(source)
        record_layer(history, values, source)
        config = deep_merge(config, values)
    for key,value in PATH_DEFAULTS.items():
        section, field = key.split('.',1)
        current=config.setdefault(section,{})
        parts=field.split('.')
        for part in parts[:-1]:current=current.setdefault(part,{})
        if parts[-1] not in current:
            current[parts[-1]]=value
            record_value(history,key,value,'internal stage path contract')
    record_layer(history, profile_data.get('overrides',{}), profile_path)
    config = deep_merge(config, profile_data.get("overrides", {}))
    for layer_path, layer in _project_layers or []:
        record_layer(history, layer, layer_path)
        config = deep_merge(config, layer)
    for item in overrides or []:
        if "=" not in item:
            raise ConfigError(f"Override must use key=value: {item}")
        key, raw = item.split("=", 1)
        value=yaml.safe_load(raw)
        set_nested(config, key, value)
        record_value(history,key,value,'command line --set',kind='configured')

    for section in ('project', 'runtime', 'pipeline', 'region', 'velocity_model', 'download',
                    'pick', 'associate', 'absolute', 'magnitude', 'relocate', 'bootstrap',
                    'absolute_uncertainty'):
        if not isinstance(config.get(section), dict):
            raise ConfigError(f'{section} must be a configuration mapping')
    from pyquakeloc.timeouts import timeout_setting
    try:
        config['bootstrap']['iteration_timeout_s']=timeout_setting(config['bootstrap'].get('iteration_timeout_s',600))
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    run_id = config['project'].get('run_id')
    if run_id:
        import re
        if not isinstance(run_id, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,95}', run_id):
            raise ConfigError('project.run_id must be a safe directory name of at most 96 characters')
        config['project']['output_dir'] = str(Path(config['project']['output_dir']) / run_id)
        record_value(history,'project.output_dir',config['project']['output_dir'],'output root / run ID')
    explicit = set()
    def leaves(value, prefix=""):
        for key, child in value.items():
            dotted = f"{prefix}.{key}" if prefix else key
            if isinstance(child, dict):
                yield from leaves(child, dotted)
            else:
                yield dotted
    explicit.update(leaves(profile_data.get("overrides", {})))
    for layer_path, layer in _project_layers or []:
        explicit.update(leaves(layer))
    explicit.update(item.split("=", 1)[0] for item in overrides or [])
    def wire(target, source):
        section, key = target.split(".")
        src_section, src_key = source.split(".")
        if target not in explicit:
            config[section][key] = config[src_section][src_key]
            record_value(history,target,config[section][key],f'inherit {source}')
    if config['magnitude']['method']=='duration_magnitude' and 'magnitude.output_file' not in explicit:
        config['magnitude']['output_file']=str(Path(config['magnitude']['output_file']).with_name('catalog_final_md.csv'))
        record_value(history,'magnitude.output_file',config['magnitude']['output_file'],'duration-magnitude product naming')
    wire("pick.input_dir", "download.output_dir")
    wire("associate.picks_dir", "pick.output_dir")
    # All following paths are integration contracts; explicit overrides remain supported.
    routes = {
        "absolute.catalog_file": ("associate", "output_dir", "catalog_merged.csv"),
        "absolute.assignments_file": ("associate", "output_dir", "assignments_merged.csv"),
        "absolute.stations_dir": ("associate", "output_dir", ""),
        "relocate.catalog_input": ("associate", "output_dir", "catalog_merged.csv"),
        "relocate.assignments_input": ("associate", "output_dir", "assignments_merged.csv"),
        "relocate.phase_file": ("relocate", "work_dir", "phase.dat"),
        "relocate.station_file": ("relocate", "work_dir", "station.dat"),
    }
    for target, (section, key, suffix) in routes.items():
        if target not in explicit:
            dest_section, dest_key = target.split(".")
            config[dest_section][dest_key] = str(Path(config[section][key]) / suffix)
            record_value(history,target,config[dest_section][dest_key],f'stage path from {section}.{key}')
    if "magnitude.phase_file" not in explicit:
        config["magnitude"]["phase_file"] = str(Path(config["magnitude"]["output_file"]).parent / "phase.dat")
    if "magnitude.station_file" not in explicit:
        config["magnitude"]["station_file"] = str(Path(config["magnitude"]["output_file"]).parent / "station.dat")
    wire("magnitude.waveform_dir", "download.output_dir")
    wire("relocate.waveform_dir", "download.output_dir")
    wire("absolute_uncertainty.input_file", "absolute.output_file")
    wire("bootstrap.relocation_dir", "relocate.work_dir")
    wire("bootstrap.catalog_file", "magnitude.output_file")
    if "magnitude.absolute_catalog_file" not in explicit:
        config["magnitude"]["absolute_catalog_file"] = (
            config["absolute"]["output_file"] if config["absolute"]["enabled"]
            else config["relocate"]["catalog_input"])
    # Default Data/... and output/... values follow their configured roots.
    # Absolute paths and custom relative paths outside those prefixes are preserved.
    def rebase(value, key=""):
        if isinstance(value, dict):
            return {k: rebase(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [rebase(v, key) for v in value]
        if isinstance(value, str) and _is_path_key(key) and key not in {"root"}:
            for prefix, destination in (("output", config["project"]["output_dir"]),
                                        ("Data", config["project"]["data_dir"])):
                if value == str(destination) or value.startswith(str(destination).rstrip("/") + "/"):
                    return value
                if value.startswith(prefix + "/"):
                    return str(Path(destination) / Path(value).relative_to(prefix))
        return value
    project_paths = dict(config["project"])
    config = rebase(config)
    config["project"] = project_paths

    raw_root = os.path.expanduser(os.path.expandvars(str(config["project"]["root"])))
    project_root = Path(raw_root)
    if not project_root.is_absolute():
        project_root = (CONFIG_DIR / project_root).resolve()
    config["project"]["root"] = str(project_root)
    config = _resolve_values(config, project_root)
    magnitude = config['magnitude']
    if _project_layers is not None:
        responses = magnitude['response_download']
        responses['enabled'] = bool(magnitude['enabled'] and not magnitude.get('response_file'))
        record_value(history, 'magnitude.response_download.enabled', responses['enabled'],
                     'automatic when the project has no local StationXML file')
    if magnitude.get('enabled') and not magnitude.get('response_file') and magnitude.get('response_download', {}).get('enabled'):
        magnitude['response_file'] = str(Path(magnitude['output_file']).with_name('stations.xml'))
        record_value(history, 'magnitude.response_file', magnitude['response_file'],
                     'automatic magnitude output directory')

    from pyquakeloc.model_assets import configure_model
    configure_model(config, strict=True)
    if config['velocity_model'].get('manifest_file'):
        for key in ('travel_time_file','source_profile_file','surface_vp_km_s','surface_vs_km_s','vp_vs_ratio'):
            record_value(history,'velocity_model.'+key,config['velocity_model'][key],config['velocity_model']['manifest_file'])
        for key,value in config['associate']['pyocto']['receiver_elevation'].items():
            record_value(history,'associate.pyocto.receiver_elevation.'+key,value,'velocity model surface velocities')
    selected=config['associate']['engine']
    depth=config['region'].get('depth_range_km')
    if depth is not None:
        for section,key in [('associate',selected),('absolute',None)]:
            target=f'associate.{key}.depth_range_km' if key else 'absolute.depth_range_km'
            if target not in explicit:
                dest=config[section][key] if key else config[section]
                dest['depth_range_km']=list(depth)
                record_value(history,target,list(depth),'region.depth_range_km')
    model=config['velocity_model']
    if model.get('station_delays_file'):
        if 'associate.station_delays_file' not in explicit:
            config['associate']['station_delays_file']=model['station_delays_file']
            record_value(history,'associate.station_delays_file',model['station_delays_file'],'velocity_model.station_delays_file')
        if 'absolute.station_delays.file' not in explicit:
            config['absolute']['station_delays']['file']=model['station_delays_file']
            record_value(history,'absolute.station_delays.file',model['station_delays_file'],'velocity_model.station_delays_file')
        if 'absolute.station_delays.version' not in explicit:
            config['absolute']['station_delays']['version']=model['station_delay_version']
            record_value(history,'absolute.station_delays.version',model['station_delay_version'],'velocity_model.station_delay_version')
    if config['absolute']['hypoinverse']['vp_vs_ratio'] is None:
        config['absolute']['hypoinverse']['vp_vs_ratio']=model['vp_vs_ratio']
        record_value(history,'absolute.hypoinverse.vp_vs_ratio',model['vp_vs_ratio'],'velocity_model.vp_vs_ratio')
    digest_value = yaml.safe_dump(config, sort_keys=True).encode()
    config["_meta"] = {
        "profile": str(profile_path.resolve()),
        "sources": [str(path.resolve()) for path in sources] + [str(p.resolve()) for p, _ in _project_layers or []],
        "sha256": hashlib.sha256(digest_value).hexdigest(),
        "parameter_sources": history,
    }
    return config


def resolve(profile: str | Path, overrides: list[str] | None = None) -> dict[str, Any]:
    """Accept either the 1.2 user file or a legacy profile."""
    candidate = Path(profile).expanduser()
    if candidate.is_file() and read_yaml(candidate).get('format') == 'pyquakeloc.project.1.2':
        from .project import project_layers
        association_engine = None
        for item in overrides or []:
            if item.split('=', 1)[0] == 'associate.engine':
                association_engine = yaml.safe_load(item.split('=', 1)[1])
        return _resolve_legacy(candidate.resolve(), overrides,
                               _project_layers=project_layers(candidate, association_engine))
    return _resolve_legacy(profile, overrides)


def legacy_environment(config: dict[str, Any]) -> dict[str, str]:
    start = _parse_time(config["region"]["start_time"], "region.start_time")
    end = _parse_time(config["region"]["end_time"], "region.end_time")
    absolute = config["absolute"]
    delays = absolute["station_delays"]
    return {
        "SL_ROOT": config["project"]["root"],
        "SL_DATA": config["project"]["data_dir"],
        "SL_OUT": config["project"]["output_dir"],
        "SL_REGION": config["region"]["code"],
        "SL_YEAR": str(start.year), "SL_MON": str(start.month), "SL_DAY": str(start.day),
        "SL_NDAY": str((end - start).days),
        "SL_LATREF": str(config["region"]["center"]["latitude"]),
        "SL_LONREF": str(config["region"]["center"]["longitude"]),
        "SL_MAXRADIUS": str(config["region"].get("station_radius_km",
                                                  config["region"]["search_radius_km"])),
        "SL_SAC": config["download"]["output_dir"],
        "SL_PICKS": config["pick"]["output_dir"],
        "SL_PY": config["runtime"]["python"],
        "SL_PHASENET_ENV": config["runtime"]["phasenet_environment"],
        "SL_PHASENET_DIR": config["runtime"]["phasenet_dir"],
        "SL_PHASENET_MODEL": config["pick"]["model_dir"],
        "SL_RUN_ABSOLUTE": "1" if absolute["enabled"] else "0",
        "SL_ABS_TT": config["velocity_model"]["travel_time_file"],
        "SL_ABS_SURFACE_VP": str(config["velocity_model"]["surface_vp_km_s"]),
        "SL_ABS_SURFACE_VS": str(config["velocity_model"]["surface_vs_km_s"]),
        "SL_ABS_TRIAL_DEPTHS": ",".join(map(str, absolute["trial_depths_km"])),
        "SL_ABS_OFFSETS": ",".join(map(str, absolute["horizontal_offsets_km"])),
        "SL_ABS_PRIMARY": absolute["primary_solution"],
        "SL_ABS_STATION_DELAYS": delays["file"] or "",
        "SL_ABS_STATION_DELAY_VERSION": str(delays["version"]),
        "SL_ABS_STATION_DELAY_MIN_EVENTS": str(delays["minimum_events"]),
        "SL_ABS_STATION_DELAY_MAX_MAD": ("inf" if delays["maximum_mad_s"] is None
                                          else str(delays["maximum_mad_s"])),
        "SL_NBOOT": str(config["bootstrap"]["samples"]),
        "SL_BOOT_SEED": str(config["bootstrap"]["seed"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="norcal", help="Profile name or YAML path")
    parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                        help="Override a dotted configuration key; repeatable")
    parser.add_argument("--format", choices=("yaml", "json", "shell"), default="yaml")
    parser.add_argument("--output", help="Write output to this file instead of stdout")
    parser.add_argument("--check-paths", action="store_true",
                        help="Also require important input files and directories to exist")
    args = parser.parse_args()
    try:
        config = resolve(args.profile, args.set)
        errors = schema_errors(config) + semantic_errors(config)
        if args.check_paths:
            errors += path_errors(config)
        if errors:
            raise ConfigError("Invalid configuration:\n  - " + "\n  - ".join(errors))
        if args.format == "json":
            rendered = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
        elif args.format == "shell":
            rendered = "\n".join(f"export {key}={shlex.quote(value)}"
                                   for key, value in legacy_environment(config).items()) + "\n"
        else:
            rendered = yaml.safe_dump(config, sort_keys=False, allow_unicode=True)
        if args.output:
            output = Path(args.output)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(rendered, encoding="utf-8")
        else:
            sys.stdout.write(rendered)
        return 0
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
