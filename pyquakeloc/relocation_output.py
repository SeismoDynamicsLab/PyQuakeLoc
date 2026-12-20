"""Recover origin times omitted by the upstream solver's final file writer.

The upstream .reloc file is retained. Internal source arrays must agree with
its coordinates before they may supply the otherwise unexported time update.
"""
from pathlib import Path

import numpy as np
import pandas as pd

from pyquakeloc.contracts import atomic_json, csv_atomic, load_module


def read_locations(config, outputs):
    outputs = Path(outputs)
    parser = load_module(config['project']['root'], 'engines/6_magnitude/merge_relocated.py',
                         'time_corrected_relocation_parser')
    frame = parser.read_relocated(outputs / 'hypoDD.reloc')
    # Zhuweiqiang's writer already exports the corrected origin time in the
    # standard hypoDD.reloc fields. Do not apply the old bundled-writer-only
    # source-array correction a second time.
    return frame
