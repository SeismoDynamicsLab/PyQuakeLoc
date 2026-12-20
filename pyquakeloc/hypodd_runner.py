#!/usr/bin/env python3
"""Run the installed hypoDD solver from any working directory.

Solver source: Weiqiang Zhu, PyPI hypodd 0.2.1 (zhuwq0).
Local integration: PyQuakeLoc runner and hypodd_compat weighting guards.
See docs/code_sources.md and engines/5_relocate/UPSTREAM_HYPODD.json.
"""
from __future__ import annotations
import argparse
import importlib
import json
import os
from pathlib import Path
import sys


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', nargs='?', help='hypoDD.inp file; relative data paths use its directory')
    parser.add_argument('--check', action='store_true', help='Check the installed solver import without running relocation')
    args = parser.parse_args(argv)
    if not args.check and not args.input:
        parser.error('Provide a hypoDD.inp file or --check')
    path = Path(args.input).expanduser().resolve() if args.input else None
    if path is not None and not path.is_file():
        parser.error(f'Input file does not exist: {path}')
    engine = Path(__file__).resolve().parent / 'engines/5_relocate'
    if not (engine / 'hypoDD/hypoDD.py').is_file():
        parser.error(f'Missing hypoDD source: {engine}. Run bash setup_online.sh first.')
    # The solver is vendored source, not a separately installed site-package.
    sys.path.insert(0, str(engine))
    solver = importlib.import_module('hypoDD.hypoDD')
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from hypodd_compat import install
    statistics = install(solver)
    if args.check:
        print(json.dumps({'python': sys.executable, 'solver': str(Path(solver.__file__).resolve()),
                          'callable': callable(solver.run_hypoDD),
                          'weighting_guards': True}, indent=2))
        return 0
    os.chdir(path.parent)
    solver.run_hypoDD(str(path))
    print('[hypoDD compatibility] ' + json.dumps(statistics), flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
