"""Single-screen terminal environment selector using the bundled UI library."""
from __future__ import annotations
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading
import time
from prompt_toolkit.application import Application,in_terminal
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout.dimension import Dimension as D
from prompt_toolkit.layout import Layout,HSplit,VSplit,DynamicContainer,Window,ConditionalContainer,FloatContainer,Float
from prompt_toolkit.filters import Condition
from prompt_toolkit.widgets import Box,Label,Button,RadioList,TextArea,Frame,Checkbox
from prompt_toolkit.styles import Style
import environment as backend
from scrolling import FormScrollPane
from terminal_resize import install_resize_refresh
from folder_picker import FolderPicker,FilePicker
from text_edit import EditableTextArea as TextArea


class EnvironmentTerminal:
    def __init__(self,**kwargs):
        self.rows=[];self.current=None;self.mode='existing';self.worker=False;self.stop=threading.Event();self.verified=None;self.lines=[];self.status='Scanning existing Python environments…';self.progress='Not installed';self.pool=None
        self.options=RadioList([('new','Create a complete environment')]);self.options._handle_enter=self.selected
        self.manual=TextArea(multiline=False,height=1,focus_on_click=True)
        self.folder=TextArea(text=str(backend.default_environment()),multiline=False,height=1,focus_on_click=True)
        self.folder_picker=None;self.picker_focus=None
        self.folder_button=Button('Choose folder',self.choose_folder,width=17)
        bundled=backend.bundled_folder(backend.ROOT)
        self.source=RadioList([('online','Online: download dependencies')]+([] if backend.native_online_setup() else [('offline','Offline: use the local dependency package')]),default='offline' if bundled else 'online')
        self.index=TextArea(multiline=False,height=1,focus_on_click=True);self.wheels=TextArea(text=str(bundled) if bundled else '',multiline=False,height=1,focus_on_click=True);self.advanced=Checkbox('Download sources',checked=True)
        choices=[('official','Official (default)'),('tuna','Tsinghua mirror'),('custom','Custom URL')]
        self.python_source=RadioList(choices,default='official');self.pip_source=RadioList(choices,default='official')
        self.python_url=TextArea(multiline=False,height=1,focus_on_click=True)
        self.log=TextArea(text='',read_only=True,scrollbar=True,height=D(min=3,preferred=6,max=8,weight=1))
        def panel(title,content):
            tone={'1':'project','2':'data','3':'results'}[title[0]]
            return HSplit([Label(title,style='class:group-'+tone),
                VSplit([Window(width=1,char='│',style='class:rule-'+tone),
                    Box(HSplit(content,padding=1,width=D(weight=1)),padding=0,padding_left=2,padding_right=1,padding_top=1,padding_bottom=1,width=D(weight=1))])],
                width=D(weight=1))
        environment_panel=panel('1  Python environment',[self.options,
            ConditionalContainer(HSplit([
                Label('Another Python / environment folder (optional)'),self.manual,
                VSplit([Button('Choose Python',self.choose_python,width=17),Button('Check path',self.check_manual,width=16),Button('Scan again',self.scan,width=16)],padding=1),
            ]),Condition(lambda:self.mode=='existing')),
            ConditionalContainer(HSplit([Label('New environment folder'),VSplit([self.folder,self.folder_button],padding=1),
                Label('Click to edit, or Choose folder to browse. The selected folder can be outside this program.',style='class:hint')]),Condition(lambda:self.mode=='new')),
        ])
        source_panel=panel('2  Installation source',[self.source,
            ConditionalContainer(HSplit([Label('Offline dependency folder'),self.wheels]),Condition(lambda:self.source.current_value=='offline')),
            self.advanced,
            ConditionalContainer(HSplit([
                Label('Python environment source'),self.python_source,
                ConditionalContainer(HSplit([Label('Custom conda-forge channel URL'),self.python_url]),Condition(lambda:self.python_source.current_value=='custom')),
                Label('pip dependency source'),self.pip_source,
                ConditionalContainer(HSplit([Label('Custom pip index URL (ending /simple)'),self.index]),Condition(lambda:self.pip_source.current_value=='custom')),
            ],padding=1),Condition(lambda:self.advanced.checked and self.source.current_value=='online')),
        ])
        checks_panel=panel('3  Dependency status',[DynamicContainer(self.details)])
        form=HSplit([environment_panel,source_panel,checks_panel],padding=1,width=D(weight=1))
        self.form_pane=FormScrollPane(form,height=D(weight=1))
        self.apply_button=Button('Install / use environment',self.apply,width=29)
        actions=Frame(HSplit([
            VSplit([self.apply_button,Button('Open program',self.open,width=18),Button('Stop',self.cancel),Button('Close',self.close)],padding=2),
            Label('Right-click: edit menu | Ctrl+A / F2: select all | Ctrl+U: clear | Ctrl+Z: undo | Ctrl+Y: redo | Tab: next | PgUp/PgDn: scroll | Ctrl+L: redraw | Ctrl+Q: close',style='class:hint')
        ]),title='Actions')
        self.body=HSplit([
            Label('PyQuakeLoc 1.0 | Environment',style='class:header'),Label(lambda:self.status),
            Frame(self.form_pane,title='Environment'),
            Frame(HSplit([Label(self.live_progress),self.log]),title='Installation log'),actions,
        ],padding=0,height=D(weight=1))
        self.root=FloatContainer(self.body,floats=[])
        keys=KeyBindings()
        @keys.add('pageup',eager=True,filter=Condition(lambda:self.folder_picker is None))
        def pageup(event):self.form_pane.page(-1)
        @keys.add('pagedown',eager=True,filter=Condition(lambda:self.folder_picker is None))
        def pagedown(event):self.form_pane.page(1)
        @keys.add('c-c')
        def cancel(event):self.cancel()
        @keys.add('c-q')
        def close(event):self.close()
        @keys.add('escape',is_global=True,eager=True,filter=Condition(lambda:self.folder_picker is not None or getattr(self.app,'_pyquakeloc_edit_menu_close',None) is not None))
        def dismiss_folder(event):
            closer=getattr(self.app,'_pyquakeloc_edit_menu_close',None)
            if closer:closer()
            else:self.close_folder_picker()
        self.app=Application(refresh_interval=.2,terminal_size_polling_interval=.2,layout=Layout(self.root),key_bindings=keys,full_screen=True,mouse_support=True,style=Style.from_dict({'':'bg:#152431 #e1e8ef','header':'bg:#24445b #ffffff bold','frame.border':'#435365','frame.label':'#aab4c3 bold','button':'bg:#30465b #e1e8ef','button.focused':'bg:#8dd5e4 #10202a bold','text-area':'bg:#293f52 #ffffff','hint':'#9eb5c6','group-project':'bg:#3b3023 #e6c58d bold','group-data':'bg:#183b3c #9bdbd0 bold','group-results':'bg:#263b2d #b0d5ad bold','rule-project':'#ad8e56','rule-data':'#53998e','rule-results':'#719369','dialog':'bg:#203747 #e1e8ef','dialog.body':'bg:#203747 #e1e8ef'}),**kwargs)
        self.resize_refresh=install_resize_refresh(self.app,keys)
    def choose_folder(self):
        closer=getattr(self.app,'_pyquakeloc_edit_menu_close',None)
        if closer:closer()
        if self.worker or self.folder_picker is not None:return
        def selected(path):
            self.folder.text=path;self.verified=None
            self.close_folder_picker();self.status='Environment folder selected. Install / use environment starts setup.'
        self.picker_focus=self.folder
        self.folder_picker=FolderPicker(self.folder.text,selected,self.close_folder_picker)
        self.root.floats.append(Float(content=self.folder_picker.container))
        self.app.layout.focus(self.folder_picker.address);self.app.invalidate()
    def choose_python(self):
        if self.worker or self.folder_picker is not None:return
        initial=self.manual.text.strip() or str(Path.home())
        def selected(path):
            self.manual.text=path;self.verified=None;self.close_folder_picker()
            self.status='Python selected. Check path inspects it without installing.'
        self.picker_focus=self.manual
        self.folder_picker=FilePicker(initial,selected,self.close_folder_picker,title='Choose Python executable')
        self.root.floats.append(Float(content=self.folder_picker.container))
        self.app.layout.focus(self.folder_picker.address);self.app.invalidate()
    def close_folder_picker(self):
        closer=getattr(self.app,'_pyquakeloc_edit_menu_close',None)
        if closer:closer()
        self.root.floats.clear();self.folder_picker=None
        self.app.layout.focus(self.picker_focus or self.folder);self.picker_focus=None;self.app.invalidate()
    def selected(self):
        if self.worker:return
        self.options.current_value=self.options.values[self.options._selected_index][0]
        self.mode='new' if self.options.current_value=='new' else 'existing';self.current=next((r for r in self.rows if r['python']==self.options.current_value),None);self.verified=None;self.update_action();self.app.invalidate()
    def update_action(self):
        self.apply_button.text='Create environment' if self.mode=='new' else 'Verify / use environment' if self.current and self.current['ready'] else 'Install missing dependencies'
    def details(self):
        if self.mode=='new':return Label('Creates an independent Python 3.12 and installs the complete workflow.\nSystem Python and Conda are not changed.')
        if not self.current:return Label('Choose an environment or enter its path, then select Check path.')
        row=self.current
        if not row['compatible']:return Label('Python 3.12 is required. Existing Python will not be replaced.')
        if not row['ready'] and row.get('externally_managed'):return Label('OS-managed Python. Choose a user environment or create a new one.')
        if not row['ready'] and not row.get('writable'):return Label('Read-only environment. Choose a writable environment or create a new one.')
        issues=row['issues'];shown=issues[:4]
        text=f"{row['python']}\n{len(row['satisfied'])} satisfied | {len(issues)} missing / incompatible\n"+'\n'.join(item['required']+' | '+(item['installed'] or 'missing') for item in shown)
        if len(issues)>4:text+=f'\n… and {len(issues)-4} more packages'
        return Label(text)
    def live_progress(self):
        if not self.worker:
            return self.progress
        elapsed = int(time.monotonic() - self.job_started)
        step_elapsed = int(time.monotonic() - self.step_started)
        return f'{self.progress} | step {step_elapsed}s | total {elapsed}s'

    def append(self,row):
        self.lines.append(row);self.lines=self.lines[-600:];self.log.text='\n'.join(self.lines);self.log.buffer.cursor_position=len(self.log.text);self.app.invalidate()
    def job(self,work,done):
        if self.worker:return
        self.worker=True;self.job_started=self.step_started=time.monotonic();self.progress=self.status;self.stop.clear();loop=asyncio.get_running_loop();self.pool=ThreadPoolExecutor(max_workers=1)
        async def perform():
            try:
                result=await loop.run_in_executor(self.pool,work);done(result)
            except Exception as exc:self.status=str(exc);self.append(str(exc))
            finally:self.worker=False;self.pool.shutdown(wait=False);self.pool=None;self.app.invalidate()
        self.app.create_background_task(perform());self.app.invalidate()
    def scan(self):
        if self.worker:return
        self.status='Checking common Conda, venv and PATH locations…';self.job(backend.discover,self.loaded)
    def loaded(self,rows):
        self.verified=None;self.rows=rows
        previous=backend.saved_environment().get('python')
        self.options.values=[(row['python'],f"{Path(row['prefix']).name} | Python {'.'.join(map(str,row['version']))} | "+('ready' if row['ready'] else (str(len(row['issues']))+' packages' if row['compatible'] else 'incompatible Python'))+(' [Last used]' if row['python']==previous else '')) for row in rows]+[('new','Create a complete environment (Python included)')]
        self.options.current_value=next((r['python'] for r in rows if r['ready'] or r['repairable']),'new');self.options._selected_index=next(i for i,(value,_) in enumerate(self.options.values) if value==self.options.current_value)
        self.mode='new' if self.options.current_value=='new' else 'existing';self.current=next((r for r in rows if r['python']==self.options.current_value),None);self.update_action();self.status=f'{len(rows)} environments found. Select one, then Install / use environment.'
    def check_manual(self):
        if not self.manual.text.strip():self.status='Enter a Python executable or environment folder.';return
        def done(row):
            backend.remember_environment(row['python'])
            self.loaded([row,*[r for r in self.rows if r['prefix']!=row['prefix']]])
            self.options.current_value=row['python'];self.options._selected_index=0;self.current=row;self.mode='existing'
        self.job(lambda:backend.inspect(self.manual.text.strip()),done)
    def apply(self):
        if self.worker:return
        if self.mode=='existing' and not self.current:self.status='Select an existing environment first.';return
        offline=self.source.current_value=='offline'
        mode=self.mode;choice=self.folder.text if mode=='new' else self.current['python'];index='' if offline else self.index.text.strip();wheels=self.wheels.text.strip() if offline else '';loop=asyncio.get_running_loop()
        python_channel=self.python_source.current_value
        if python_channel=='custom':python_channel=self.python_url.text.strip()
        pip_choice=self.pip_source.current_value
        if not offline:
            index={'auto':'','official':'https://pypi.org/simple','tuna':'https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple','custom':self.index.text.strip()}[pip_choice]
            if (self.python_source.current_value=='custom' and not python_channel.startswith(('https://','http://'))) or (pip_choice=='custom' and not index.startswith(('https://','http://'))):
                self.status='Enter an HTTP(S) URL for each custom source.';return
        if offline and not wheels:self.status='Select the offline dependency folder first.';return
        if self.current and not self.current['compatible']:self.status='Choose Python 3.12 or create a new environment.';return
        def progress(value,text):
            def update():
                if text != self.progress:self.step_started=time.monotonic()
                self.progress=text;self.status=text;self.app.invalidate()
            loop.call_soon_threadsafe(update)
        def emit(row):loop.call_soon_threadsafe(self.append,row)
        def work():
            if mode=='existing' and self.current['ready']:return backend.verify_and_bind(choice,emit,progress,self.stop)
            return backend.install(mode,choice,index,wheels,emit,progress,self.stop,python_channel=python_channel)
        def done(row):
            self.loaded([row,*[r for r in self.rows if r['prefix']!=row['prefix']]])
            self.verified=row;self.status='Environment ready. Select Open program.';self.progress='[100%] Verified and saved'
        self.job(work,done)
    def open(self):
        if self.worker:return
        if not self.verified:self.status='First select Install / use environment to verify and save it.';return
        python=self.verified['python']
        async def launch():
            async with in_terminal():
                process=backend.open_application(python,terminal=True)
                while process.poll() is None:await asyncio.sleep(.2)
        self.app.create_background_task(launch())
    def cancel(self):
        if self.worker:self.stop.set();self.status='Stopping. Waiting for the current operation to finish…';self.app.invalidate()
    def close(self):
        if self.worker:self.cancel()
        else:self.app.exit(result=0)
    def run(self):return self.app.run(pre_run=self.scan)


def main():return EnvironmentTerminal().run()
