#!/usr/bin/env python3
"""Dependency-independent entry point for environment selection and repair."""
from pathlib import Path
import argparse
import os
import sys
import threading
import time
from contextlib import contextmanager

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import environment as backend


@contextmanager
def console_activity(label):
    """Keep the minimal console installer responsive without UI dependencies."""
    stopped=threading.Event();started=time.monotonic();current=[label]
    def report(value,text):
        current[0]=text
    def pulse():
        while not stopped.wait(1):
            print(('\r[working] '+current[0]+f' | {int(time.monotonic()-started)}s').ljust(120),end='',flush=True)
    thread=threading.Thread(target=pulse,daemon=True);thread.start()
    try:yield report
    finally:
        stopped.set();thread.join();print(flush=True)


def terminal():
    """A short guided terminal entry also works without any interface libraries."""
    print('\nPyQuakeLoc 1.0 | Environment\nChecking existing Python environments...')
    with console_activity('Checking Python environments'):
        rows=backend.discover()
    for i,row in enumerate(rows,1):
        status='ready' if row['ready'] else (str(len(row['issues']))+' missing / incompatible packages')
        if not row['compatible']:status='requires Python 3.12'
        print(f"  {i}. {Path(row['prefix']).name} | Python {'.'.join(map(str,row['version']))} | {status}\n     {row['python']}")
    print('  N. Create a complete environment\n  P. Choose another Python / environment\n  Q. Close')
    choice=input('Choose [N]: ').strip().lower() or 'n'
    if choice=='q':return 0
    if choice=='n':
        mode='new';selected=input(f'Environment folder [{backend.default_environment()}]: ').strip() or str(backend.default_environment())
    elif choice=='p':mode='existing';selected=input('Python or environment folder: ').strip()
    elif choice.isdigit() and 1<=int(choice)<=len(rows):mode='existing';selected=rows[int(choice)-1]['python']
    else:print('Invalid choice.');return 2
    if mode=='existing':
        row=backend.inspect(selected)
        if not row['compatible']:print('Choose Python 3.12 or create a new environment.');return 2
        if row['ready']:
            print('Dependencies meet the required versions. Verifying imports...')
            with console_activity('Verifying environment') as progress:
                row=backend.verify_and_bind(selected,emit=print,progress=progress)
            print('Environment ready.')
        else:
            print('\nMissing / incompatible packages:')
            for item in row['issues']:print('  '+item['required']+' | installed: '+str(item['installed'] or 'missing'))
    if mode=='new' or not row['ready']:
        print('Installs only missing or incompatible dependencies; necessary related packages may change.')
        if input('Install and save this environment? [y/N]: ').strip().lower() not in ['y','yes']:return 0
        print('Download sources: 1. Official (default)  2. Tsinghua mirror  3. Custom URLs')
        source_choice=input('Choose [1]: ').strip() or '1'
        python_channel='official';index='https://pypi.org/simple'
        if source_choice=='2':python_channel='tuna';index='https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple'
        elif source_choice=='3':
            python_channel=input('Python conda-forge channel URL: ').strip()
            index=input('pip package index URL (ending /simple): ').strip()
            if not all(url.startswith(('https://','http://')) for url in (python_channel,index)):
                print('Enter both HTTP(S) source URLs.');return 2
        elif source_choice!='1':print('Invalid source choice.');return 2
        with console_activity('Installing environment') as progress:
            row=backend.install(mode,selected,index=index,progress=progress,emit=print,python_channel=python_channel)
    if input('Open the terminal application now? [Y/n]: ').strip().lower() not in ['n','no']:
        return backend.open_application(row['python'],terminal=True).wait()
    return 0


def graphical(build_only=False):
    root=backend.ROOT
    from PyQt5 import QtCore as C,QtGui as G,QtWidgets as W
    class Worker(C.QThread):
        result=C.pyqtSignal(object);failed=C.pyqtSignal(str);line=C.pyqtSignal(str);progress=C.pyqtSignal(int,str)
        def __init__(self,call):super().__init__();self.call=call;self.stop=threading.Event()
        def run(self):
            try:self.result.emit(self.call(self))
            except Exception as exc:self.failed.emit(str(exc))
    class Window(W.QMainWindow):
        def __init__(self):
            super().__init__();self.setWindowTitle('PyQuakeLoc | Environment');self.resize(1030,790)
            self.live_timer=C.QTimer(self);self.live_timer.timeout.connect(self.heartbeat)
            self.rows=[];self.work=None;self.pending=None;self.verified=None;self.user_choice=False;self.active_rows={}
            self.setStyleSheet('''
                QMainWindow {background:#f4f6f8;}
                QWidget {font-size:16px;color:#263747;}
                QLabel#Title {font-size:28px;font-weight:600;color:#1d405e;}
                QLabel#Subtitle {color:#647788;font-size:16px;}
                QGroupBox {background:white;border:1px solid #d8e0e7;border-radius:6px;margin-top:12px;padding:12px;}
                QGroupBox::title {subcontrol-origin:margin;left:13px;padding:0 5px;color:#365671;font-weight:600;}
                QPushButton {background:white;border:1px solid #c6d1dc;border-radius:4px;padding:8px 15px;}
                QPushButton:hover {background:#eaf1f7;}
                QPushButton#Primary {background:#28699f;border:1px solid #28699f;color:white;font-weight:600;}
                QPushButton:disabled {background:#edf0f3;color:#97a3ae;border-color:#d7dfe6;}
                QLineEdit,QComboBox {background:white;border:1px solid #c7d2dd;border-radius:3px;padding:7px;min-height:19px;}
                QTableWidget {background:white;border:0;gridline-color:#e5ebef;}
                QHeaderView::section {background:#eef3f7;border:0;border-bottom:1px solid #d8e0e7;padding:7px;text-align:left;}
                QProgressBar {border:1px solid #d6dfe7;border-radius:4px;background:#eaf0f4;text-align:center;min-height:19px;}
                QProgressBar::chunk {background:#4b8ab7;}
            ''')
            central=W.QWidget();self.setCentralWidget(central);layout=W.QVBoxLayout(central);layout.setContentsMargins(25,20,25,20);layout.setSpacing(13)
            header=W.QHBoxLayout();heading=W.QVBoxLayout();title=W.QLabel('PyQuakeLoc');title.setObjectName('Title');heading.addWidget(title)
            sub=W.QLabel('One environment. The complete workflow.');sub.setObjectName('Subtitle');heading.addWidget(sub);header.addLayout(heading);header.addStretch();header.addWidget(W.QLabel('1.0  ·  '+__import__('platform').system()+' '+__import__('platform').machine()));layout.addLayout(header)
            self.banner=W.QLabel('Checking existing environments…');self.banner.setWordWrap(True);self.banner.setStyleSheet('background:#e7eff7;padding:12px;border-radius:4px;color:#285778;');layout.addWidget(self.banner)
            scroll=W.QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(W.QFrame.NoFrame)
            form_body=W.QWidget();form_layout=W.QVBoxLayout(form_body);form_layout.setContentsMargins(0,0,0,0);form_layout.setSpacing(10)
            scroll.setWidget(form_body);layout.addWidget(scroll,1)
            self.options=W.QGroupBox('Environment');form=W.QGridLayout(self.options)
            self.existing=W.QRadioButton('Use an existing environment');self.existing.setChecked(True);self.new=W.QRadioButton('Create a complete environment')
            form.addWidget(self.existing,0,0,1,2);form.addWidget(self.new,0,2,1,2)
            self.combo=W.QComboBox();self.combo.setSizeAdjustPolicy(W.QComboBox.AdjustToMinimumContentsLengthWithIcon);self.combo.setMinimumContentsLength(30);form.addWidget(self.combo,1,0,1,3)
            self.scan_button=W.QPushButton('Scan again');self.scan_button.setMaximumWidth(150);self.scan_button.clicked.connect(self.scan);form.addWidget(self.scan_button,1,3)
            self.path=W.QLabel('');self.path.setObjectName('Subtitle');self.path.setWordWrap(True);self.path.setTextInteractionFlags(C.Qt.TextSelectableByMouse);form.addWidget(self.path,2,0,1,3)
            self.browse_button=W.QPushButton('Choose Python');self.browse_button.setMaximumWidth(150);self.browse_button.clicked.connect(self.choose);form.addWidget(self.browse_button,2,3)
            self.new_location=W.QLineEdit(str(backend.default_environment()));self.new_location.setToolTip('The dedicated environment includes its own Python; system Python stays unchanged.')
            form.addWidget(self.new_location,3,0,1,3);self.new_browse=W.QPushButton('Choose folder');self.new_browse.setMaximumWidth(150);self.new_browse.clicked.connect(self.choose_folder);form.addWidget(self.new_browse,3,3)
            self.source=W.QComboBox();self.source.addItem('Online — download dependencies','online');
            if not backend.native_online_setup():self.source.addItem('Offline — use local package','offline')
            bundled=backend.bundled_folder(root);self.source.setCurrentIndex(1 if bundled else 0)
            form.addWidget(W.QLabel('Install source'),4,0);form.addWidget(self.source,4,1,1,3)
            self.wheels=W.QLineEdit(str(bundled) if bundled else '');self.wheels.setPlaceholderText('Select a complete offline dependency folder')
            self.offline_browse=W.QPushButton('Choose offline folder');self.offline_browse.clicked.connect(self.choose_offline)
            form.addWidget(self.wheels,5,0,1,3);form.addWidget(self.offline_browse,5,3)
            self.source.currentIndexChanged.connect(self.source_changed)
            form_layout.addWidget(self.options)
            group=W.QGroupBox('Dependency check');inside=W.QVBoxLayout(group);bar=W.QHBoxLayout();self.summary=W.QLabel('Searching common Conda, venv and PATH locations.');bar.addWidget(self.summary);bar.addStretch();self.show_all=W.QCheckBox('Show all');self.show_all.toggled.connect(self.refresh);bar.addWidget(self.show_all);inside.addLayout(bar)
            self.table=W.QTableWidget(0,4);self.table.setHorizontalHeaderLabels(['Package','Installed','Required','Status']);self.table.verticalHeader().hide();self.table.setSelectionBehavior(W.QAbstractItemView.SelectRows);self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers);self.table.setShowGrid(False)
            self.table.horizontalHeader().setSectionResizeMode(0,W.QHeaderView.Stretch);self.table.horizontalHeader().setSectionResizeMode(1,W.QHeaderView.ResizeToContents);self.table.horizontalHeader().setSectionResizeMode(2,W.QHeaderView.Stretch);self.table.horizontalHeader().setSectionResizeMode(3,W.QHeaderView.ResizeToContents);self.table.setMinimumHeight(175);inside.addWidget(self.table);form_layout.addWidget(group,1)
            self.advanced_button=W.QToolButton();self.advanced_button.setText('Download sources');self.advanced_button.setCheckable(True);self.advanced_button.setArrowType(C.Qt.RightArrow);self.advanced_button.setToolButtonStyle(C.Qt.ToolButtonTextBesideIcon);form_layout.addWidget(self.advanced_button)
            self.advanced=W.QWidget();advanced_form=W.QFormLayout(self.advanced);advanced_form.setContentsMargins(0,0,0,0);self.python_source=W.QComboBox();self.pip_source=W.QComboBox()
            for label,value in [('Official (default)','official'),('Tsinghua mirror','tuna'),('Custom URL','custom')]:
                self.python_source.addItem(label,value);self.pip_source.addItem(label,value)
            self.python_url=W.QLineEdit();self.python_url.setPlaceholderText('https://host/conda-forge')
            self.index=W.QLineEdit();self.index.setPlaceholderText('https://host/simple')
            advanced_form.addRow('Python environment',self.python_source);advanced_form.addRow('Custom Python URL',self.python_url)
            advanced_form.addRow('pip dependencies',self.pip_source);advanced_form.addRow('Custom pip URL',self.index)
            self.python_source.currentIndexChanged.connect(self.download_source_changed);self.pip_source.currentIndexChanged.connect(self.download_source_changed)
            self.download_source_changed()
            self.advanced.hide();form_layout.addWidget(self.advanced)
            self.advanced_button.toggled.connect(lambda shown:(self.advanced.setVisible(shown),self.advanced_button.setArrowType(C.Qt.DownArrow if shown else C.Qt.RightArrow)))
            self.advanced_button.setChecked(True)
            self.progress=W.QProgressBar();self.progress.setValue(0);layout.addWidget(self.progress)
            self.log_button=W.QToolButton();self.log_button.setText('Installation log');self.log_button.setCheckable(True);self.log_button.setArrowType(C.Qt.RightArrow);self.log_button.setToolButtonStyle(C.Qt.ToolButtonTextBesideIcon);layout.addWidget(self.log_button)
            self.log=W.QPlainTextEdit();self.log.setReadOnly(True);self.log.setMaximumBlockCount(1500);self.log.setMaximumHeight(135);self.log.hide();layout.addWidget(self.log);self.log_button.toggled.connect(self.log.setVisible)
            footer=W.QHBoxLayout();self.note=W.QLabel('Compatible installed packages are retained. Related dependencies may need changes.');self.note.setObjectName('Subtitle');self.note.setWordWrap(True);footer.addWidget(self.note,1)
            self.stop_button=W.QPushButton('Stop');self.stop_button.setEnabled(False);self.stop_button.clicked.connect(self.stop);footer.addWidget(self.stop_button)
            self.install_button=W.QPushButton('Install dependencies');self.install_button.setObjectName('Primary');self.install_button.clicked.connect(self.apply);footer.addWidget(self.install_button)
            self.open_button=W.QPushButton('Open program');self.open_button.setEnabled(False);self.open_button.clicked.connect(self.open_program);footer.addWidget(self.open_button);layout.addLayout(footer)
            self.combo.currentIndexChanged.connect(self.selection);self.existing.toggled.connect(self.selection);self.source_changed();C.QTimer.singleShot(0,self.scan)
        def download_source_changed(self):
            self.python_url.setEnabled(self.python_source.currentData()=='custom')
            self.index.setEnabled(self.pip_source.currentData()=='custom')
        def source_changed(self):
            offline=self.source.currentData()=='offline';self.wheels.setVisible(offline);self.offline_browse.setVisible(offline)
            self.advanced_button.setEnabled(not offline);self.advanced.setEnabled(not offline)
            if not offline:self.download_source_changed()
            if self.new.isChecked():self.refresh()
        def choose_offline(self):
            folder=W.QFileDialog.getExistingDirectory(self,'Choose the offline dependency folder',str(root/'data'))
            if folder:self.wheels.setText(folder)
        def busy(self,yes):
            self.options.setEnabled(not yes);self.advanced.setEnabled(not yes);self.install_button.setEnabled(not yes);self.stop_button.setEnabled(yes);self.show_all.setEnabled(not yes)
        def launch_job(self,call,done,install=False):
            if self.work and self.work.isRunning():return
            self.busy(True);self.installing=install;self.pending=None
            self.job_started=self.step_started=time.monotonic();self.step_text=self.banner.text()
            self.progress.setRange(0,0);self.live_timer.start(200)
            work=Worker(call);self.work=work;work.line.connect(self.log.appendPlainText);work.progress.connect(self.update_progress)
            work.result.connect(lambda data:setattr(self,'pending',(done,data)));work.failed.connect(self.failed);work.finished.connect(self.job_finished);work.start()
        def job_finished(self):
            self.busy(False)
            if self.pending:
                done,data=self.pending;self.pending=None;done(data)
            self.live_timer.stop();self.progress.setRange(0,100)
            self.refresh()
        def failed(self,message):
            self.live_timer.stop()
            self.banner.setText(message);self.log.appendPlainText(message);self.log_button.setChecked(True);self.progress.setRange(0,100);self.progress.setValue(0)
        def heartbeat(self):
            if self.work and self.work.isRunning():
                elapsed=int(time.monotonic()-self.job_started)
                step_elapsed=int(time.monotonic()-self.step_started)
                self.banner.setText(f'{self.step_text} | step {step_elapsed}s | total {elapsed}s')
        def update_progress(self,value,text):
            if text != self.step_text:self.step_started=time.monotonic()
            self.step_text=text
            if value==100:
                self.progress.setRange(0,100);self.progress.setValue(100)
            else:self.progress.setRange(0,0)
            self.heartbeat()
        def scan(self):
            self.banner.setText('Checking existing environments…');self.launch_job(lambda worker:backend.discover(),self.loaded)
        def loaded(self,rows):
            self.rows=rows;self.combo.blockSignals(True);self.combo.clear()
            previous=backend.saved_environment().get('python')
            for row in rows:
                label=f"{Path(row['prefix']).name}  ·  Python {'.'.join(map(str,row['version']))}  ·  "+('Ready' if row['ready'] else (str(len(row['issues']))+' packages to complete' if row['compatible'] else 'Incompatible Python'))
                if row['python']==previous:label+='  [Last used]'
                self.combo.addItem(label,row);self.combo.setItemData(self.combo.count()-1,row['python'],C.Qt.ToolTipRole)
            self.combo.blockSignals(False)
            usable=next((i for i,row in enumerate(rows) if row['ready'] or row['repairable']),None)
            if usable is None:self.new.setChecked(True)
            else:self.combo.setCurrentIndex(usable)
            count = len(rows)
            environments = 'environment' if count == 1 else 'environments'
            self.banner.setText(f'Found {count} Python {environments}. Select one or create a new environment.')
            self.selection()
        def selection(self):
            self.verified=None;self.open_button.setEnabled(False);self.refresh()
        def current(self):return self.combo.currentData() if self.existing.isChecked() else None
        def refresh(self):
            fresh=self.new.isChecked();self.combo.setVisible(not fresh);self.scan_button.setVisible(not fresh);self.path.setVisible(not fresh);self.browse_button.setVisible(not fresh);self.new_location.setVisible(fresh);self.new_browse.setVisible(fresh)
            row=self.current();entries=[]
            if fresh:
                self.summary.setText('Python 3.12 and workflow dependencies. No existing Conda installation required.');self.install_button.setText('Create Python environment')
                entries=[{'name':key,'installed':None,'required':', '.join(value),'reason':'will be installed' if self.source.currentData()=='online' else 'installation planned'}
                         for key,value in backend.requirements().items()]
            elif row:
                self.path.setText(row['python']);self.path.setToolTip(row['python'])
                self.summary.setText(f"{len(row['satisfied'])} requirements satisfied  ·  {len(row['issues'])} missing or incompatible")
                self.install_button.setText('Verify and use environment' if row['ready'] else f"Install missing ({len(row['issues'])})")
                entries=list(row['issues'])+(list(row['satisfied']) if self.show_all.isChecked() else [])
                if not row['compatible']:self.summary.setText('Python 3.12 required. This interpreter will not be replaced.')
                elif not row['ready'] and row.get('externally_managed'):self.summary.setText('OS-managed Python. Choose a user environment or create a new one.')
                elif not row['ready'] and not row.get('writable'):self.summary.setText('Read-only environment. Choose a writable environment or create a new one.')
            if not (self.work and self.work.isRunning()):self.install_button.setEnabled(fresh or bool(row and (row['ready'] or row['repairable'])))
            self.table.setRowCount(len(entries))
            for i,item in enumerate(entries):
                status='Satisfied' if row and item in row['satisfied'] else item['reason'].capitalize()
                for j,value in enumerate([item['name'],item['installed'] or '—',item['required'],status]):
                    cell=W.QTableWidgetItem(value);cell.setToolTip(value);self.table.setItem(i,j,cell)
                self.table.setRowHeight(i,30)
        def choose(self):
            selected,_=W.QFileDialog.getOpenFileName(self,'Choose an existing Python interpreter',str(Path.home()))
            if selected:
                def loaded(row):
                    backend.remember_environment(row['python'])
                    rows=[r for r in self.rows if r['prefix']!=row['prefix']];self.loaded([row,*rows]);self.combo.setCurrentIndex(0);self.existing.setChecked(True)
                self.launch_job(lambda worker:backend.inspect(selected),loaded)
        def choose_folder(self):
            folder=W.QFileDialog.getExistingDirectory(self,'Choose an empty environment folder',str(Path.home()))
            if folder:self.new_location.setText(folder)
        def apply(self):
            row=self.current();self.open_button.setEnabled(False)
            if row and row['ready']:
                self.banner.setText('Verifying workflow and model inference…');self.launch_job(lambda worker:backend.verify_and_bind(row['python'],worker.line.emit,worker.progress.emit,worker.stop),self.completed,True);return
            offline=self.source.currentData()=='offline'
            mode='new' if self.new.isChecked() else 'existing';choice=self.new_location.text() if mode=='new' else row['python'];index='' if offline else self.index.text().strip();wheels=self.wheels.text().strip() if offline else ''
            python_channel=self.python_source.currentData()
            if python_channel=='custom':python_channel=self.python_url.text().strip()
            pip_choice=self.pip_source.currentData()
            if not offline:
                index={'auto':'','official':'https://pypi.org/simple','tuna':'https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple','custom':self.index.text().strip()}[pip_choice]
                if (self.python_source.currentData()=='custom' and not python_channel.startswith(('https://','http://'))) or (pip_choice=='custom' and not index.startswith(('https://','http://'))):
                    self.failed('Enter an HTTP(S) URL for each custom source.');return
            if offline and not wheels:self.failed('Select the offline dependency folder first.');return
            self.log.clear();self.banner.setText('Preparing the environment…')
            self.launch_job(lambda worker:backend.install(mode,choice,index,wheels,emit=worker.line.emit,progress=worker.progress.emit,stop=worker.stop,python_channel=python_channel),self.completed,True)
        def completed(self,row):
            self.loaded([row,*[r for r in self.rows if r['prefix']!=row['prefix']]]);self.existing.setChecked(True);self.verified=row;self.open_button.setEnabled(True);self.progress.setValue(100);self.banner.setText('Environment ready. You can now open the complete workflow.')
        def stop(self):
            if self.work and self.work.isRunning():self.work.stop.set();self.banner.setText('Stopping. Waiting for the current operation to finish…')
        def open_program(self):
            if self.verified:backend.open_application(self.verified['python']);self.close()
        def closeEvent(self,event):
            if self.work and self.work.isRunning():self.stop();event.ignore()
            else:event.accept()
    app=W.QApplication.instance() or W.QApplication(sys.argv[:1]);app.setFont(G.QFont('Sans Serif',12));window=Window();window.show()
    # The class is exposed for offscreen interaction tests without inventing screenshots.
    graphical.window=window
    if build_only:return app,window
    return app.exec_()


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--terminal',action='store_true');parser.add_argument('--setup',action='store_true');parser.add_argument('--check',action='store_true');parser.add_argument('--runtime-info',action='store_true');args,extra=parser.parse_known_args()
    if args.runtime_info:
        import json
        print(json.dumps({'python':sys.executable,'version':list(sys.version_info[:3]),'prefix':sys.prefix}));return 0
    if args.check:
        import json
        print(json.dumps(backend.discover(),indent=2));return 0
    saved=backend.saved_environment()
    if saved and not args.setup:
        try:
            data=backend.inspect(saved['python'])
            if data['ready'] and saved.get('requirements')==backend.manifest_hash() and backend.saved_is_verified(saved):return backend.open_application(saved['python'],terminal=args.terminal,args=extra).wait()
        except Exception:pass
    if args.terminal:
        try:
            from bootstrap_terminal import main as terminal_ui
            return terminal_ui()
        except (KeyboardInterrupt,EOFError):print('\nCancelled.');return 130
        except Exception as exc:print('Setup failed: '+str(exc),file=sys.stderr);return 1
    if sys.platform!='darwin' and not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY') or os.environ.get('QT_QPA_PLATFORM') in ['offscreen','minimal']):
        print('No desktop session. Use: bash start_terminal.sh',file=sys.stderr);return 2
    return graphical()

if __name__=='__main__':raise SystemExit(main())
