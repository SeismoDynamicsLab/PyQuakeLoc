#!/usr/bin/env python3
"""Standalone PyQuakeLoc launcher preview; the numerical package is unchanged."""
from __future__ import annotations
import argparse
import codecs
import copy
import json
import math
import os
from pathlib import Path
import re
import sys
from threading import Thread
import textwrap
import time
from PyQt5 import QtCore, QtGui, QtWidgets as W
from ruamel.yaml import YAML
# Register paths from this file before importing any local program modules.
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
from launcher.output_location import OutputLocation, output_problem, results_directory
from launcher.path_fields import path_kind, output_path
from launcher.core import (Bundle, STAGES, assign, command, display_command, dump_document,
                           lookup, resolve_path, STAGE_NAMES,
                           run_version_rows, apply_run_output, run_output_name, completed_version_choices, editable_run_inputs, named_input_choices, named_input_version,
                           next_run_version, relative_stage_message, run_output_message,
                           run_version_config, run_version_inputs, run_version_summary, saved_output_names,
                           DIFFERENTIAL_STAGES, DIFFERENTIAL_VERSION, MAIN_STAGES, RELATIVE_MODES, RELATIVE_TITLES, STAGE_ORDER,
                           relative_range_summary, relative_step_options,
                           selected_run_range, set_stage_output, stage_output_prefix, stage_version_choices,
                           show_differential_versions, stage_version_label, stage_version_rows, version_scope)
from launcher.workflow_view import (DATA_SOURCES, RUN_TASKS, TASK_HELP, data_source, input_coverage,
                                    input_summary, model_name, output_summary, results_label, route_text, suggested_run_range, task_problem, task_range)
from launcher.interpreter import InterpreterSelection
from launcher.live_progress import output_lines, progress_match, LogFilter, status_text, stage_record
from launcher.project_tools import changes, inspect_project, result_summary, set_control, set_parameter, change_summary, failure_details
from launcher.picker_catalog import fetch_catalog, weight_choices
from launcher.presentation import label as display_label, option_label, NULL_PLACEHOLDERS
LABELS = {'project': 'Project', 'inputs': 'Inputs', 'region': 'Time and region', 'velocity_model': 'Velocity model', 'methods': 'Methods', 'stages': 'Optional stages', 'runtime': 'Runtime', 'name': 'Name', 'output_dir': 'Results directory', 'mode': 'Mode', 'waveform_dir': 'Waveform directory', 'station_file': 'Station file', 'response_file': 'StationXML response', 'picks_dir': 'Existing picks directory', 'model_cache_dir': 'Model weights cache', 'start_time': 'Start time (UTC)', 'end_time': 'End time (UTC)', 'center': 'Center', 'latitude': 'Latitude (deg)', 'longitude': 'Longitude (deg)', 'search_radius_km': 'Search radius km', 'station_radius_km': 'Station radius km', 'depth_range_km': 'Depth range (km)', 'file': 'Velocity model file', 'station_delays_file': 'Station delays file', 'station_delay_version': 'Station delay version', 'picker': 'Picker', 'pretrained': 'Pretrained', 'association': 'Association', 'relative_solver': 'Relative solver', 'magnitude': 'Magnitude', 'quality': 'Quality', 'relative': 'Relative', 'cross_correlation': 'Cross correlation', 'bootstrap': 'Bootstrap', 'pyocto': 'Pyocto', 'gamma': 'Gamma', 'hypoinverse': 'Hypoinverse', 'minimum_p_probability': 'Minimum p probability', 'minimum_s_probability': 'Minimum s probability', 'p_channels': 'P channels', 's_channels': 'S channels', 'corr_method': 'Corr method', 'do_filter': 'Do filter', 'bandpass': 'Bandpass', 'do_resample': 'Do resample', 'resample_fs': 'Resample fs', 'p_window_s': 'P window (s)', 's_window_s': 'S window (s)', 'pre': 'Pre', 'post': 'Post', 'search': 'Search', 'threshold': 'Minimum correlation', 'p_threshold': 'P threshold', 's_threshold': 'S threshold', 'max_correction_s': 'Max correction s', 'peak_edge_margin_s': 'Peak edge margin s', 'peak_exclusion_s': 'Peak exclusion s', 'minimum_peak_margin': 'Minimum peak margin', 'snr_enabled': 'Snr enabled', 'snr_threshold': 'Snr threshold', 'snr_noise_window_s': 'Snr noise window s', 'snr_signal_window_s': 'Snr signal window s', 'minimum_observations_per_pair': 'Minimum observations per pair', 'minimum_stations_per_pair': 'Minimum stations per pair', 'minimum_p_observations_per_pair': 'Minimum p observations per pair', 'minimum_s_observations_per_pair': 'Minimum s observations per pair', 'maximum_pair_lag_mad_s': 'Maximum pair lag mad s', 'maximum_magnitude_difference': 'Maximum magnitude difference', 'require_pair_magnitudes': 'Require pair magnitudes', 'use_gpu': 'Use gpu', 'gpu_device': 'Gpu device', 'gpu_batch': 'Gpu batch', 'io_batch': 'Io batch', 'day_cache_mb': 'Day cache mb', 'hypodd': 'ph2dt / hypoDD', 'ph2dt': 'ph2dt native parameters', 'control': 'hypoDD native controls', 'method': 'Method', 'engine': 'Engine', 'workers': 'Worker processes', 'threads': 'Threads', 'minimum_picks': 'Minimum picks', 'minimum_p_picks': 'Minimum p picks', 'minimum_s_picks': 'Minimum s picks', 'minimum_stations': 'Minimum stations', 'minimum_pick_score': 'Minimum pick score', 'minimum_pick_fraction': 'Minimum pick fraction', 'output_deduplication': 'Output deduplication', 'receiver_elevation': 'Receiver elevation', 'solver': 'Solver', 'phase_uncertainty': 'Phase uncertainty', 'distance_weight': 'Distance weight', 'multistart': 'Multistart', 'uncertainty': 'Uncertainty', 'station_delays': 'Station delays', 'seisbench': 'Seisbench', 'quality_grades': 'Quality grades', 'md': 'Md', 'maximum_pairing_allocation_gb': 'Maximum pairing allocation gb', 'recover_origin_times': 'Recover origin times', 'sigma_p_s': 'Sigma p s', 'sigma_s_s': 'Sigma s s', 'max_iterations': 'Max iterations', 'samples': 'Samples', 'seed': 'Seed', 'iteration_timeout_s': 'Iteration timeout s', 'minimum_success_fraction': 'Minimum success fraction', 'minimum_event_fraction': 'Minimum event fraction'}
SECTIONS = {'Method and channels': 'Method and channels', 'Filtering and resampling': 'Filtering and resampling', 'Phase windows: pre / post / search, seconds': 'Phase windows: pre / post / search, seconds', 'Correlation peaks and phase corrections': 'Correlation peaks and phase corrections', 'Signal-to-noise screening': 'Signal-to-noise screening', 'Event-pair support': 'Event-pair support', 'CPU, GPU and waveform cache': 'CPU, GPU and waveform cache', 'Phase and station support': 'Phase and station support', 'Model and receiver elevation': 'Model and receiver elevation', 'Spatial and temporal matching': 'Spatial and temporal matching', 'Search refinement and execution': 'Search refinement and execution', 'Model and observations': 'Model and observations', 'Clustering and fit': 'Clustering and fit', 'Output cleanup and execution': 'Output cleanup and execution', 'Input and preprocessing': 'Input and preprocessing', 'Phase acceptance': 'Phase acceptance', 'Execution': 'Execution', 'Format and coverage': 'Format and coverage', 'Execution and retries': 'Execution and retries', 'Engine and solution selection': 'Engine and solution selection', 'Model inheritance': 'Model inheritance', 'Observation weights': 'Observation weights', 'Search and solver': 'Search and solver', 'Uncertainty and execution': 'Uncertainty and execution', 'Method and memory budget': 'Method and memory budget', 'Native ph2dt and hypoDD parameters': 'Native ph2dt and hypoDD parameters'}
OPTIONS = {'inputs.mode':['local','fdsn'],'methods.picker':['PhaseNet','EQTransformer','OBSTransformer'],
'methods.association':['pyocto','gamma'],'methods.relative_solver':['lsqr','svd'],
'methods.magnitude':['local_magnitude','duration_magnitude'],
'absolute.engine':['hypoinverse_style'],
**{'velocity_model.stages.'+s:['shared','0d','1d'] for s in ('associate','absolute','relocate')}}

STYLE = '''
QWidget {font-size:16px; color:#293443;}
QMainWindow {background:#f4f6f8;}
QLabel#InlineError {color:#953c30;}
QPushButton#RunStage:checked {background:#e6eef8; border:1px solid #799abc; color:#25476a;}
QLabel#Title {font-size:26px; font-weight:600; color:#182d43;}
QLabel#Subtitle, QLabel#Hint {color:#5d7186; font-size:14px;}
QLabel#ProjectName {color:#324d67; font-weight:600;}
QLabel#RunStatus {color:#233e58; font-weight:600; font-size:18px;}
QLabel#Section {font-size:16px; font-weight:600; color:#435971; padding-top:9px; padding-bottom:4px;}
QFrame#Toolbar, QFrame#Card {background:white; border:1px solid #dce2e9; border-radius:6px;}
QLineEdit, QComboBox, QSpinBox {background:white; border:1px solid #cdd6e0; border-radius:4px; padding:6px 8px; min-height:20px;}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {border:1px solid #3275ad;}
QLineEdit[edited="true"], QComboBox[edited="true"], QPlainTextEdit[edited="true"] {border-color:#b88a40;}
QLineEdit:disabled {background:#f0f2f5; color:#8d98a6;}
QPushButton {background:white; border:1px solid #cdd6e0; border-radius:4px; padding:6px 12px; min-height:20px;}
QPushButton#FieldHelp, QPushButton#FieldReset {background:transparent; border-color:transparent; color:#4c6780;}
QPushButton#FieldHelp:hover, QPushButton#FieldReset:hover {background:#eaf1f8; border-color:#d6e2ee;}
QPushButton:hover {background:#edf3f9; border-color:#9db5cb;}
QPushButton#Primary {background:#28679d; border-color:#28679d; color:white; font-weight:600;}
QPushButton#Primary:hover:enabled {background:#205783;}
QPushButton#Primary:disabled {background:#edf0f4; color:#9ba6b3; border-color:#dce2e9;}
QPushButton:disabled {background:#edf0f4; color:#9ba6b3; border-color:#dce2e9;}
QTabWidget::pane {border:1px solid #dce2e9; background:white; border-radius:4px;}
QTabBar::tab {min-width:108px; padding:10px 15px; background:#edf1f5; color:#607184; border:none; font-weight:600;}
QTabBar::tab:selected {background:white; color:#24689e; border-top:2px solid #3275ad; font-weight:600;}
QListWidget {background:#f5f7fa; border:none; outline:none; padding:8px;}
QListWidget::item {padding:11px 9px; margin:2px; border-radius:4px;}
QListWidget::item:selected {background:#e0edf8; color:#235f90; font-weight:600;}
QScrollArea {background:white; border:none;}
QScrollArea > QWidget > QWidget {background:white;}
QScrollBar:vertical {background:#f1f5f8; border:0; width:9px; margin:2px 0;}
QScrollBar::handle:vertical {background:#b9c8d6; min-height:28px; border-radius:4px;}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0;}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {background:none;}
QToolButton#Fold {text-align:left; background:#f1f5f9; border:1px solid #e1e7ee; border-radius:4px; padding:6px 9px; min-height:20px; font-weight:600;}
QPlainTextEdit {background:#fbfcfe; border:1px solid #d7e0e9; border-radius:4px; padding:10px; selection-background-color:#dbeaf6;}
QPlainTextEdit#Console {background:#202a35; color:#d9e4ee; border:none; padding:14px;}
QCheckBox {spacing:7px;}
QProgressBar {border:none; background:#e6edf4; border-radius:4px; min-height:12px; max-height:12px; text-align:center;}
QProgressBar::chunk {background:#3275ad; border-radius:4px;}
QStatusBar {background:#eef2f6; border-top:1px solid #dce2e9; color:#65788d;}
'''


def compact(value):
    if isinstance(value, list):
        y = YAML(typ='safe');y.default_flow_style=True
        import io
        s=io.StringIO();y.dump(json.loads(json.dumps(value)),s)
        return s.getvalue().strip().removesuffix('\n...')
    return str(value)


class Field(W.QWidget):
    changed = QtCore.pyqtSignal()
    def __init__(self, path, value, browse=False, parent=None, *, choices=None):
        super().__init__(parent)
        self.path,self.original,self.browse=path,copy.deepcopy(value),browse
        self.base_folder=None
        layout=W.QHBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(6)
        if choices is not None:
            self.input=W.QComboBox();self.input.setEditable(True)
            self.input.setInsertPolicy(W.QComboBox.NoInsert)
            self.input.addItems(choices);self.input.setEditText(value)
            self.input.currentTextChanged.connect(self.changed)
            layout.addWidget(self.input,1)
        elif path == 'bootstrap.iteration_timeout_s':
            self.input=W.QComboBox();self.input.setEditable(True)
            self.input.addItems(list(dict.fromkeys([str(value),'600','3600','86400','Inf'])))
            self.input.setCurrentText(str(value));self.input.currentTextChanged.connect(self.changed)
            layout.addWidget(self.input)
        elif path == 'methods.pretrained':
            self.input=W.QComboBox()
            self.input.setEditable(True)
            self.input.setInsertPolicy(W.QComboBox.NoInsert)
            self.input.setEditText('auto' if value is None else value)
            self.input.currentTextChanged.connect(self.changed)
            layout.addWidget(self.input, 1)
        elif isinstance(value,bool):
            self.input=W.QCheckBox('Enabled');self.input.setChecked(value)
            self.input.toggled.connect(self.changed)
            layout.addWidget(self.input);layout.addStretch()
        elif path in OPTIONS:
            self.input=W.QComboBox()
            for choice in OPTIONS[path]:self.input.addItem(option_label(path,choice),choice)
            if str(value) not in OPTIONS[path]:self.input.addItem(option_label(path,value),value)
            self.input.setCurrentIndex(self.input.findData(value))
            self.input.currentTextChanged.connect(self.changed);layout.addWidget(self.input)
        elif isinstance(value,str) and '\n' in value:
            self.input=W.QPlainTextEdit(str(value).rstrip())
            self.input.setFont(QtGui.QFont('DejaVu Sans Mono',12))
            self.input.setFixedHeight(78 if path.endswith('ph2dt') else 330)
            if path in ('relocate.hypodd.ph2dt','relocate.hypodd.control'):
                self.input.setLineWrapMode(W.QPlainTextEdit.NoWrap)
            self.input.textChanged.connect(self.changed);layout.addWidget(self.input)
        else:
            text = '' if value is None else compact(value)
            self.input=W.QLineEdit(text);self.initial=text
            self.input.setPlaceholderText(NULL_PLACEHOLDERS.get(path, 'Not set'))
            if isinstance(value,float):
                validator=QtGui.QDoubleValidator(self);validator.setLocale(QtCore.QLocale.c());self.input.setValidator(validator)
            elif isinstance(value,int):self.input.setValidator(QtGui.QIntValidator(-2147483647,2147483647,self))
            self.input.textChanged.connect(self.changed);layout.addWidget(self.input,1)
            if browse:
                button=W.QPushButton('Choose folder' if path_kind(path)=='directory' else 'Choose file');button.setSizePolicy(W.QSizePolicy.Minimum,W.QSizePolicy.Fixed);button.clicked.connect(self.choose);layout.addWidget(button)

    def set_value(self,value):
        if isinstance(self.input,W.QCheckBox):self.input.setChecked(value)
        elif isinstance(self.input,W.QComboBox):
            self.input.setCurrentText('auto' if self.path=='methods.pretrained' and value is None else option_label(self.path,value))
        elif isinstance(self.input,W.QPlainTextEdit):self.input.setPlainText(str(value).rstrip())
        else:self.input.setText('' if value is None else compact(value))

    def choose(self):
        initial=str(resolve_path(self.input.text(),self.base_folder)) if self.base_folder and self.input.text().strip() not in ('','null','~') else str(self.base_folder or Path.home())
        if path_kind(self.path)=='directory':
            path=W.QFileDialog.getExistingDirectory(self,'Waveform root — contains YYYYMMDD folders' if self.path=='inputs.waveform_dir' else 'Choose folder',initial)
        elif output_path(self.path):
            path,_=W.QFileDialog.getSaveFileName(self,'Select output file',initial,'All files (*)')
        else:
            path,_=W.QFileDialog.getOpenFileName(self,'Select file',initial,'All files (*)')
        if path:self.input.setText(os.path.relpath(path,self.base_folder) if self.base_folder else path)

    def value(self):
        original=self.original
        if self.path == 'bootstrap.iteration_timeout_s':
            from pyquakeloc.timeouts import timeout_setting
            return timeout_setting(self.input.currentText())
        if isinstance(self.input,W.QCheckBox):return self.input.isChecked()
        if isinstance(self.input,W.QComboBox):
            if self.path in ('absolute.engine','inputs.mode'):return self.input.currentData()
            if self.path.startswith(('versions.inputs.','versions.outputs.')):
                from launcher.core import version_value
                return version_value(self.path,self.input.currentText())
            return self.input.currentText()
        if isinstance(self.input,W.QPlainTextEdit):return self.input.toPlainText().rstrip()+'\n'
        text=self.input.text()
        if text==self.initial:return copy.deepcopy(original)
        if self.browse:return None if text.strip() in ('','null','~') else text.strip()
        try:
            if original is None:
                value=YAML(typ='safe').load(text)
            elif isinstance(original,int):value=int(text)
            elif isinstance(original,float):value=float(text)
            elif isinstance(original,list):
                value=YAML(typ='safe').load(text)
                if not isinstance(value,list):raise ValueError('Enter a YAML list, e.g. [1.0, 10.0]')
            else:return text
            if isinstance(value,float) and not math.isfinite(value):raise ValueError('Numeric values must be finite')
            return value
        except (ValueError,TypeError) as exc:
            raise ValueError(f'{self.path}: {exc}') from exc


class ReadableTabBar(W.QTabBar):
    def tabSizeHint(self,index):
        size=super().tabSizeHint(index)
        font=QtGui.QFont(self.font())
        font.setBold(True)
        text_width=QtGui.QFontMetrics(font).horizontalAdvance(self.tabText(index))
        size.setWidth(max(size.width(),text_width+40))
        return size


class OutputFolderField(W.QWidget):
    changed=QtCore.pyqtSignal()

    def __init__(self, location):
        super().__init__()
        self.location=location
        self.original=location.stored
        layout=W.QHBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.input=W.QLineEdit(location.initial_text)
        self.input.setPlaceholderText(str(location.package))
        self.input.setAccessibleName('Output parent folder')
        self.input.textChanged.connect(self.changed)
        layout.addWidget(self.input,1)
        browse=W.QPushButton('Browse…');browse.clicked.connect(self.browse)
        layout.addWidget(browse)

    def value(self):
        return self.location.setting(self.input.text())

    def browse(self):
        initial=self.location.folder(self.input.text())
        if initial.name.casefold()=='results' or not initial.is_dir():
            initial=initial.parent
        folder=W.QFileDialog.getExistingDirectory(self,'Choose output parent folder',str(initial))
        if folder:
            self.input.setText(folder)


class Fold(W.QWidget):
    def __init__(self,title,opened=True):
        super().__init__()
        layout=W.QVBoxLayout(self);layout.setContentsMargins(0,5,0,3);layout.setSpacing(5)
        self.button=W.QToolButton();self.button.setObjectName('Fold');self.button.setText(title)
        self.button.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self.button.setSizePolicy(W.QSizePolicy.Expanding,W.QSizePolicy.Fixed)
        self.button.setCheckable(True);self.button.setChecked(opened)
        self.body=W.QWidget();self.body_layout=W.QVBoxLayout(self.body);self.body_layout.setContentsMargins(10,3,10,6)
        self.body_layout.setSpacing(8)
        layout.addWidget(self.button);layout.addWidget(self.body)
        self.button.toggled.connect(self.toggle);self.toggle(opened)
    def toggle(self,value):
        self.body.setVisible(value);self.button.setArrowType(QtCore.Qt.DownArrow if value else QtCore.Qt.RightArrow)


class MainWindow(W.QMainWindow):
    catalog_loaded = QtCore.pyqtSignal(str, object, str)

    def __init__(self, package, config=None):
        super().__init__();self.package=Path(package).resolve()
        if not (self.package/'pyquakeloc/__init__.py').is_file() or not (self.package/'pyquakeloc/__main__.py').is_file():
            raise RuntimeError('Incomplete program folder: '+str(self.package)+'. Extract the complete release, including the pyquakeloc source folder.')
        self.dirty=False;self.proc=None;self.close_after_stop=False
        self.weight_catalogs = {}
        self.loading_catalogs = set()
        self.catalog_loaded.connect(self.finish_weight_catalog)
        self.preview_settings = None
        self.coverage_timer = QtCore.QTimer(self, singleShot=True, interval=200)
        self.coverage_timer.timeout.connect(self.update_basic_summary)
        self.bundle=None;self.bindings=[];self.pages={};self.field_rows={};self.folds=[];self.syncing=False;self.help=self.load_help()
        self.setWindowTitle('PyQuakeLoc - Project launcher');self.resize(1230,930);self.setMinimumSize(1040,720)
        self.setStyleSheet(STYLE)
        root=W.QWidget();self.setCentralWidget(root);layout=W.QVBoxLayout(root);layout.setContentsMargins(24,17,24,14);layout.setSpacing(14)
        toolbar=W.QFrame();toolbar.setObjectName('Toolbar')
        heading=W.QHBoxLayout(toolbar);heading.setContentsMargins(14,9,14,9);heading.setSpacing(12)
        title=W.QLabel('PyQuakeLoc');title.setObjectName('Title');heading.addWidget(title)
        version=W.QLabel('1.0');version.setObjectName('Hint');heading.addWidget(version)
        self.project_name=W.QLabel();self.project_name.setObjectName('ProjectName')
        self.project_name.setTextFormat(QtCore.Qt.PlainText)
        self.project_name.setSizePolicy(W.QSizePolicy.Ignored,W.QSizePolicy.Preferred)
        heading.addWidget(self.project_name,1)
        self.loaded_label=W.QLabel();self.loaded_label.setObjectName('Hint');heading.addWidget(self.loaded_label)
        self.project_button=W.QPushButton('Project');heading.addWidget(self.project_button)
        project_menu=W.QMenu(self.project_button)
        project_menu.addAction('Open settings…',self.open_config)
        project_menu.addAction('Save project',self.new_project)
        project_menu.addSeparator()
        project_menu.addAction('Change package folder…',self.choose_package)
        project_menu.addAction('Project and package paths…',self.show_project_paths)
        self.project_button.setMenu(project_menu)
        self.environment_button=W.QPushButton('Environment');heading.addWidget(self.environment_button)
        environment_menu=W.QMenu(self.environment_button)
        environment_menu.addAction('Choose or repair environment…',self.open_environment)
        environment_menu.addAction('Python interpreter…',self.choose_python)
        self.environment_button.setMenu(environment_menu)
        self.save_button=W.QPushButton('Save settings');self.save_button.clicked.connect(self.save)
        heading.addWidget(self.save_button)
        layout.addWidget(toolbar)
        self.tabs=W.QTabWidget()
        self.tabs.setTabBar(ReadableTabBar(self.tabs))
        self.tabs.setElideMode(QtCore.Qt.ElideNone)
        self.tabs.setUsesScrollButtons(True)
        layout.addWidget(self.tabs,1)
        self.project_page=W.QWidget();self.params_page=W.QWidget();self.run_page=W.QWidget()
        self.output_page=W.QWidget()
        self.tabs.addTab(self.project_page,'Basic settings');self.tabs.addTab(self.params_page,'Advanced')
        self.tabs.addTab(self.output_page,'Output location');self.tabs.addTab(self.run_page,'Run and logs')
        self.review_page=W.QWidget();self.results_page=W.QWidget()
        self.tabs.addTab(self.review_page,'Checks');self.tabs.addTab(self.results_page,'Results')
        self.versions_page=W.QWidget()
        self.versions_page.setSizePolicy(W.QSizePolicy.Preferred,W.QSizePolicy.Minimum)
        self.tabs.currentChanged.connect(self.refresh_selected_page)
        self.build_review();self.build_results()
        self.build_run()
        self.statusBar().showMessage('Ready - no computation starts automatically')
        self.timer=QtCore.QTimer(self);self.timer.timeout.connect(self.update_elapsed)
        self.environment_timer=QtCore.QTimer(self);self.environment_timer.timeout.connect(self.sync_interpreter);self.environment_timer.start(1000)
        path=Path(config) if config else self.package/'config/basic.yaml'
        self.load(path)

    def load_help(self):
        result={}
        path=self.package/'docs/parameters.md'
        if path.exists():
            for line in path.read_text().splitlines():
                found=re.match(r'\|\s*`([^`]+)`\s*\|',line)
                if found:result[found[1]]=line.strip('|').split('|')[-1].strip().replace('`','')
        return result

    def clear_layout(self,widget):
        if widget.layout():
            while widget.layout().count():
                item=widget.layout().takeAt(0)
                if item.widget():item.widget().deleteLater()
        else:W.QVBoxLayout(widget)
        return widget.layout()

    def load(self,path):
        try:
            self.bundle=Bundle(path);self.bindings=[];self.field_rows={};self.pages={};self.folds=[]
            self.source_field_groups=[]
            self.source_mode = data_source(self.bundle.basic)
            self.waveform_mode = self.bundle.basic['inputs']['mode']
            self.preview_settings = None
            self.display_project_name(self.bundle.basic['project']['name'])
            self.version_settings=copy.deepcopy(self.bundle.basic['versions'])
            self.version_editor_open=False
            self.version_paths_open=False
            self.version_rows=[]
            with QtCore.QSignalBlocker(self.relative_mode):
                self.relative_mode.setCurrentIndex(self.relative_mode.findData('full'))
            for combo in (self.relative_first,self.relative_last):
                with QtCore.QSignalBlocker(combo):
                    combo.clear()
            self.build_project();self.build_params();self.build_output_location()
            with QtCore.QSignalBlocker(self.run_task):
                self.run_task.setCurrentIndex(self.run_task.findData('custom'))
            self.suggested_range = None
            self.refresh_run_task()
            self.refresh_output_location();self.refresh_results()
            self.update_basic_summary()
            self.dirty=False;self.loaded_label.setText('Settings loaded')
            self.statusBar().showMessage('Ready - browse groups or search parameters')
        except Exception as exc:self.error(str(exc))

    def field_edited(self,document,path,field):
        self.mark_dirty()
        if document=='basic' and path=='velocity_model.file':self.refresh_model_summary()
        if document=='basic' and path=='methods.association':
            for fold in self.params_page.findChildren(Fold):
                engine=getattr(fold,'engine_key',None)
                if engine:
                    selected=engine==field.value()
                    fold.button.setText(('PyOcto' if engine=='pyocto' else 'GaMMA')+(' - selected engine' if selected else ' - inactive engine settings'))
                    fold.button.setChecked(selected)
        try:modified=field.value()!=field.original
        except ValueError:modified=True
        field.input.setProperty('edited',modified)
        field.input.style().unpolish(field.input);field.input.style().polish(field.input)
        if hasattr(field,'reset_button'):field.reset_button.setVisible(modified)
        if document == 'basic' and path == 'project.name':
            self.display_project_name(field.value())
        if document == 'basic' and path == 'inputs.response_file':
            self.response_provider_row.setVisible(not field.value())
        if self.syncing:return
        self.syncing=True
        try:
            for d,p,f in self.bindings:
                if d==document and p==path and f is not field and f.value()!=field.value():f.set_value(field.value())
            if (document=='basic' and path in ('methods.relative_solver','stages.cross_correlation')) or (document=='advanced' and path=='relocate.hypodd.control'):
                basic,advanced=self.bundle.copied()
                for d,p,f in self.bindings:
                    if (d,p) in [('basic','methods.relative_solver'),('basic','stages.cross_correlation'),('advanced','relocate.hypodd.control')]:assign(basic if d=='basic' else advanced,p,f.value())
                set_parameter(basic,advanced,document,path,field.value())
                for d,p,f in self.bindings:
                    if (d,p) in [('basic','methods.relative_solver'),('basic','stages.cross_correlation'),('advanced','relocate.hypodd.control')] and f is not field:
                        value=lookup(basic if d=='basic' else advanced,p)
                        if f.value()!=value:f.set_value(value)
                self.statusBar().showMessage('Solver and native ISOLV / IDAT synchronized')
        except (ValueError,KeyError,TypeError) as exc:
            self.statusBar().showMessage('Editing; validation will check: '+str(exc))
        finally:self.syncing=False
        if document == 'basic' and path == 'methods.picker':
            for _, key, editor in self.bindings:
                if key == 'methods.pretrained':
                    self.update_weight_choices(editor)
        if not modified:
            try:
                self.dirty=bool(changes(self.bundle,*self.collect()))
            except (ValueError,TypeError,KeyError):
                self.dirty=True
            if not self.dirty:self.loaded_label.setText('Settings loaded')
        if path.startswith(('download.', 'inputs.', 'region.', 'methods.', 'velocity_model.')) or path == 'pick.sac_glob':
            self.coverage_timer.start()
        if path == 'inputs.picks_dir' or path.startswith('stages.'):
            self.refresh_run_task()
        elif path in ('project.output_dir','project.run_id'):
            self.refresh_output_location()
            self.refresh_version_choices()

    def picker_name(self):
        for _, key, field in self.bindings:
            if key == 'methods.picker':
                return field.value()
        return self.bundle.basic['methods']['picker']

    def update_weight_choices(self, field):
        model = self.picker_name()
        choices = weight_choices(model, self.weight_catalogs.get(model))
        combo = field.input
        value = combo.currentText()
        with QtCore.QSignalBlocker(combo):
            combo.clear()
            combo.addItems(list(choices))
            combo.setEditText(value)
        field.weight_description.setText(choices.get(value, f'Custom weight name for {model}.'))

    def refresh_weight_catalog(self):
        model = self.picker_name()
        if model in self.loading_catalogs:
            return
        self.loading_catalogs.add(model)
        self.statusBar().showMessage(f'Loading the SeisBench weight catalog for {model}…')

        def load():
            try:
                result, error = fetch_catalog(model), ''
            except (RuntimeError, ValueError, OSError) as exc:
                result, error = None, str(exc)
            try:
                self.catalog_loaded.emit(model, result, error)
            except RuntimeError:
                pass  # The launcher closed during the request.

        Thread(target=load, daemon=True).start()

    def finish_weight_catalog(self, model, result, error):
        self.loading_catalogs.discard(model)
        if error:
            self.statusBar().showMessage(error, 18000)
            return
        self.weight_catalogs[model] = result
        if self.picker_name() == model:
            for _, key, field in self.bindings:
                if key == 'methods.pretrained':
                    self.update_weight_choices(field)
        self.statusBar().showMessage(f'SeisBench lists {len(result)} weights for {model}.', 10000)

    def build_review(self):
        layout=W.QVBoxLayout(self.review_page)
        note=W.QLabel('Check unsaved settings. Double-click an issue to edit its parameter. No models or locations are computed.');note.setWordWrap(True);layout.addWidget(note)
        self.issues=W.QTreeWidget();self.issues.setHeaderLabels(['Status','Parameter','Message']);self.issues.setColumnWidth(1,280)
        self.issues.itemDoubleClicked.connect(lambda item,column:self.jump_field(item.data(0,QtCore.Qt.UserRole)))
        layout.addWidget(self.issues,1)
        self.change_view=W.QPlainTextEdit();self.change_view.setReadOnly(True);self.change_view.setMaximumHeight(220);layout.addWidget(self.change_view)
        buttons=W.QHBoxLayout();check=W.QPushButton('Check again');check.clicked.connect(self.check_current);buttons.addWidget(check)
        review=W.QPushButton('Refresh changes');review.clicked.connect(self.show_changes);buttons.addWidget(review)
        details=W.QPushButton('View full changes');details.clicked.connect(self.show_full_changes);buttons.addWidget(details);buttons.addStretch();layout.addLayout(buttons)

    def show_changes(self):
        try:
            basic,advanced=self.collect()
            items=changes(self.bundle,basic,advanced)
            self.change_view.setPlainText('\n\n'.join(f'{d}.{p}\n{change_summary(old,new)}' for d,p,old,new in items) or 'No unsaved changes')
            self.tabs.setCurrentWidget(self.review_page)
        except Exception as exc:self.error(str(exc))

    def show_full_changes(self):
        try:
            basic,advanced=self.collect()
            text='\n\n'.join(f'{doc}.{path}\nPrevious:\n{before}\nCurrent:\n{after}' for doc,path,before,after in changes(self.bundle,basic,advanced)) or 'No unsaved changes.'
            dialog=W.QDialog(self);dialog.setWindowTitle('Full parameter changes');dialog.resize(800,600)
            layout=W.QVBoxLayout(dialog);view=W.QPlainTextEdit(text);view.setReadOnly(True);layout.addWidget(view)
            close=W.QDialogButtonBox(W.QDialogButtonBox.Close);close.rejected.connect(dialog.reject);layout.addWidget(close);dialog.exec_()
        except (ValueError,KeyError,TypeError) as exc:self.error(str(exc))

    def check_current(self, *, continue_to_run=False):
        self.issues.clear()
        self.tabs.setCurrentWidget(self.review_page)
        try:
            basic,advanced=self.collect()
            issues=inspect_project(self.bundle,basic,advanced)
            if self.source_mode == 'picks' and not basic['inputs'].get('picks_dir'):
                issues.insert(0,dict(level='error',document='basic',path='inputs.picks_dir',
                                     message='Choose a folder containing the existing daily picks.csv files.'))
            for issue in issues:
                item=W.QTreeWidgetItem(['Error' if issue['level']=='error' else 'Suggestion',issue.get('path') or 'Settings',issue['message']])
                item.setData(0,QtCore.Qt.UserRole,(issue.get('document'),issue.get('path')));self.issues.addTopLevelItem(item)
            if not issues:self.issues.addTopLevelItem(W.QTreeWidgetItem(['Passed','','Settings and input file checks passed.']))
            self.show_changes()
            errors=sum(issue['level']=='error' for issue in issues)
            self.statusBar().showMessage(f'Check finished: {errors} error(s), {len(issues)-errors} suggestion(s). Double-click an issue to edit.')
            if continue_to_run:
                if errors:
                    issue = next(item for item in issues if item['level'] == 'error')
                    self.jump_field((issue.get('document'), issue.get('path')))
                    self.statusBar().showMessage(issue['message'])
                else:
                    self.tabs.setCurrentWidget(self.run_page)
                    self.refresh_run_task()
            return not errors
        except Exception as exc:
            self.issues.addTopLevelItem(W.QTreeWidgetItem(['Error','Settings',str(exc)]));return False

    def jump_field(self,target):
        if not target or not target[1]:return
        document,path=target
        if document=='basic' and path=='project.output_dir':
            self.tabs.setCurrentWidget(self.output_page)
            self.output_field.input.setFocus()
            return
        if document=='basic' and path.startswith('versions.'):
            self.tabs.setCurrentWidget(self.run_page)
            _,section,key=path.split('.')
            if section=='inputs' and key in editable_run_inputs(self.version_rows):
                self.set_version_editor(True)
                field=self.version_fields[path]
                self.run_scroll.ensureWidgetVisible(field)
                field.input.setFocus()
            elif section=='outputs':
                self.stage_output_fields.get(key,self.batch_version).setFocus()
            return
        stage_page='download' if document=='basic' and path.startswith('download.') else path.rsplit('.',1)[-1] if document=='basic' and path.startswith('velocity_model.stages.') else None
        if stage_page:
            self.tabs.setCurrentWidget(self.params_page);self.search.clear()
            if stage_page not in self.page_meta:return
            self.stage_list.setCurrentRow(self.page_meta.index(stage_page));scroll=self.pages[stage_page]
        elif document=='basic':
            self.tabs.setCurrentWidget(self.project_page)
            scroll=self.basic_scroll
        else:
            self.tabs.setCurrentWidget(self.params_page);self.search.clear()
            matches=[(len(key),i,key) for i,key in enumerate(self.page_meta) if path==key or path.startswith(key+'.')]
            if not matches:return
            _,index,key=max(matches);self.stage_list.setCurrentRow(index);scroll=self.pages[key]
        field=next((f for d,p,f in self.bindings
                    if d==document and p==path and scroll.widget().isAncestorOf(f)),None)
        if field:
            parent = field.parentWidget()
            while parent is not None and parent is not scroll:
                if isinstance(parent, Fold):
                    parent.button.setChecked(True)
                parent = parent.parentWidget()
            W.QApplication.processEvents()
            scroll.ensureWidgetVisible(field)
            field.input.setFocus()

    def refresh_selected_page(self,_):
        page=self.tabs.currentWidget()
        if page==self.run_page:
            self.refresh_version_choices()
        elif page==self.output_page:
            self.refresh_output_location()
        elif page==self.results_page:
            self.refresh_results()

    def build_output_location(self):
        layout=self.clear_layout(self.output_page);layout.setContentsMargins(20,16,20,16)
        card=W.QFrame();card.setObjectName('Card')
        form=W.QFormLayout(card);form.setContentsMargins(14,12,14,12)
        form.setHorizontalSpacing(14);form.setVerticalSpacing(10)
        path='project.output_dir'
        location=OutputLocation(self.package,self.bundle.path.parent,self.bundle.basic['project']['output_dir'])
        self.output_field=OutputFolderField(location)
        self.bindings.append(('basic',path,self.output_field))
        self.output_field.changed.connect(lambda:self.field_edited('basic',path,self.output_field))
        form.addRow('Output parent folder',self.output_field)

        self.output_preview=W.QLabel();self.output_preview.setWordWrap(True)
        self.output_preview.setTextFormat(QtCore.Qt.PlainText)
        self.output_preview.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        form.addRow('Results will be saved in',self.output_preview)
        self.output_warning=W.QLabel();self.output_warning.setWordWrap(True)
        self.output_warning.setTextFormat(QtCore.Qt.PlainText)
        self.output_warning.setStyleSheet('color: #a12e25;')
        form.addRow('',self.output_warning)
        actions=W.QHBoxLayout()
        reset=W.QPushButton('Use package default')
        reset.clicked.connect(self.output_field.input.clear)
        actions.addWidget(reset)
        self.open_output_button=W.QPushButton('Open results folder')
        self.open_output_button.clicked.connect(self.open_results)
        actions.addWidget(self.open_output_button)
        actions.addStretch()
        form.addRow('',actions)
        layout.addWidget(card);layout.addStretch()

    def refresh_output_location(self):
        if not hasattr(self,'output_preview'):
            return
        try:
            basic,_=self.collect()
            folder=results_directory(basic,self.bundle.path.parent)
            text=str(folder) if folder is not None else ''
            problem=output_problem(folder)
            self.open_output_button.setEnabled(folder is not None and folder.is_dir())
        except (OSError,ValueError,KeyError) as exc:
            folder=None; text='';problem=str(exc)
            self.open_output_button.setEnabled(False)
        self.output_preview.setText(text)
        self.output_warning.setText(problem)
        self.output_warning.setVisible(bool(problem))
        run_label = results_label(folder, self.package)
        self.run_output_hint.setText(f'Results folder  {run_label}' if run_label else '')

    def build_results(self):
        layout=W.QVBoxLayout(self.results_page)
        self.result_status=W.QLabel('No results yet');self.result_status.setWordWrap(True);layout.addWidget(self.result_status)
        self.result_table=W.QTreeWidget();self.result_table.setHeaderLabels(['Catalog','Version','Events','File location'])
        self.result_table.header().setSectionResizeMode(0,W.QHeaderView.ResizeToContents)
        self.result_table.header().setSectionResizeMode(1,W.QHeaderView.ResizeToContents)
        self.result_table.header().setSectionResizeMode(2,W.QHeaderView.ResizeToContents)
        self.result_table.itemDoubleClicked.connect(lambda item,column:QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(item.data(0,QtCore.Qt.UserRole))))
        layout.addWidget(self.result_table,1)
        note=W.QLabel('Counts show valid magnitudes or relocated events out of the total, where applicable. Double-click a row to open its catalog.');note.setWordWrap(True);layout.addWidget(note)
        buttons=W.QHBoxLayout();refresh=W.QPushButton('Refresh results');refresh.clicked.connect(self.refresh_results);buttons.addWidget(refresh)
        folder=W.QPushButton('Open results folder');folder.clicked.connect(self.open_results);buttons.addWidget(folder);buttons.addStretch();layout.addLayout(buttons)

    def refresh_results(self):
        if not self.bundle:return
        try:
            basic,_=self.collect();result=result_summary(self.bundle,basic)
            self.result_status.setText('Run folder: '+result['run_folder']+'\nStatus: '+result['status'].replace('_',' ').capitalize())
            self.result_table.clear()
            labels={'associate':'Association catalog','association':'Association catalog',
                    'absolute':'Absolute catalog','magnitude':'Magnitude catalog',
                    'absolute_uncertainty':'Absolute location quality','relocate':'Relative catalog',
                    'relative':'Relative catalog','combined':'Combined catalog',
                    'bootstrap':'Bootstrap uncertainty','uncertainty':'Uncertainty catalog'}
            for row in result['catalogs']:
                total=row.get('total_events',row['events']);count=str(row['events'])
                if row.get('count_kind') in ('relocated','valid magnitudes'):count+=f' / {total}'
                stage, _, version = row['stage'].partition('/')
                item=W.QTreeWidgetItem([labels.get(stage,stage),version,count,row['path']])
                item.setData(0,QtCore.Qt.UserRole,row['path'])
                item.setToolTip(0,row.get('description',''));item.setToolTip(2,f"{row['events']} {row.get('count_kind','events')} / {total} total rows")
                self.result_table.addTopLevelItem(item)
        except Exception as exc:self.result_status.setText(str(exc))

    def mark_dirty(self):
        self.dirty=True;self.loaded_label.setText('Unsaved changes')

    def label(self,path):
        label=W.QLabel(display_label(path))
        label.setTextFormat(QtCore.Qt.PlainText);label.setWordWrap(True)
        label.setMinimumWidth(180)
        label.setStyleSheet('font-size:16px; color:#435971;')
        return label

    def parameter_info(self,path):
        from launcher.help_view import show_parameter_help
        show_parameter_help(self,path)

    def field(self,path,value,document,*,browse=False):
        field=Field(path,value,browse=browse)
        field.base_folder=self.bundle.path.parent if document=='basic' or self.bundle.advanced_path is None else self.bundle.advanced_path.parent
        reset=W.QPushButton('Reset');reset.setObjectName('FieldReset');reset.setAccessibleName(f'Reset {display_label(path)}')
        reset.clicked.connect(lambda:field.set_value(field.original));field.layout().addWidget(reset)
        field.reset_button=reset
        reset.hide()
        info=W.QPushButton('?');info.setObjectName('FieldHelp');info.setFixedWidth(32);info.setAccessibleName(f'Help for {display_label(path)}')
        info.clicked.connect(lambda:self.parameter_info(path));field.layout().addWidget(info)
        field.changed.connect(lambda:self.field_edited(document,path,field));self.bindings.append((document,path,field))
        return field

    def row(self,path,value,document,label_width=205):
        row=W.QWidget();layout=W.QHBoxLayout(row);layout.setContentsMargins(0,1,0,1);layout.setSpacing(14)
        label=self.label(path);label.setFixedWidth(label_width);layout.addWidget(label,0,QtCore.Qt.AlignTop)
        label.setContentsMargins(0,6,0,0)
        row.field_label=label
        browse=path_kind(path) is not None
        field=self.field(path,value,document,browse=browse);layout.addWidget(field,1)
        if path == 'methods.pretrained':
            refresh=W.QPushButton('Refresh list')
            refresh.clicked.connect(self.refresh_weight_catalog)
            field.layout().insertWidget(1, refresh)
            description=W.QLabel()
            description.setTextFormat(QtCore.Qt.PlainText)
            description.setWordWrap(True)
            description.setObjectName('Hint')
            field.weight_description=description
            layout.removeWidget(field)
            controls=W.QVBoxLayout()
            controls.setSpacing(4)
            controls.addWidget(field)
            controls.addWidget(description)
            layout.addLayout(controls, 1)

            def changed_weight():
                model = self.picker_name()
                choices = weight_choices(model, self.weight_catalogs.get(model))
                description.setText(choices.get(field.value(), f'Custom weight name for {model}.'))

            field.changed.connect(changed_weight)
            self.update_weight_choices(field)
        if path == 'magnitude.relocated_only':
            field.input.setEnabled(False)
        self.field_rows.setdefault(document,[]).append((path,row));return row

    def comments_before(self,mapping,key,document='advanced'):
        # Read the actual preceding comment lines: YAML libraries may attach
        # a group comment to the preceding value instead of the following key.
        comments=''
        try:
            source=self.bundle.path if document=='basic' else self.bundle.advanced_path
            lines=self.bundle.original_text[source].splitlines()
            index=mapping.lc.key(key)[0]-1
            before=[]
            while index>=0:
                line=lines[index].strip()
                if line and not line.startswith('#'):break
                if line.startswith('#'):before.append(line)
                index-=1
            comments='\n'.join(reversed(before))
        except (AttributeError,KeyError,TypeError,IndexError):
            metadata=getattr(mapping,'ca',None)
            tokens=metadata.items.get(key) if metadata else None
            if tokens and tokens[1]:comments=''.join(t.value for t in tokens[1])
        heads=[line.strip().lstrip('#').strip().strip('- ').strip() for line in comments.splitlines() if line.strip().startswith('#')]
        heads=[head for head in heads if any(ch.isalnum() for ch in head)]
        explicit=[head for head in heads if re.match(r'^\[[A-Z0-9.\-]+\]',head)]
        return explicit[-1] if explicit else (heads[-1] if heads else None)

    def render_mapping(self,mapping,path,document,layout):
        keys=list(mapping);skip=set()
        for key in keys:
            if key in skip:continue
            value=mapping[key];full=f'{path}.{key}' if path else key
            if full in ('velocity_model.stages','magnitude.response_download'):continue
            comment=self.comments_before(mapping,key,document)
            if path=='relocate' and key in ('cross_correlation','hypodd'):comment=None
            elif (path=='relocate' or path.startswith('relocate.')) and comment:comment=re.sub(r'^\[[A-Z0-9.\-]+\]\s*','',comment)
            if comment and full!='methods.pretrained' and 'ACTIVE ONLY WHEN' not in comment:
                heading=W.QLabel(SECTIONS.get(comment,comment));heading.setObjectName('Section');heading.setWordWrap(True);layout.addWidget(heading)
            if key=='p_window_s' and 's_window_s' in mapping and path=='relocate.cross_correlation':
                table=W.QWidget();grid=W.QGridLayout(table);grid.setContentsMargins(0,4,0,4)
                for i,title in enumerate(['Phase','Before (s)','After (s)','Search (s)']):
                    label=W.QLabel(title);label.setStyleSheet('color:#698097;');grid.addWidget(label,0,i)
                for j,phase in enumerate(['p','s'],1):
                    grid.addWidget(W.QLabel(phase.upper()),j,0)
                    for k,name in enumerate(['pre','post','search'],1):
                        p=f'{path}.{phase}_window_s.{name}';field=self.field(p,mapping[phase+'_window_s'][name],document)
                        grid.addWidget(field,j,k)
                layout.addWidget(table);skip.add('s_window_s')
                self.field_rows.setdefault(document,[]).append((path+'.p_window_s '+path+'.s_window_s',table));continue
            if isinstance(value,dict):
                opened=key not in ('gamma','hypoinverse','md','receiver_elevation')
                title=display_label(key)
                if key in ('pyocto','gamma') and path=='associate':
                    opened=self.bundle.basic['methods']['association']==key
                    title=('PyOcto' if key=='pyocto' else 'GaMMA')+(' (selected)' if opened else ' (not selected)')
                fold=Fold(title,opened)
                if key in ('pyocto','gamma') and path=='associate':fold.engine_key=key
                if document=='advanced':self.folds.append((full,fold))
                self.render_mapping(value,full,document,fold.body_layout)
                layout.addWidget(fold)
            elif isinstance(value,str) and '\n' in value:
                label=W.QLabel(display_label(key));label.setObjectName('Section');layout.addWidget(label)
                field=self.field(full,value,document);layout.addWidget(field)
                self.field_rows.setdefault(document,[]).append((full,field))
            else:layout.addWidget(self.row(full,value,document))

    def render_relocation(self,mapping,layout):
        common={k:v for k,v in mapping.items() if k not in ('hypodd','cross_correlation')}
        self.render_mapping(common,'relocate','advanced',layout)
        for title,prefix,values in [
            ('ph2dt · CT','relocate.hypodd',{'ph2dt':mapping['hypodd']['ph2dt']}),
            ('Cross-correlation · CC','relocate.cross_correlation',mapping['cross_correlation']),
            ('hypoDD · Relocation','relocate.hypodd',{k:v for k,v in mapping['hypodd'].items() if k!='ph2dt'})]:
            fold=Fold(title,True);self.folds.append((prefix,fold))
            self.render_mapping(values,prefix,'advanced',fold.body_layout);layout.addWidget(fold)

    def model_path(self):
        basic,_=self.collect()
        return resolve_path(basic['velocity_model']['file'],self.bundle.path.parent)

    def refresh_model_summary(self):
        if not hasattr(self,'model_summary'):return
        try:
            from launcher.core import read_document
            path=self.model_path();model=read_document(path)
            nodes=model['p_velocity_nodes'];grid=model['grid'];sw=model['s_wave']
            mode=sw['representation']
            description=('Vs is read from each velocity-node row' if mode=='velocity_nodes' else f"T_S = {sw['scale']} * T_P + {sw['offset_s']} s")
            datum = model['coordinates']['depth_reference'].replace('_', ' ')
            direction = {'down': 'downward', 'up': 'upward'}.get(model['coordinates']['positive_direction'], model['coordinates']['positive_direction'])
            self.model_summary.setText(f"Model: {model['model']['id']} | {len(nodes)} nodes | Depth: {nodes[0]['depth_km']} to {nodes[-1]['depth_km']} km\n"
                +f"Depth datum: {datum} (positive {direction}). S waves: {description}.\n"
                +f"Travel-time grid: {grid['spacing_km']} km; horizontal coverage: {grid['maximum_horizontal_distance_km']} km; depth coverage: {grid['maximum_depth_km']} km.\n"
                +"This grid is separate from event solve-depth bounds and PyOcto search cells. Use Edit velocity model for nodes, S-wave mode and table coverage.")
        except Exception as exc:self.model_summary.setText('Model summary unavailable: '+str(exc))

    def edit_model(self):
        try:
            from launcher.model_editor import ModelEditor
            editor=ModelEditor(self.model_path(),self)
            if editor.exec_():self.refresh_model_summary()
        except Exception as exc:self.error(str(exc))

    def open_model_yaml(self):
        try:
            path=self.model_path()
            if not path or not path.is_file():raise ValueError('Select an existing velocity-model YAML first.')
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path)))
        except Exception as exc:self.error(str(exc))

    def build_project(self):
        layout=self.clear_layout(self.project_page);layout.setContentsMargins(20,14,20,14)
        scroll=W.QScrollArea();scroll.setWidgetResizable(True);body=W.QWidget()
        body_layout=W.QVBoxLayout(body);body_layout.setContentsMargins(3,3,14,10)
        basic=self.bundle.basic

        data=Fold('Data source',True)
        self.add_data_source_fields(data.body_layout)
        body_layout.addWidget(data)

        region=Fold('Time and region',True)
        region_grid=W.QGridLayout();region_grid.setHorizontalSpacing(22)
        region_grid.setColumnStretch(0,1);region_grid.setColumnStretch(1,1)
        for i,pair in enumerate((('start_time','end_time'),('center.latitude','center.longitude'),
                                 ('search_radius_km','station_radius_km'))):
            for column,key in enumerate(pair):
                value=lookup(basic['region'],key)
                region_grid.addWidget(self.row(f'region.{key}',value,'basic',label_width=150),i,column)
        region.body_layout.addLayout(region_grid)
        body_layout.addWidget(region)

        self.basic_methods = Fold('Methods and velocity model', False)
        self.render_mapping(basic['methods'],'methods','basic',self.basic_methods.body_layout)
        self.basic_methods.body_layout.addWidget(self.row('region.depth_range_km',basic['region']['depth_range_km'],'basic'))
        body_layout.addWidget(self.basic_methods)

        optional=Fold('Optional inputs',False)
        for key,value in basic['inputs'].items():
            if key not in ('mode','waveform_dir','picks_dir','response_file','response_provider'):
                optional.body_layout.addWidget(self.row(f'inputs.{key}',value,'basic'))
        responses=Fold('Instrument responses',True)
        response_file=basic['inputs'].get('response_file')
        responses.body_layout.addWidget(self.row('inputs.response_file',response_file,'basic'))
        self.response_provider_row=self.row('inputs.response_provider',basic['inputs']['response_provider'],'basic')
        responses.body_layout.addWidget(self.response_provider_row)
        self.response_provider_row.setVisible(not response_file)
        optional.body_layout.addWidget(responses)
        body_layout.addWidget(optional)

        for key,title in [('project','Project'),('velocity_model','Velocity model'),('stages','Optional stages')]:
            fold=Fold(title,False)
            values=basic[key]
            if key=='project':
                values={name:value for name,value in values.items() if name!='output_dir'}
            self.render_mapping(values,key,'basic',fold.body_layout)
            if key=='velocity_model':
                self.model_summary=W.QLabel();self.model_summary.setWordWrap(True)
                self.model_summary.setObjectName('Hint');fold.body_layout.addWidget(self.model_summary)
                actions=W.QHBoxLayout()
                model=W.QPushButton('Edit velocity model');model.clicked.connect(self.edit_model);actions.addWidget(model)
                raw=W.QPushButton('Open YAML');raw.clicked.connect(self.open_model_yaml);actions.addWidget(raw)
                guide=W.QPushButton('Model parameter guide')
                guide.clicked.connect(lambda:QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(self.package/'docs/velocity_model.md'))))
                actions.addWidget(guide);actions.addStretch();fold.body_layout.addLayout(actions)
            if key == 'velocity_model':
                self.basic_methods.body_layout.addWidget(fold)
            else:
                body_layout.addWidget(fold)
        if self.bundle.advanced:
            parallel=Fold('Parallel execution',False)
            for path in ['download.workers','associate.pyocto.threads','associate.gamma.ncpu','absolute.workers','magnitude.workers']:
                try:value=lookup(self.bundle.advanced,path)
                except KeyError:continue
                parallel.body_layout.addWidget(self.row(path,value,'advanced'))
            body_layout.addWidget(parallel)
        body_layout.addStretch();scroll.setWidget(body);self.basic_scroll=scroll;layout.addWidget(scroll,1)
        self.update_data_mode(self.source_mode)
        self.refresh_model_summary()
        actions=W.QHBoxLayout()
        output=W.QPushButton('Output location')
        output.clicked.connect(lambda:self.tabs.setCurrentWidget(self.output_page))
        actions.addWidget(output)
        actions.addStretch()
        go=W.QPushButton('Check and continue');go.setObjectName('Primary')
        go.clicked.connect(lambda:self.check_current(continue_to_run=True))
        actions.addWidget(go);layout.addLayout(actions)

    def add_data_source_fields(self,layout):
        basic=self.bundle.basic
        row = W.QHBoxLayout()
        label = self.label('inputs.mode')
        label.setFixedWidth(205)
        row.addWidget(label)
        select = W.QComboBox()
        for key, title in DATA_SOURCES.items():
            select.addItem(title, key)
        select.setAccessibleName('Data source')
        row.addWidget(select, 1)
        layout.addLayout(row)

        fdsn_fields = W.QWidget()
        fields = W.QVBoxLayout(fdsn_fields)
        fields.setContentsMargins(0, 0, 0, 0)
        for key, value in basic.get('download', {}).items():
            fields.addWidget(self.row(f'download.{key}', value, 'basic'))
        layout.addWidget(fdsn_fields)
        waveform = self.row('inputs.waveform_dir',basic['inputs'].get('waveform_dir'),'basic')
        picks = self.row('inputs.picks_dir',basic['inputs'].get('picks_dir'),'basic')
        layout.addWidget(picks)
        layout.addWidget(waveform)
        if not self.source_field_groups:
            self.coverage_label = W.QLabel()
            self.coverage_label.setWordWrap(True)
            self.coverage_label.setObjectName('Hint')
            self.coverage_label.setTextFormat(QtCore.Qt.PlainText)
            layout.addWidget(self.coverage_label)
        self.source_field_groups.append((select, fdsn_fields, waveform, picks))
        self.update_data_mode(self.source_mode)
        select.currentIndexChanged.connect(lambda _:self.change_data_mode(select.currentData()))

    def change_data_mode(self, mode):
        if mode != 'picks':
            self.waveform_mode = mode
        self.source_mode = mode
        self.mark_dirty()
        self.update_data_mode(mode)
        self.update_basic_summary()
        self.refresh_run_task()
        self.statusBar().showMessage('Data source updated. Check settings before running.')

    def update_data_mode(self,mode):
        for select, fdsn_fields, waveform, picks in self.source_field_groups:
            with QtCore.QSignalBlocker(select):
                select.setCurrentIndex(select.findData(mode))
            fdsn_fields.setVisible(self.waveform_mode == 'fdsn')
            waveform.setVisible(self.waveform_mode == 'local')
            waveform.field_label.setText('Waveforms for later stages' if mode == 'picks' else 'Waveform folder')
            picks.setVisible(mode == 'picks')

    def update_basic_summary(self):
        try:
            basic, advanced = self.collect()
            folder = self.bundle.path.parent
            if self.source_mode == 'picks' and not basic['inputs'].get('picks_dir'):
                self.coverage_label.setText('Choose a folder with daily picks.csv files. Association is the first processing stage.')
            else:
                self.coverage_label.setText(input_coverage(basic, advanced, folder))
            from pyquakeloc.picker_models import pretrained_name
            methods = basic['methods']
            picks = 'Existing picks' if self.source_mode == 'picks' else (
                f"{methods['picker']} / {pretrained_name(methods['picker'], methods['pretrained'])}")
            association = {'pyocto': 'PyOcto', 'gamma': 'GaMMA'}[methods['association']]
            self.basic_methods.button.setText(f'Methods and velocity model   ·   {picks}   ·   {association}   ·   {model_name(basic, folder)}')
        except (ValueError, TypeError, KeyError, OSError):
            self.coverage_label.setText('Complete the settings to check input coverage.')

    def refresh_version_choices(self):
        if not self.bundle or not hasattr(self,'version_fields'):
            return
        try:
            basic,_=self.collect()
            directory=self.bundle.path.parent
            inventory=self.version_inventory=version_scope(basic,directory)[1]
            default=run_output_name(self.version_settings,self.version_rows)
            scope = [self.version_rows[0][0]] if len(self.version_rows) == 1 else inventory[0].keys()-set(DIFFERENTIAL_STAGES)
            names=saved_output_names(self.version_settings,inventory,scope)
            with QtCore.QSignalBlocker(self.batch_version):
                self.batch_version.clear()
                self.batch_version.addItems(names)
                self.batch_version.setEditText(default)
            for stage,combo in self.stage_output_fields.items():
                with QtCore.QSignalBlocker(combo):
                    combo.clear()
                    combo.addItems(saved_output_names(self.version_settings,inventory,[stage]))
                    combo.setEditText(self.version_settings['outputs'][stage])
            self.version_available={source:completed_version_choices(basic,directory,source)
                                    for source in run_version_inputs(self.version_rows)}
            for source in editable_run_inputs(self.version_rows):
                field=self.version_fields[f'versions.inputs.{source}']
                available=self.version_available[source]
                current=named_input_version(self.version_settings['inputs'][source],available)
                with QtCore.QSignalBlocker(field.input):
                    field.input.clear()
                    field.input.addItems(named_input_choices(current,available))
                    field.input.setCurrentText(current)
            self.update_version_status()
        except (ValueError,OSError,KeyError):
            pass

    def apply_version_range(self):
        if not self.bundle or not self.version_rows:
            return
        name=self.batch_version.currentText()
        if name==run_output_name(self.version_settings,self.version_rows):
            return
        try:
            apply_run_output(self.version_settings,self.version_rows,name)
        except ValueError as exc:
            self.refresh_version_choices()
            self.error(str(exc));return
        with QtCore.QSignalBlocker(self.batch_version):
            self.batch_version.setEditText(run_output_name(self.version_settings,self.version_rows))
        self.mark_dirty()
        self.update_version_status()

    def new_output_version(self):
        if not self.version_rows:
            return
        try:
            basic,_=self.collect()
            rows,self.version_inventory=version_scope(basic,self.bundle.path.parent)
        except (ValueError,OSError,KeyError) as exc:
            self.error(str(exc))
            return
        scope = self.version_rows if len(self.version_rows) == 1 else rows
        name=next_run_version(self.version_settings,scope,self.version_inventory,
                              self.batch_version.currentText())
        self.batch_version.setEditText(name)
        self.apply_version_range()
        self.batch_version.setFocus()
        self.batch_version.lineEdit().selectAll()

    def edit_version(self,path,field):
        assign({'versions':self.version_settings},path,field.value())
        self.mark_dirty()
        self.update_version_status()

    def update_version_status(self):
        settings=self.version_settings
        name=self.batch_version.currentText()
        if self.version_rows and name!=run_output_name(settings,self.version_rows):
            settings=copy.deepcopy(settings)
            try:
                apply_run_output(settings,self.version_rows,name)
            except ValueError as exc:
                self.version_effect.setText(str(exc))
                return
        reads,writes=run_version_summary(self.version_rows,settings,self.version_available)
        summary, missing = input_summary(self.version_rows, settings, self.version_available)
        self.reuse_label.setText(summary)
        self.version_missing.setText('Missing ' + ', '.join(missing) +
                                     '. Run the missing stage first or choose a saved version.' if missing else '')
        self.version_missing.setVisible(bool(missing))
        target = output_summary(self.version_rows, settings)
        if len(writes) == 1:
            target += f'  ·  {writes[0]}'
        self.version_target.setText(target)
        self.version_target.setVisible(bool(self.version_target.text()))
        link=relative_stage_message(self.version_rows,settings)
        self.relative_link.setText(link)
        self.relative_link.setVisible(bool(link))
        self.version_reads.setText('   ·   '.join(reads))
        self.version_writes.setText('   ·   '.join(writes))
        message = run_output_message(self.version_rows,settings,self.version_inventory,
                                     resume=self.resume.isChecked(),preview=self.dry.isChecked())
        self.version_effect.setText(message)
        self.version_effect.setObjectName('InlineError' if ('replace existing' in message or 'Choose another' in message) else 'Hint')
        self.version_effect.style().unpolish(self.version_effect)
        self.version_effect.style().polish(self.version_effect)

    def set_version_editor(self,shown):
        self.version_editor_open=shown
        self.version_editor.setVisible(shown)
        self.version_change.setText('Done' if shown else 'Change')

    def add_stage_output(self, stage):
        if stage==DIFFERENTIAL_VERSION:
            show_differential_versions(self.version_settings)
            stage='ct'
        else:
            set_stage_output(self.version_settings,stage,self.version_settings['outputs'][stage])
        self.mark_dirty()
        self.build_versions()
        combo=self.stage_output_fields.get(stage,self.batch_version)
        combo.setFocus()
        combo.lineEdit().selectAll()

    def reset_stage_output(self, stage):
        set_stage_output(self.version_settings,stage)
        self.mark_dirty()
        self.build_versions()

    def commit_stage_output(self,stage,combo):
        name=combo.currentText()
        if name==self.version_settings['outputs'][stage]:
            return
        try:
            set_stage_output(self.version_settings,stage,name)
        except ValueError as exc:
            self.error(str(exc))
        else:
            self.mark_dirty()
        with QtCore.QSignalBlocker(combo):
            combo.setEditText(self.version_settings['outputs'][stage])
        if len(self.version_rows) == 1 and self.version_rows[0][0] == stage:
            with QtCore.QSignalBlocker(self.batch_version):
                self.batch_version.setEditText(self.version_settings['outputs'][stage])
        self.update_version_status()

    def version_row_label(self,text):
        label=W.QLabel(text)
        label.setMinimumWidth(156)
        return label

    def output_overrides(self,content,basic):
        single = self.version_rows[0][0] if len(self.version_rows) == 1 else None
        custom = [stage for stage in stage_version_rows(self.version_settings) if stage != single]
        rows=W.QGridLayout();rows.setHorizontalSpacing(10);rows.setVerticalSpacing(6)
        rows.setColumnStretch(4,1)
        for index,stage in enumerate(custom):
            rows.addWidget(self.version_row_label(stage_version_label(stage)),index,0)
            combo=W.QComboBox()
            combo.setEditable(True)
            combo.setInsertPolicy(W.QComboBox.NoInsert)
            combo.setAccessibleName(f'Save {stage_version_label(stage)} results to version')
            combo.setMinimumWidth(90)
            combo.lineEdit().editingFinished.connect(lambda s=stage,c=combo:self.commit_stage_output(s,c))
            combo.activated.connect(lambda _,s=stage,c=combo:self.commit_stage_output(s,c))
            self.stage_output_fields[stage]=combo
            rows.addWidget(combo,index,2)
            reset=W.QPushButton('Use v1' if stage in DIFFERENTIAL_STAGES else 'Use default')
            reset.clicked.connect(lambda _,s=stage:self.reset_stage_output(s))
            rows.addWidget(reset,index,3)
        content.addLayout(rows)

        choices=stage_version_choices(self.version_settings,run_version_rows(basic,'download','bootstrap'))
        self.stage_output_add=W.QPushButton('Set stage version')
        menu=W.QMenu(self.stage_output_add)
        for stage in choices:
            if stage == single:
                continue
            menu.addAction(stage_version_label(stage),lambda s=stage:self.add_stage_output(s))
        self.stage_output_add.setMenu(menu)
        self.stage_output_add.setVisible(bool(menu.actions()))
        return self.stage_output_add

    def build_versions(self):
        if not self.bundle or not hasattr(self,'version_settings'):
            return
        basic,_=self.collect()
        self.sync_relative_range(basic)
        self.version_rows=run_version_rows(basic,*self.run_range(basic))
        self.version_fields={}
        self.stage_output_fields={}
        with QtCore.QSignalBlocker(self.batch_version.lineEdit()):
            self.output_version_row.setParent(self.versions_page)
            self.output_version_row.hide()
        if self.versions_page.layout():
            for index in range(self.versions_page.layout().count()):
                widget=self.versions_page.layout().itemAt(index).widget()
                if widget is not None:
                    widget.hide()
        layout=self.clear_layout(self.versions_page)
        layout.setContentsMargins(0,0,0,0)
        if not self.version_rows:
            self.version_effect.clear()
            if basic['versions'].get('enabled', True):
                hint = W.QLabel('The selected range has no enabled stages.')
                hint.setObjectName('InlineError')
                layout.addWidget(hint)
            with QtCore.QSignalBlocker(self.batch_version):
                self.batch_version.clear()
                self.batch_version.lineEdit().setPlaceholderText('')
            return

        panel=W.QFrame();panel.setObjectName('Card')
        layout.addWidget(panel)
        content=W.QVBoxLayout(panel);content.setContentsMargins(12,8,12,8)
        content.setSizeConstraint(W.QLayout.SetMinimumSize)
        content.setSpacing(8)
        sources=run_version_inputs(self.version_rows)
        edit_sources=editable_run_inputs(self.version_rows)
        self.reuse_label=W.QLabel();self.reuse_label.setWordWrap(True)
        self.reuse_label.setTextFormat(QtCore.Qt.PlainText)
        self.reuse_label.setSizePolicy(W.QSizePolicy.Expanding,W.QSizePolicy.Minimum)
        reuse=W.QHBoxLayout()
        reuse.addWidget(self.reuse_label,1)
        self.version_change=W.QPushButton('Change')
        self.version_change.clicked.connect(lambda:self.set_version_editor(not self.version_editor_open))
        reuse.addWidget(self.version_change)
        self.version_editor=W.QWidget()
        editor=W.QFormLayout(self.version_editor);editor.setContentsMargins(0,0,0,0)
        for source in edit_sources:
            path=f'versions.inputs.{source}'
            field=Field(path,self.version_settings['inputs'][source],choices=[])
            field.input.setEditable(False)
            info=W.QPushButton('?');info.setObjectName('FieldHelp');info.setFixedWidth(32)
            info.setAccessibleName(f'Help for {STAGE_NAMES[source]} input version')
            info.clicked.connect(lambda checked=False,p=path:self.parameter_info(p))
            field.layout().addWidget(info)
            self.version_fields[path]=field
            field.changed.connect(lambda p=path,f=field:self.edit_version(p,f))
            editor.addRow(STAGE_NAMES[source],field)
        if sources:
            reuse.insertWidget(0,self.version_row_label('Use existing'))
            content.addLayout(reuse)
            content.addWidget(self.version_editor)
            self.version_change.setVisible(bool(edit_sources))
        else:
            self.reuse_label.hide()
            self.version_change.hide()
            self.version_editor.hide()
            self.version_editor_open=False
        self.set_version_editor(self.version_editor_open and bool(edit_sources))
        self.version_missing = W.QLabel()
        self.version_missing.setWordWrap(True)
        self.version_missing.setObjectName('InlineError')
        self.version_missing.setTextFormat(QtCore.Qt.PlainText)
        content.addWidget(self.version_missing)
        output_header = W.QHBoxLayout()
        output_header.addWidget(self.output_version_row,1)
        content.addLayout(output_header)
        self.output_version_row.show()
        self.version_target = W.QLabel()
        self.version_target.setWordWrap(True)
        self.version_target.setObjectName('Hint')
        self.version_target.setTextFormat(QtCore.Qt.PlainText)
        content.addWidget(self.version_target)
        stage_version=self.output_overrides(content,basic)
        self.relative_link=W.QLabel()
        self.relative_link.setTextFormat(QtCore.Qt.PlainText)
        self.relative_link.setWordWrap(True);self.relative_link.setObjectName('Hint')
        content.addWidget(self.relative_link)
        view_paths=W.QPushButton('Hide paths' if self.version_paths_open else 'View paths')
        output_header.addWidget(stage_version)
        output_header.addWidget(view_paths)
        paths=W.QWidget()
        path_layout=W.QVBoxLayout(paths);path_layout.setContentsMargins(0,0,0,0)
        caption=W.QLabel('Paths are relative to the run results folder.');caption.setObjectName('Hint')
        path_layout.addWidget(caption)
        form=W.QFormLayout();form.setSpacing(6)
        path_layout.addLayout(form)
        content.addWidget(paths)
        paths.setVisible(self.version_paths_open)
        def toggle_paths():
            self.version_paths_open=not self.version_paths_open
            paths.setVisible(self.version_paths_open)
            view_paths.setText('Hide paths' if self.version_paths_open else 'View paths')
        view_paths.clicked.connect(toggle_paths)
        self.version_reads=W.QLabel()
        self.version_writes=W.QLabel()
        for widget in (self.version_reads,self.version_writes):
            widget.setTextFormat(QtCore.Qt.PlainText)
            widget.setWordWrap(True)
            widget.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        if sources:
            form.addRow('Read',self.version_reads)
        form.addRow('Write',self.version_writes)
        self.refresh_version_choices()

    def build_params(self):
        layout=self.clear_layout(self.params_page);layout.setContentsMargins(0,0,0,0)
        bar=W.QWidget();line=W.QHBoxLayout(bar);line.setContentsMargins(16,12,16,10)
        hint=W.QLabel('Select ? for the full YAML key and parameter help');hint.setObjectName('Hint');line.addWidget(hint);line.addStretch()
        self.search=W.QLineEdit();self.search.setPlaceholderText('Search names or YAML keys');self.search.setMaximumWidth(310)
        self.search.textChanged.connect(self.search_fields);line.addWidget(self.search);layout.addWidget(bar)
        split=W.QSplitter();self.stage_list=W.QListWidget();self.stage_list.setMinimumWidth(220);self.stage_list.setMaximumWidth(270)
        self.stack=W.QStackedWidget();self.page_meta=[]
        entries=[('download','00  Waveform input'),('pick','01  Phase picking'),('associate','02  Phase association'),('absolute','03  Absolute location'),('absolute_uncertainty','    Location quality'),('magnitude','04  Magnitude estimation'),('relocate','05  Relative relocation'),('bootstrap','06  Bootstrap'),('runtime','ENV  Python environment')]
        for key,title in entries:
            if not self.bundle.advanced:
                if key!='download':continue
                value={}
            else:
                try:value=lookup(self.bundle.advanced,key)
                except KeyError:
                    if key!='download':continue
                    value={}
            self.stage_list.addItem(title)
            scroll=W.QScrollArea();scroll.setWidgetResizable(True);body=W.QWidget();content=W.QVBoxLayout(body);content.setContentsMargins(24,10,24,25)
            label=W.QLabel(title);label.setStyleSheet('font-size:19px;font-weight:600;color:#244b6c;');content.addWidget(label)
            if key=='download':
                self.add_data_source_fields(content)
            if key in ('associate','absolute','relocate'):
                path='velocity_model.stages.'+key
                selected=self.bundle.basic['velocity_model'].get('stages',{}).get(key,'shared')
                content.addWidget(self.row(path,selected,'basic'))
                note=W.QLabel('Shared uses the default velocity model. Select 0D or 1D to override it for this stage.')
                note.setWordWrap(True);content.addWidget(note)

            summaries={
                'download':'Optional data preparation. Input mode and waveform path: basic.yaml.',
                'pick':'Output: results/01_pick/YYYYMMDD/. Picker / pretrained model: basic.yaml.',
                'associate':'Output: results/02_associate/. PyOcto and GaMMA settings are separate; basic.yaml selects the engine.',
                'absolute':'Output: results/03_absolute/. Physical velocities come from the shared model YAML.',
                'magnitude':'Output: results/04_magnitude/. Response file and magnitude method: basic.yaml.',
                'absolute_uncertainty':'Output: results/03_absolute/quality/. Thresholds classify existing location results.',
                'relocate.cross_correlation':'Output: results/05_relocate/dte.cc. These controls filter waveform correlations, not CT observations.',
                'relocate':'Execution order: ph2dt builds CT pairs (dte.ct); cross-correlation refines differential times (dte.cc); hypoDD relocates with CT / CC. Output: results/05_relocate/.',
                'bootstrap':'Output: results/06_bootstrap/. Resample the existing event-pair observations.',
                'runtime':'Python environment selection; no separate processing stage.'}
            path_label=W.QLabel(summaries[key]);path_label.setWordWrap(True);path_label.setObjectName('Hint');content.addWidget(path_label)
            self.render_relocation(value,content) if key=='relocate' else self.render_mapping(value,key,'advanced',content)
            content.addStretch();scroll.setWidget(body)
            self.stack.addWidget(scroll);self.pages[key]=scroll;self.page_meta.append(key)
        if not self.page_meta:
            self.stage_list.addItem('Internal defaults');self.stack.addWidget(W.QLabel('No advanced file configured. Open a project with advanced.yaml to edit advanced settings.'))
        self.stage_list.currentRowChanged.connect(self.select_stage);self.stage_list.setCurrentRow(0)
        split.addWidget(self.stage_list);split.addWidget(self.stack);split.setStretchFactor(1,1);layout.addWidget(split,1)

    def select_stage(self,index):
        self.stack.setCurrentIndex(max(0,index));self.search_fields(self.search.text())

    def search_fields(self,text):
        text=text.strip().lower()
        if text:
            hits=[i for i,key in enumerate(self.page_meta) if any(
                (d=='advanced' and (p==key or p.startswith(key+'.'))) or
                (d=='basic' and key=='download' and p.startswith('download.')) or
                (d=='basic' and p=='velocity_model.stages.'+key)
                for d,p,f in self.bindings if text in (p+' '+display_label(p)).lower())]
            if hits and self.stage_list.currentRow() not in hits:self.stage_list.setCurrentRow(hits[0])
        for path,row in self.field_rows.get('advanced',[]):
            label=display_label(path)
            row.setVisible(not text or text in (path+' '+label).lower())
        for prefix,fold in self.folds:
            found=not text or any(p.startswith(prefix+'.') and text in (p+' '+display_label(p)).lower() for d,p,f in self.bindings if d=='advanced')
            fold.setVisible(found)
        if text:
            current=self.stack.currentWidget()
            if current:
                for fold in current.findChildren(Fold):fold.button.setChecked(True)

    def run_range(self,basic):
        task = self.run_task.currentData()
        if task != 'custom':
            return task_range(task)
        return selected_run_range(basic,self.first.currentData(),self.last.currentData(),
                                  self.relative_mode.currentData(),self.relative_first.currentData(),
                                  self.relative_last.currentData())

    def refresh_run_task(self):
        if self.bundle is None:
            return
        basic, _ = self.collect()
        task = self.run_task.currentData()
        suggested = suggested_run_range(basic)
        for index, combo in enumerate((self.first, self.last)):
            if self.suggested_range is None or combo.currentData() == self.suggested_range[index]:
                with QtCore.QSignalBlocker(combo):
                    combo.setCurrentIndex(combo.findData(suggested[index]))
        self.suggested_range = suggested
        self.custom_range.setVisible(task == 'custom')
        self.task_note.setText(task_problem(task, basic) or TASK_HELP[task])
        first, last = self.run_range(basic)
        self.task_route.setText(route_text(first, last))
        self.build_versions()

    def sync_relative_range(self,basic):
        steps=relative_step_options(basic)
        for combo,default in ((self.relative_first,steps[0]),(self.relative_last,steps[-1])):
            if tuple(combo.itemData(index) for index in range(combo.count()))==steps:
                continue
            previous=combo.currentData()
            with QtCore.QSignalBlocker(combo):
                combo.clear()
                for step in steps:
                    combo.addItem(RELATIVE_TITLES[step],step)
                combo.setCurrentIndex(combo.findData(previous if previous in steps else default))
        first,last=self.first.currentData(),self.last.currentData()
        relative='relocate'
        within=first==last==relative
        custom=self.relative_mode.currentData()=='custom'
        summary=relative_range_summary(basic,self.run_range(basic))
        self.relative_panel.setVisible(self.run_task.currentData() == 'custom' and len(steps)>1 and relative in (first,last))
        self.relative_mode.setVisible(within)
        self.relative_first_row.setVisible(first==relative and (not within or custom))
        self.relative_last_row.setVisible(last==relative and (not within or custom))
        if self.run_task.currentData() == 'custom':
            self.task_route.setText(route_text(*self.run_range(basic)))
        self.relative_selection.setText(summary or 'Choose the first and last steps in order.')
        self.relative_selection.setVisible(not summary or (within and self.relative_mode.currentData()=='full'))

    def range_label(self,text):
        label=W.QLabel(text)
        label.setMinimumWidth(label.fontMetrics().horizontalAdvance('Relative steps')+8)
        return label

    def build_relative_range(self):
        panel=W.QWidget()
        layout=W.QHBoxLayout(panel);layout.setContentsMargins(0,0,0,0)
        layout.addWidget(self.range_label('Relative steps'))
        self.relative_mode=W.QComboBox()
        for key,title in RELATIVE_MODES.items():
            self.relative_mode.addItem(title,key)
        self.relative_mode.setMaximumWidth(245)
        layout.addWidget(self.relative_mode)
        self.relative_first=W.QComboBox();self.relative_last=W.QComboBox()
        for label,combo,attribute in (('Start at',self.relative_first,'relative_first_row'),
                                      ('Stop after',self.relative_last,'relative_last_row')):
            row=W.QWidget()
            line=W.QHBoxLayout(row);line.setContentsMargins(0,0,0,0)
            line.addWidget(W.QLabel(label));line.addWidget(combo)
            setattr(self,attribute,row)
            layout.addWidget(row)
        self.relative_selection=W.QLabel();self.relative_selection.setWordWrap(True)
        self.relative_selection.setObjectName('Hint')
        layout.addWidget(self.relative_selection,1)
        layout.addStretch(1)
        for combo in (self.relative_mode,self.relative_first,self.relative_last):
            combo.currentIndexChanged.connect(lambda _:self.build_versions())
        return panel

    def build_run(self):
        outer=W.QVBoxLayout(self.run_page);outer.setContentsMargins(0,0,0,0)
        scroll=W.QScrollArea();scroll.setWidgetResizable(True);body=W.QWidget()
        layout=W.QVBoxLayout(body);layout.setContentsMargins(20,16,20,16);layout.setSpacing(12)
        scroll.setWidget(body);outer.addWidget(scroll)
        self.run_scroll=scroll

        self.run_task = W.QComboBox()
        for key, title in RUN_TASKS.items():
            self.run_task.addItem(title, key)
        self.run_task.setAccessibleName('Run task')
        self.task_note = W.QLabel()
        self.task_note.setObjectName('Hint')
        self.task_note.setWordWrap(True)
        self.task_route = W.QLabel()
        self.task_route.setObjectName('RunStatus')
        self.interpreter_selection=InterpreterSelection(self.package)
        self.set_python(self.interpreter_selection.initial)
        self.first=W.QComboBox();self.last=W.QComboBox()
        for key,label in MAIN_STAGES:
            self.first.addItem(label,key);self.last.addItem(label,key)
        self.first.setCurrentIndex(self.first.findData('associate'))
        self.last.setCurrentIndex(self.last.findData('bootstrap'))
        self.custom_range = W.QWidget()
        stages = W.QHBoxLayout(self.custom_range)
        stages.setContentsMargins(0,0,0,0)
        stages.addWidget(self.range_label('First stage'));stages.addWidget(self.first,1)
        stages.addWidget(W.QLabel('Last stage'));stages.addWidget(self.last,1)

        self.batch_version=W.QComboBox();self.batch_version.setEditable(True)
        self.batch_version.setInsertPolicy(W.QComboBox.NoInsert)
        self.batch_version.lineEdit().setPlaceholderText('e.g. v2')
        self.batch_version.lineEdit().editingFinished.connect(self.apply_version_range)
        self.batch_version.editTextChanged.connect(lambda _:self.update_version_status() if self.bundle and self.version_rows else None)
        self.batch_version.activated.connect(lambda _:self.apply_version_range())
        self.batch_version.setMinimumWidth(90)
        self.batch_version.setMaximumWidth(150)
        self.new_version=W.QPushButton('New version')
        self.new_version.clicked.connect(self.new_output_version)
        self.output_version_row=W.QWidget(self.versions_page)
        self.output_version_row.setMinimumHeight(max(self.batch_version.minimumSizeHint().height(),
                                                     self.new_version.sizeHint().height()))
        self.output_version_row.setSizePolicy(W.QSizePolicy.Expanding,W.QSizePolicy.Fixed)
        output=W.QHBoxLayout(self.output_version_row);output.setContentsMargins(0,0,0,0)
        output.addWidget(self.version_row_label('Save results to'))
        output.addWidget(self.batch_version)
        output.addWidget(self.new_version)
        output.addStretch()
        scope=W.QFrame();scope.setObjectName('Card')
        scope_layout=W.QVBoxLayout(scope);scope_layout.setContentsMargins(12,8,12,8)
        task_row = W.QHBoxLayout()
        task_row.addWidget(self.version_row_label('Run task'))
        task_row.addWidget(self.run_task, 1)
        scope_layout.addLayout(task_row)
        scope_layout.addWidget(self.task_note)
        scope_layout.addWidget(self.task_route)
        scope_layout.addWidget(self.custom_range)
        self.relative_panel=self.build_relative_range()
        scope_layout.addWidget(self.relative_panel)
        layout.addWidget(scope)
        self.run_output_hint=W.QLabel();self.run_output_hint.setObjectName('Hint')
        self.run_output_hint.setWordWrap(True);self.run_output_hint.setTextFormat(QtCore.Qt.PlainText)
        self.run_output_hint.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        location = W.QHBoxLayout()
        location.addWidget(self.run_output_hint, 1)
        edit_location = W.QPushButton('Change folder')
        edit_location.clicked.connect(lambda:self.tabs.setCurrentWidget(self.output_page))
        location.addWidget(edit_location)
        layout.addLayout(location)
        layout.addWidget(self.versions_page)
        self.first.currentIndexChanged.connect(lambda _:self.refresh_run_task())
        self.last.currentIndexChanged.connect(lambda _:self.refresh_run_task())
        self.run_task.currentIndexChanged.connect(lambda _:self.refresh_run_task())
        options=W.QHBoxLayout()
        self.resume=W.QCheckBox('Resume verified outputs');options.addWidget(self.resume)
        self.dry=W.QCheckBox('Preview only');options.addWidget(self.dry)
        self.version_effect = W.QLabel()
        self.version_effect.setWordWrap(True)
        self.version_effect.setTextFormat(QtCore.Qt.PlainText)
        self.version_effect.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        options.addWidget(self.version_effect,1)
        self.resume.toggled.connect(lambda _:self.update_version_status() if self.bundle and self.version_rows else None)
        self.dry.toggled.connect(lambda _:self.update_version_status() if self.bundle and self.version_rows else None)

        controls=W.QHBoxLayout()
        self.check_button=W.QPushButton('Check settings');self.check_button.clicked.connect(self.check_current);controls.addWidget(self.check_button)
        self.preview_button=W.QPushButton('Preview plan');self.preview_button.clicked.connect(self.preview);controls.addWidget(self.preview_button)
        controls.addStretch()
        self.stop_button=W.QPushButton('Stop');self.stop_button.setEnabled(False);self.stop_button.clicked.connect(self.stop);controls.addWidget(self.stop_button)
        self.start_button=W.QPushButton('Check and run');self.start_button.setObjectName('Primary');self.start_button.clicked.connect(lambda:self.start('run'));controls.addWidget(self.start_button)
        self.dry.toggled.connect(lambda checked:self.start_button.setText('Run preview' if checked else 'Check and run'))
        footer = W.QVBoxLayout()
        footer.setContentsMargins(20, 0, 20, 12)
        footer.setSpacing(8)
        footer.addLayout(options)
        footer.addLayout(controls)
        outer.addLayout(footer)

        status=W.QFrame();status.setObjectName('Card')
        status_layout=W.QVBoxLayout(status);status_layout.setContentsMargins(14,12,14,12);status_layout.setSpacing(8)
        status_row=W.QHBoxLayout()
        self.progress_label=W.QLabel('Ready to run');self.progress_label.setObjectName('RunStatus')
        self.progress_label.setTextFormat(QtCore.Qt.PlainText);self.progress_label.setWordWrap(True)
        self.elapsed_label=W.QLabel();self.elapsed_label.setObjectName('Hint')
        status_row.addWidget(self.progress_label,1);status_row.addWidget(self.elapsed_label,0,QtCore.Qt.AlignTop)
        status_layout.addLayout(status_row)
        self.progress=W.QProgressBar();self.progress.setRange(0,100);self.progress.setValue(0);self.progress.setTextVisible(False)
        status_layout.addWidget(self.progress)
        footer.addWidget(status)

        stage_fold=Fold('Stage details',False)
        self.stage_status=W.QTreeWidget();self.stage_status.setHeaderLabels(['Stage','Status / progress']);self.stage_status.setRootIsDecorated(False)
        self.stage_status.setMinimumHeight(220)
        self.stage_items=[]
        for key,title in STAGES:
            item=W.QTreeWidgetItem([title,'Not run']);self.stage_status.addTopLevelItem(item);self.stage_items.append(item)
        self.stage_status.setColumnWidth(0,200);stage_fold.body_layout.addWidget(self.stage_status)
        layout.addWidget(stage_fold)

        logs=Fold('Detailed logs',False);self.log_toggle=logs.button
        self.console=W.QPlainTextEdit();self.console.setReadOnly(True);self.console.setObjectName('Console')
        self.console.setFont(QtGui.QFont('DejaVu Sans Mono',12));self.console.setMaximumBlockCount(12000)
        self.console.setPlaceholderText('Workflow logs appear here.');self.console.setMinimumHeight(180)
        logs.body_layout.addWidget(self.console)
        self.run_location=W.QLabel();self.run_location.setObjectName('Hint')
        self.run_location.setWordWrap(True);self.run_location.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        logs.body_layout.addWidget(self.run_location)
        self.error_log_button=W.QPushButton('Open error log');self.error_log_button.hide()
        self.error_log_button.clicked.connect(self.open_error_log);logs.body_layout.addWidget(self.error_log_button,0,QtCore.Qt.AlignLeft)
        layout.addWidget(logs);layout.addStretch()

    def collect(self):
        basic,advanced=self.bundle.copied()
        basic['versions']=copy.deepcopy(self.version_settings)
        for document,path,field in self.bindings:
            assign(basic if document=='basic' else advanced,path,field.value())
        basic['inputs']['mode'] = self.waveform_mode
        if self.source_mode != 'picks':
            basic['inputs']['picks_dir'] = None
        return basic,advanced

    def safe_to_switch(self):
        if not self.dirty:return True
        return W.QMessageBox.question(self,'Unsaved settings','Discard unsaved changes?',W.QMessageBox.Yes|W.QMessageBox.No,W.QMessageBox.No)==W.QMessageBox.Yes

    def open_config(self):
        if not self.safe_to_switch():return
        path,_=W.QFileDialog.getOpenFileName(self,'Open project settings',str(self.bundle.path.parent),'YAML (*.yaml *.yml)')
        if path:self.load(path)

    def sync_interpreter(self):
        if self.proc:return
        selected=self.interpreter_selection.refresh(self.current_python)
        if selected!=self.current_python:
            self.set_python(selected)
            self.statusBar().showMessage('Python interpreter updated to the selected environment')

    def open_environment(self):
        if self.proc and self.proc.state()!=QtCore.QProcess.NotRunning:
            self.statusBar().showMessage('Stop the workflow before changing its environment.');return
        import subprocess
        subprocess.Popen([sys.executable,'-E','-s',str(self.package/'launcher/bootstrap.py'),'--setup'],cwd=self.package)

    def choose_package(self):
        path=W.QFileDialog.getExistingDirectory(self,'Select a package containing config and pyquakeloc',str(self.package))
        if path:
            if not (Path(path)/'pyquakeloc/__main__.py').exists():return self.error('This is not a PyQuakeLoc package.')
            if not self.safe_to_switch():return
            self.package=Path(path).resolve();self.help=self.load_help()
            self.interpreter_selection=InterpreterSelection(self.package);self.set_python(self.interpreter_selection.initial)
            self.load(self.package/'config/basic.yaml')

    def new_project(self):
        try:
            folder=W.QFileDialog.getExistingDirectory(self,'Select an empty project directory',str(HERE))
            if not folder:return
            basic,advanced=self.collect();path=self.bundle.export(folder,basic,advanced);self.load(path)
        except Exception as exc:self.error(str(exc))

    def save(self):
        try:
            basic,advanced=self.collect();self.bundle.save(basic,advanced);self.dirty=False;self.loaded_label.setText('Saved')
            self.statusBar().showMessage('Settings saved; comments and native parameter text retained')
        except Exception as exc:self.error(str(exc))

    def display_project_name(self,name):
        self.project_name.setText(str(name))
        self.project_name.setToolTip(str(name))

    def show_project_paths(self):
        dialog=W.QDialog(self);dialog.setWindowTitle('Project and package paths');dialog.resize(730,170)
        form=W.QFormLayout(dialog)
        for label,path in [('Project settings',self.bundle.path),('Package directory',self.package)]:
            edit=W.QLineEdit(str(path));edit.setReadOnly(True)
            form.addRow(label,edit)
        buttons=W.QDialogButtonBox(W.QDialogButtonBox.Close)
        buttons.rejected.connect(dialog.reject);form.addRow(buttons);dialog.exec_()

    def set_python(self,path):
        self.current_python=str(path)
        executable=Path(path)
        name=executable.parent.parent.name if executable.parent.name=='bin' else executable.parent.name
        short_name=self.environment_button.fontMetrics().elidedText(name,QtCore.Qt.ElideMiddle,150)
        self.environment_button.setText(f'Environment · {short_name}' if name else 'Environment')
        self.environment_button.setToolTip(str(executable))

    def choose_python(self):
        if self.proc:return
        dialog=W.QDialog(self);dialog.setWindowTitle('Python interpreter');dialog.resize(690,115)
        layout=W.QVBoxLayout(dialog)
        row=W.QHBoxLayout();edit=W.QLineEdit(self.current_python);row.addWidget(edit,1)
        browse=W.QPushButton('Browse')
        def select():
            path,_=W.QFileDialog.getOpenFileName(dialog,'Choose Python interpreter',str(Path(edit.text()).expanduser().parent))
            if path:edit.setText(path)
        browse.clicked.connect(select);row.addWidget(browse);layout.addLayout(row)
        buttons=W.QDialogButtonBox(W.QDialogButtonBox.Ok|W.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);layout.addWidget(buttons)
        if dialog.exec_()==W.QDialog.Accepted:
            path=Path(edit.text().strip()).expanduser()
            if not path.is_file() or not os.access(path,os.X_OK):
                self.error('Select an executable Python interpreter.')
                return
            self.set_python(path)

    def current_command(self,config,action='run'):
        self.sync_interpreter()
        python=Path(self.current_python).expanduser()
        if not python.is_file() or not os.access(python,os.X_OK):raise ValueError('Select an executable Python interpreter.')
        first,last=self.run_range(self.collect()[0])
        return command(python,config,action=action,first=first,last=last,dry=self.dry.isChecked(),resume=self.resume.isChecked())

    def prepared_run(self, *, keep_preview=False):
        basic, advanced = self.collect()
        first, last = self.run_range(basic)
        self.current_command(self.bundle.path)
        problem = task_problem(self.run_task.currentData(), basic)
        if problem:
            raise ValueError(problem)
        if self.source_mode == 'picks' and not basic['inputs'].get('picks_dir'):
            raise ValueError('Select the folder containing your existing picks.')
        rows = run_version_rows(basic, first, last)
        if not rows and basic['versions'].get('enabled', True):
            raise ValueError('The selected range has no enabled stages.')
        basic = run_version_config(basic, rows, self.bundle.path.parent)
        folder = results_directory(basic, self.bundle.path.parent)
        problem = output_problem(folder)
        if problem:
            raise ValueError(problem)
        key = (self.bundle.path, basic, advanced, first, last)
        if self.preview_settings is not None and key == self.preview_settings[0] and self.preview_settings[1].is_file():
            snapshot = self.preview_settings[1]
        else:
            snapshot = self.bundle.snapshot(folder / '.sessions', basic, advanced)
        self.preview_settings = (key, snapshot) if keep_preview else None
        return self.current_command(snapshot), snapshot

    def preview(self):
        try:
            args, snapshot = self.prepared_run(keep_preview=True)
            first, last = self.run_range(self.collect()[0])
            dialog = W.QDialog(self)
            dialog.setWindowTitle('Run preview')
            dialog.resize(760, 310)
            layout = W.QVBoxLayout(dialog)
            for text in (route_text(first, last), self.reuse_label.text(),
                         self.version_target.text(), self.run_output_hint.text()):
                if text:
                    label = W.QLabel(text)
                    label.setWordWrap(True)
                    label.setTextFormat(QtCore.Qt.PlainText)
                    layout.addWidget(label)
            layout.addWidget(W.QLabel('The command includes your current, unsaved settings.'))
            details = Fold('Command and configuration', False)
            shell = f'cd {display_command([str(self.package)])} && {display_command(args)}'
            edit = W.QPlainTextEdit(shell)
            edit.setReadOnly(True)
            details.body_layout.addWidget(edit)
            layout.addWidget(details)
            buttons = W.QHBoxLayout()
            copy_button = W.QPushButton('Copy command')
            copy_button.clicked.connect(lambda: W.QApplication.clipboard().setText(shell))
            buttons.addWidget(copy_button)
            buttons.addStretch()
            close = W.QPushButton('Close')
            close.clicked.connect(dialog.accept)
            buttons.addWidget(close)
            layout.addLayout(buttons)
            dialog.exec_()
        except Exception as exc:
            self.error(str(exc))

    def start(self,action):
        if self.proc:return
        try:
            basic, _ = self.collect()
            first, last = self.run_range(basic)
            if not self.dry.isChecked():
                self.refresh_version_choices()
                _, missing = input_summary(self.version_rows, self.version_settings, getattr(self,'version_available',{}))
                if missing:
                    self.version_missing.setFocus()
                    self.statusBar().showMessage(self.version_missing.text())
                    self.run_scroll.ensureWidgetVisible(self.version_missing)
                    return
                if not self.check_current():
                    return
            args, snapshot = self.prepared_run()
            self.started_first_index=STAGE_ORDER.index(first)
            active={stage for stage,_ in self.version_rows}
            if not basic['versions'].get('enabled',True):
                active=set(STAGE_ORDER[self.started_first_index:STAGE_ORDER.index(last)+1])-{'ct','cc'}
            for (stage,_),item in zip(STAGES,self.stage_items):
                item.setText(1,'Waiting' if stage in active else 'Not selected')
            self.started_wall=time.time();self.live_stage_index=None;self.live_stage_versions={};self.last_stage_log=None;self.failure_log=None;self.cli_error=None
            self.error_log_button.hide()
            self.active_action=action;self.active_dry=self.dry.isChecked();self.interrupted=False;self.partial='';self.log_filter=LogFilter();self.decoder=codecs.getincrementaldecoder('utf-8')(errors='replace')
            self.last_run_config=snapshot;self.started=QtCore.QElapsedTimer();self.started.start()
            self.console.clear();self.console.appendPlainText('$ '+display_command(args)+'\n')
            self.run_location.setText('Run files: '+str(snapshot.parent))
            self.elapsed_label.setText('0:00 elapsed')
            self.tabs.setCurrentWidget(self.run_page);self.lock(True)
            self.progress.setRange(0,0);self.progress_label.setText('Checking settings...' if action=='validate' else 'Running preview...' if self.active_dry else 'Starting...')
            self.proc=QtCore.QProcess(self);self.proc.setProcessChannelMode(QtCore.QProcess.MergedChannels)
            self.proc.readyReadStandardOutput.connect(self.read_output);self.proc.finished.connect(self.finished);self.proc.errorOccurred.connect(self.process_error)
            self.proc.setWorkingDirectory(str(HERE))
            self.proc.start(sys.executable,[str(HERE/'process_worker.py'),'--cwd',str(self.package),'--log',str(snapshot.parent/'launcher.log'),'--',*args])
            self.timer.start(1000)
        except Exception as exc:
            self.lock(False);self.error(str(exc))

    def lock(self,running):
        for widget in (self.project_page,self.params_page,self.output_page,self.versions_page,self.project_button,
                       self.environment_button,self.save_button,self.first,self.last,self.relative_panel,self.dry,self.resume,
                       self.batch_version,self.new_version,self.run_task,
                       self.review_page,self.check_button,self.preview_button,self.start_button):
            widget.setEnabled(not running)
        self.stop_button.setEnabled(running)

    def read_output(self):
        if not self.proc:return
        text=self.decoder.decode(bytes(self.proc.readAllStandardOutput()))
        clean=self.log_filter.feed(text)
        if clean:
            cursor=self.console.textCursor();cursor.movePosition(QtGui.QTextCursor.End);cursor.insertText(clean);self.console.setTextCursor(cursor)
        lines,self.partial=output_lines(self.partial,text)
        for line in lines:
            if line.strip().startswith('Log: '):self.last_stage_log=line.strip()[5:].strip()
            if line.startswith('ERROR: '):self.cli_error=line[7:].strip()
            executing=re.match(r'^(?:Executing|Preparing) ([a-z_]+)/([^\s]+)',line)
            if executing:
                if not hasattr(self,'live_stage_versions'):self.live_stage_versions={}
                self.live_stage_versions[executing[1]]=executing[2]
                self.live_stage_index=next((i for i,(key,_) in enumerate(STAGES) if key==executing[1]),None)
                if self.live_stage_index is not None and line.startswith('Preparing '):
                    self.stage_items[self.live_stage_index].setText(1,executing[2]+' | Checking saved inputs')
            reused=re.match(r'^([a-z_]+)/([^\s]+) \| reused verified outputs',line)
            if reused:
                index=next((i for i,(key,_) in enumerate(STAGES) if key==reused[1]),None)
                if index is not None:
                    self.stage_items[index].setText(1,reused[2]+' | Reused verified outputs')
                    self.stage_items[index].setForeground(1,QtGui.QColor('#2a7650'))
            stage=stage_record(line)
            if stage:
                key,detail,number=stage
                index=next((i for i,(name,_) in enumerate(STAGES) if name==key),self.started_first_index+number-1)
                if 0<=index<len(self.stage_items):
                    self.live_stage_index=index
                    version=getattr(self,'live_stage_versions',{}).get(key)
                    text=('Preview - ' if self.active_dry else '')+detail
                    if version:text=version+' | '+text
                    self.stage_items[index].setText(1,text)
                    color='#b33636' if 'FAILED' in detail else '#2a7650' if 'completed' in detail or 'reused' in detail else '#24689e'
                    self.stage_items[index].setForeground(1,QtGui.QColor(color))
            m=progress_match(line)
            if m and not self.active_dry and self.active_action=='run':
                if m['working']:
                    self.progress.setRange(0,0)
                else:
                    self.progress.setRange(0,1000);self.progress.setValue(round(1000*float(m['completed'])/float(m['total'])))
                index=getattr(self,'live_stage_index',None)
                title=STAGES[index][1] if index is not None and 0<=index<len(STAGES) else ''
                detail=status_text(line)
                self.progress_label.setText(f'{title} · {detail}' if title and not detail.startswith(title) else detail)
                if index is not None and 0<=index<len(self.stage_items):
                    self.stage_items[index].setText(1,detail)
            elif re.match(r'^\[\d+/\d+\]',line) and 'started' in line:
                self.progress.setRange(0,0);self.progress_label.setText(('Preview: ' if self.active_dry else '')+line.strip())

    def process_error(self,error):
        if error==QtCore.QProcess.FailedToStart:
            self.console.appendPlainText('Cannot start process: '+self.proc.errorString());self.finished(-1,0)

    def finished(self,code,status):
        if self.proc:self.read_output()
        if hasattr(self,'log_filter'):
            tail=self.log_filter.feed(self.decoder.decode(b'',final=True),final=True)
            if tail:self.console.appendPlainText(tail.rstrip('\n'))
        self.update_elapsed();self.timer.stop();self.progress.setRange(0,100);self.progress.setValue(100 if code==0 and not self.interrupted else 0)
        if self.interrupted:message='Stopped - adjust settings or inspect logs'
        elif code==0:message='Settings check passed' if self.active_action=='validate' else 'Preview complete - no computation performed' if self.active_dry else 'Workflow complete'
        else:
            self.log_toggle.setChecked(True)
            detail=failure_details(getattr(self,'last_stage_log',None),getattr(self,'started_wall',None))
            message=getattr(self,'cli_error',None) or f'Run failed - exit code {code}; see logs'
            if detail:
                message=detail['message'];self.failure_log=detail['log'];self.error_log_button.show()
                self.console.appendPlainText('Native error log: '+detail['log'])
        self.progress_label.setText(message);self.statusBar().showMessage(message)
        self.console.appendPlainText('\n'+message)
        old=self.proc;self.proc=None
        if old:old.deleteLater()
        self.lock(False)
        self.refresh_results()
        self.refresh_version_choices()
        if self.close_after_stop:self.close()

    def update_elapsed(self):
        if self.proc:
            minutes, seconds=divmod(self.started.elapsed()//1000,60)
            self.elapsed_label.setText(f'{minutes}:{seconds:02d} elapsed')

    def stop(self):
        if self.proc:
            self.interrupted=True;self.proc.terminate();self.stop_button.setEnabled(False)
            self.progress_label.setText('Stopping workflow and child processes...')

    def open_error_log(self):
        if getattr(self,'failure_log',None):QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self.failure_log))

    def open_results(self):
        try:
            basic,_=self.collect();path=results_directory(basic,self.bundle.path.parent)
            if path and path.is_dir():QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path)))
            else:self.error('No results directory yet. Open it after running.')
        except Exception as exc:self.error(str(exc))

    def error(self,text):
        if os.environ.get('QT_QPA_PLATFORM')=='offscreen':
            raise RuntimeError(text)
        W.QMessageBox.warning(self,'Check settings',text)

    def closeEvent(self,event):
        if self.proc:
            answer=W.QMessageBox.question(self,'Workflow running','Stop the workflow and child processes, then exit?',W.QMessageBox.Yes|W.QMessageBox.No,W.QMessageBox.No)
            if answer==W.QMessageBox.Yes:self.close_after_stop=True;self.stop()
            event.ignore();return
        if self.safe_to_switch():event.accept()
        else:event.ignore()


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--package',type=Path);parser.add_argument('--config',type=Path);parser.add_argument('--screenshots',type=Path)
    args=parser.parse_args()
    if args.screenshots:os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
    app=W.QApplication(sys.argv[:1]);app.setFont(QtGui.QFont('Sans Serif',12))
    package=args.package or HERE.parent
    if not (package/'pyquakeloc/__main__.py').is_file():
        chosen=W.QFileDialog.getExistingDirectory(None,'Select PyQuakeLoc package')
        if not chosen:return 1
        package=Path(chosen)
    window=MainWindow(package,args.config);window.show()
    if args.screenshots:
        folder=args.screenshots;folder.mkdir(parents=True,exist_ok=True)
        def capture():
            app.processEvents();window.grab().save(str(folder/'01_project.png'))
            window.tabs.setCurrentWidget(window.params_page)
            window.stage_list.setCurrentRow(window.page_meta.index('relocate'))
            app.processEvents();window.grab().save(str(folder/'02_parameters.png'))
            window.stage_list.setCurrentRow(window.page_meta.index('relocate'))
            app.processEvents()
            native=next(f for d,p,f in window.bindings if p=='relocate.hypodd.ph2dt')
            scroll=window.pages['relocate']
            scroll.verticalScrollBar().setValue(native.mapTo(scroll.widget(),QtCore.QPoint(0,0)).y()-40)
            app.processEvents();window.grab().save(str(folder/'03_hypodd.png'))
            window.tabs.setCurrentWidget(window.run_page);app.processEvents();window.grab().save(str(folder/'04_run.png'))
            window.tabs.setCurrentWidget(window.output_page);app.processEvents();window.grab().save(str(folder/'05_output_location.png'))
            window.close();app.quit()
        QtCore.QTimer.singleShot(250,capture)
    return app.exec_()


if __name__=='__main__':
    raise SystemExit(main())
