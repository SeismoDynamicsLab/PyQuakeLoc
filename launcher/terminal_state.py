"""Transactional configuration state shared by terminal widgets and tests."""
from __future__ import annotations
import copy
import math
from pathlib import Path
import tempfile

from launcher.core import (Bundle, atomic_write, dump_document, lookup, read_document,
                           resolve_path, run_version_config, version_value)
from launcher.project_tools import changes, edit_value, inspect_project, set_parameter


def validate_model(model):
    """Check the public manifest contract without building a travel-time table."""
    from pyquakeloc.model_spec import normalize_spec
    normalize_spec(model)



class TerminalState:
    def __init__(self, config):
        self.bundle = Bundle(config)
        self.basic, self.advanced = self.bundle.copied()
        self.models = {}

    def model_entry(self):
        path = resolve_path(self.basic['velocity_model']['file'], self.bundle.path.parent)
        if path is None:
            raise ValueError('Select a velocity-model YAML in Basic settings first.')
        if path not in self.models:
            original = read_document(path)
            self.models[path] = [original, copy.deepcopy(original), path.read_text()]
        return path, self.models[path]

    def dirty(self):
        return len(changes(self.bundle, self.basic, self.advanced)) + sum(
            before != current for before, current, _ in self.models.values())

    def apply(self, edits):
        """Parse all fields first; failed native or typed edits change nothing."""
        basic, advanced = copy.deepcopy(self.basic), copy.deepcopy(self.advanced)
        for document, path, text, original in edits:
            if path == 'bootstrap.iteration_timeout_s':
                from pyquakeloc.timeouts import timeout_setting
                value = timeout_setting(text)
            elif isinstance(original, bool):
                value = bool(text)
            elif isinstance(original, str) and '\n' in original:
                value = str(text).rstrip() + '\n'
            elif path.startswith(('versions.inputs.', 'versions.outputs.')):
                value = version_value(path, text)
            elif path == 'inputs.response_file':
                path_text = str(text).strip()
                value = None if path_text in ('', 'null', ':null') else path_text
            elif text == ':null' or (original is None and text in ('', 'null')):
                value = None
            else:
                value = edit_value(str(text), original)
            def finite(item):
                if isinstance(item,float) and not math.isfinite(item):
                    raise ValueError(f'{path}: numeric values must be finite.')
                if isinstance(item,list):
                    for entry in item:finite(entry)
            finite(value)
            if document == 'advanced' and path == 'relocate.hypodd.ph2dt':
                from pyquakeloc.config.weighting import parse_ph2dt
                parse_ph2dt(value)
            set_parameter(basic, advanced, document, path, value)
        self.basic, self.advanced = basic, advanced

    def snapshot(self, folder, *, version_rows=None):
        """Include unsaved physical-model edits with correctly rebased sources."""
        basic = self.basic if version_rows is None else run_version_config(self.basic, version_rows, self.bundle.path.parent)
        config = self.bundle.snapshot(folder, basic, self.advanced)
        path = resolve_path(self.basic['velocity_model']['file'], self.bundle.path.parent)
        if path in self.models and self.models[path][0] != self.models[path][1]:
            model = copy.deepcopy(self.models[path][1]); validate_model(model)
            for record in model.get('sources', []):
                if record.get('path'):
                    record['path'] = str(resolve_path(record['path'], path.parent))
            target = config.parent / 'velocity_model.yaml'
            atomic_write(target, dump_document(model))
            basic = read_document(config)
            basic['velocity_model']['file'] = target.name
            atomic_write(config, dump_document(basic))
        return config

    def check(self):
        try:
            _, (_, model, _) = self.model_entry(); validate_model(model)
        except (ValueError, OSError, KeyError, TypeError) as exc:
            return [dict(level='error', document='model', path=None, message=str(exc))]
        with tempfile.TemporaryDirectory(prefix='pyquakeloc-tui-') as folder:
            config = self.snapshot(Path(folder))
            bundle = Bundle(config)
            return inspect_project(bundle, bundle.basic, bundle.advanced)

    def save(self):
        """Reject stale files and restore earlier writes if a later write fails."""
        originals = dict(self.bundle.original_text)
        updates = {}
        for path, (before, model, text) in self.models.items():
            if before != model:
                validate_model(model)
                originals[path] = text
                updates[path] = dump_document(model)
        for path, text in originals.items():
            if path.read_text() != text:
                raise ValueError(f'File changed outside this terminal; reopen the project: {path}')
        if self.advanced is not None:
            updates[self.bundle.advanced_path] = dump_document(self.advanced)
        updates[self.bundle.path] = dump_document(self.basic)
        written = []
        try:
            for path, text in updates.items():
                atomic_write(path, text); written.append(path)
        except OSError:
            for path in reversed(written):
                atomic_write(path, originals[path])
            raise
        config = self.bundle.path
        self.__init__(config)
