#!/usr/bin/env python3
"""pyquakeloc unified command-line interface."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import sys
import subprocess

import yaml

from pyquakeloc.config import ConfigError, path_errors, resolve, schema_errors, semantic_errors
from pyquakeloc.pipeline import run_pipeline
from pyquakeloc.versions import STAGES
from pyquakeloc.runs import new_run_id, resolve_run, record_run


def duplicate_yaml_errors(path: Path) -> list[str]:
    """Reject repeated keys before running a silently overwritten YAML value."""
    node = yaml.compose(path.read_text(encoding='utf-8'))
    errors, visited = [], set()
    def visit(value, prefix=''):
        if value is None or id(value) in visited:
            return
        visited.add(id(value))
        if isinstance(value, yaml.MappingNode):
            seen = set()
            for key, child in value.value:
                label = str(key.value)
                dotted = f'{prefix}.{label}' if prefix else label
                if label in seen:
                    errors.append(f'Duplicate YAML key {dotted} in {path}:{key.start_mark.line + 1}')
                seen.add(label)
                visit(child, dotted)
        elif isinstance(value, yaml.SequenceNode):
            for index, child in enumerate(value.value):
                visit(child, f'{prefix}[{index}]')
    visit(node)
    return errors


def validated(profile: str, overrides: list[str], check_paths: bool) -> dict:
    config = resolve(profile, overrides)
    errors = []
    sources = [config['_meta']['profile'], *config['_meta']['sources']]
    if config['velocity_model'].get('manifest_file'):
        sources.append(config['velocity_model']['manifest_file'])
    for source in dict.fromkeys(sources):
        errors.extend(duplicate_yaml_errors(Path(source)))
    errors += schema_errors(config)
    if not errors:
        errors += semantic_errors(config)
    if check_paths and not errors:
        errors += path_errors(config)
    if errors:
        raise ConfigError("Invalid configuration:\n  - " + "\n  - ".join(errors))
    return config


def snapshot(config: dict, allow_update=False) -> Path:
    root = Path(config['project']['output_dir'])
    run_dir = root
    run_dir.mkdir(parents=True, exist_ok=True)
    path = run_dir / "resolved_config.yaml"
    if path.is_file():
        existing = yaml.safe_load(path.read_text())
        if existing.get('_meta', {}).get('sha256') != config['_meta']['sha256']:
            if not allow_update:
                raise ConfigError('Run ID already has a different configuration; continue with --resume or stage versions')
            history=run_dir/'manifests';history.mkdir(parents=True,exist_ok=True)
            n=1
            while (history/f'config_{n:03d}.yaml').exists():n+=1
            (history/f'config_{n:03d}.yaml').write_text(path.read_text())
        else:return path
    path.write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True), encoding="utf-8")
    from pyquakeloc.contracts import atomic_json
    from pyquakeloc.config import explain
    atomic_json(run_dir / 'parameter_sources.json',explain(config))
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("interactive", "versions", "verify-demo", "validate", "check", "resolve", "explain", "prepare", "doctor", "report", "run"))
    from pyquakeloc import __version__
    parser.add_argument('--version', action='version', version=__version__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--config', help='Basic YAML settings; defaults to config/basic.yaml')
    group.add_argument('--profile', help='Legacy profile name or YAML path')
    parser.add_argument('--resume', action='store_true', help='Reuse verified stages in the selected/latest run')
    parser.add_argument("--parameter", help="Parameter to inspect with explain; omit to show all")
    parser.add_argument("--run-id", help="Select an existing run for continuation or reporting")
    parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    parser.add_argument("--picker-engine", choices=("seisbench", "phasenet"))
    parser.add_argument("--associate-engine", choices=("pyocto", "gamma"))
    parser.add_argument("--from", dest="start", choices=STAGES, default="download")
    parser.add_argument("--to", dest="end", choices=STAGES, default="bootstrap")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument('--progress', choices=('auto', 'always', 'off'), default=None,
                        help='Terminal progress: auto (default), always, or off')
    parser.add_argument("--verbose", action="store_true",
                        help="also print the full child-process commands")
    parser.add_argument("--check-paths", action="store_true")
    parser.add_argument("--output", help="Resolved YAML destination for the resolve command")
    parser.add_argument('--use',action='append',default=[],metavar='STAGE=VERSION',help='Select an input stage version; repeatable')
    parser.add_argument('--save-version',action='append',default=[],metavar='STAGE=NAME',help='Name an output stage version; default v1')
    args = parser.parse_args()
    if args.progress is not None:
        import os
        os.environ['PYQUAKELOC_PROGRESS'] = args.progress
    if args.command == 'check':
        args.command = 'doctor'
    if args.resume and args.command != 'run':
        parser.error('--resume is available only with run')
    default_config = Path.cwd() / 'config/basic.yaml'
    if not default_config.exists():
        default_config = Path(__file__).resolve().parent.parent / 'config/basic.yaml'
    args.profile = args.profile or args.config or str(default_config)
    try:
        if args.command == 'interactive':
            if args.profile != str(default_config) and not Path(args.profile).is_file():
                parser.error('interactive requires a basic YAML path via --config')
            if args.use or args.save_version or args.set or args.resume or args.run_id or args.dry_run or args.output or args.parameter or args.picker_engine or args.associate_engine or args.check_paths or args.start != 'download' or args.end != 'bootstrap':
                parser.error('interactive accepts --config; select stages and edits inside the menu')
            from pyquakeloc.interactive import main as interactive_main
            return interactive_main(args.profile)
        if args.command == 'verify-demo':
            import json
            from pyquakeloc.demo import verify_demo
            result = verify_demo()
            print(json.dumps(result, indent=2))
            return 0 if result['ok'] else 1
        overrides = list(args.set)
        for option,section in [(args.use,'inputs'),(args.save_version,'outputs')]:
            for item in option:
                if '=' not in item:raise ConfigError('Version selection must use STAGE=VERSION')
                stage,name=item.split('=',1)
                from pyquakeloc.versions import STAGES as version_stages,safe_name
                if stage not in version_stages:
                    raise ConfigError(f'Unknown version stage: {stage}')
                safe_name(name);overrides.append(f'versions.{section}.{stage}={name}')
        if args.picker_engine:
            overrides.append(f"pick.engine={args.picker_engine}")
        if args.associate_engine:
            overrides.append(f"associate.engine={args.associate_engine}")
        if args.command == 'run':
            if args.resume:
                previous = resolve_run(args.profile, args.set, args.run_id)
                args.run_id = previous['project'].get('run_id')
            if args.run_id:
                overrides.append(f'project.run_id={args.run_id}')
        elif args.run_id:
            overrides.append(f'project.run_id={args.run_id}')
        config = validated(args.profile, overrides, args.check_paths)
        if args.command=='run' and (args.start in ('ct','cc') or args.end in ('ct','cc')):
            from pyquakeloc.versions import named_differentials
            if not config['versions'].get('enabled') or not named_differentials(config):
                raise ConfigError('Separate CT and CC runs require versions.enabled and versions.outputs.ct.')
        if args.command=='versions':
            from pyquakeloc.versions import list_versions
            list_versions(config);return 0
        if args.command == 'run' and not args.dry_run and not args.resume and not config.get('versions',{}).get('enabled'):
            existing = Path(config['project']['output_dir']) / 'run.json'
            if existing.exists():
                raise ConfigError('This results directory already contains a recorded run. Use --resume to continue it, or choose a different project.output_dir / --run-id for a new run.')
        if args.command in ('run', 'prepare') and not args.dry_run:
            from pyquakeloc.user_io import check_local_inputs
            from pyquakeloc.user_io import activity
            with activity('Checking local inputs'):
                check_local_inputs(config)
        if args.command == 'report':
            config = resolve_run(args.profile, args.set, args.run_id)
        if args.command in ('prepare', 'run') and not args.dry_run:
            from pyquakeloc.model_assets import configure_model
            print('Preparing velocity model and checking inputs...', flush=True)
            from pyquakeloc.user_io import activity
            with activity('Velocity model preparation'):
                configure_model(config, build=True)
            errors = path_errors(config)
            if errors:
                raise ConfigError('Invalid input paths:\n  - ' + '\n  - '.join(errors))
        if args.command == 'prepare':
            print(config['velocity_model']['travel_time_file'])
            return 0
        if args.command in ('doctor', 'report'):
            from pyquakeloc.release_tools import doctor, report
            result = doctor(config) if args.command == 'doctor' else report(config)
            import json
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return int(args.command == 'doctor' and not result['ok'])
        if args.command == 'explain':
            from pyquakeloc.config import explain
            import json
            print(json.dumps(explain(config,args.parameter),indent=2,ensure_ascii=False))
            return 0
        if args.command == "validate":
            print('Configuration check passed.')
            if args.verbose:
                print(f"Configuration SHA-256: {config['_meta']['sha256']}")
            return 0
        if args.command == "resolve":
            path = Path(args.output) if args.output else snapshot(config)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True), encoding="utf-8")
            print(path)
            return 0
        if args.command=='run' and config.get('versions',{}).get('enabled'):
            from pyquakeloc.versions import run as run_versions
            run_versions(config,args.start,args.end,args.resume,args.dry_run);return 0
        config_path = (Path(config['project']['output_dir']) / 'resolved_config.yaml'
                       if args.dry_run else snapshot(config))
        print(f"Resolved configuration: {config_path}")
        if not args.dry_run:
            record_run(config, 'running', first_stage=args.start, last_stage=args.end)
        try:
            run_pipeline(config, config_path, args.start, args.end, args.dry_run,
                         verbose=args.verbose, resume=args.resume)
        except KeyboardInterrupt:
            if not args.dry_run:
                record_run(config, 'interrupted')
            print('Interrupted. Continue with the same configuration and --resume.', file=sys.stderr)
            return 130
        except Exception as exc:
            if not args.dry_run:
                record_run(config, 'failed', error=f'{type(exc).__name__}: {exc}')
            raise
        if not args.dry_run:
            record_run(config, 'complete', first_stage=args.start, last_stage=args.end)
        if not args.dry_run:
            from pyquakeloc.release_tools import report
            report(config)
        return 0
    except (ConfigError, ValueError, OSError, ImportError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
