#!/usr/bin/env python3
"""Run the original file-based ph2dt with bounded workspace adapters.

Source: Katie Biegel, relocDD-py, commit 323071ac720ee0e5423592ede50be87bb8944db1.
PyQuakeLoc runs pairing only and installs local workspace adapters.
See docs/code_sources.md and engines/5_relocate/UPSTREAM_RELOCDD.json.
"""
from pathlib import Path
import argparse
import runpy
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine-root', type=Path, required=True)
    parser.add_argument('run_input')
    args = parser.parse_args()
    engine = args.engine_root.resolve() / 'engines/5_relocate'
    sys.path.insert(0, str(engine))
    from pyquakeloc.ph2dt_memory import install
    install()
    sys.argv = [str(engine / 'run.py'), args.run_input, '1', '0']
    runpy.run_path(str(engine / 'run.py'), run_name='__main__')


if __name__ == '__main__':
    main()
