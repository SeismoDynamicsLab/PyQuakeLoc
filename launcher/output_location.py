"""Translate the parent-folder editor to the workflow's single results path."""
from __future__ import annotations

import os
from pathlib import Path


def results_directory(basic, config_dir):
    from launcher.core import resolve_path

    project = basic['project']
    folder = resolve_path(project.get('output_dir'), config_dir)
    run_id = project.get('run_id')
    return folder / run_id if folder is not None and run_id else folder


def output_problem(folder):
    if folder is None:
        return 'Choose a results folder in Output location.'
    parent = folder
    while not parent.exists() and parent != parent.parent:
        parent = parent.parent
    if not parent.is_dir():
        return f'The results path crosses a file: {parent}'
    if not os.access(parent, os.W_OK | os.X_OK):
        return f'The results folder cannot be written: {folder}. Choose another location.'
    return ''


class OutputLocation:
    """Keep existing custom paths until the user chooses a new parent folder."""

    def __init__(self, package, config_dir, stored):
        from launcher.core import resolve_path

        self.package = Path(package).resolve()
        self.config_dir = Path(config_dir)
        self.stored = stored
        self.original_folder = resolve_path(stored, config_dir)
        if self.original_folder is None:
            self.initial_text = ''
        elif self.original_folder.name.casefold() == 'results':
            self.initial_text = str(self.original_folder.parent)
        else:
            self.initial_text = str(self.original_folder)

    def folder(self, text):
        text = text.strip()
        if not text:
            return (self.package / 'results').resolve()
        if text == self.initial_text and self.original_folder is not None:
            return self.original_folder
        selected = Path(os.path.expandvars(os.path.expanduser(text)))
        if not selected.is_absolute():
            selected = self.package / selected
        resolved = selected.resolve()
        if selected.name.casefold() == 'results' or resolved.name.casefold() == 'results':
            return resolved
        return (resolved / 'results').resolve()

    def setting(self, text):
        folder = self.folder(text)
        if text.strip() and folder == self.original_folder:
            return self.stored
        if folder == (self.package / 'results').resolve():
            return os.path.relpath(folder, self.config_dir)
        return str(folder)
