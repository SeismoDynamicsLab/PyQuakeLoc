#!/usr/bin/env python3
"""Dispatch stage adapters around the audited numerical programs."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pyquakeloc.runtime import load_resolved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--stage', required=True, choices=(
        'pick', 'associate', 'magnitude', 'quality', 'quality_merge', 'relocate', 'bootstrap'))
    parser.add_argument('--date')
    parser.add_argument('--merge', action='store_true')
    parser.add_argument('--engine', choices=('pyocto', 'gamma'))
    args = parser.parse_args()
    config = load_resolved(args.config)
    from pyquakeloc import adapters
    if args.stage == 'associate':
        if args.engine and args.engine != config['associate']['engine']:
            parser.error('Association engine differs from resolved config')
        if args.date:
            adapters.association_day(config, args.config, args.date)
        elif args.merge:
            adapters.merge_association(config)
        else:
            parser.error('Association requires --date or --merge')
    elif args.stage == 'quality_merge':
        adapters.attach_quality(config)
    elif args.stage == 'bootstrap':
        from pyquakeloc.bootstrap_adapter import run
        run(config, args.config)
    else:
        getattr(adapters, args.stage)(config, args.config)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
