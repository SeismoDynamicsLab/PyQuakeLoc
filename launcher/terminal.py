"""Mouse-enabled terminal forms using the same configuration and CLI as Qt."""
from __future__ import annotations
import asyncio
import codecs
from concurrent.futures import ThreadPoolExecutor
import copy
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import textwrap
import time

from prompt_toolkit.application import Application, get_app, in_terminal
from prompt_toolkit.completion import PathCompleter
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.filters import Condition
from prompt_toolkit.layout.menus import CompletionsMenu
from prompt_toolkit.layout import (ConditionalContainer, DynamicContainer, Float, FloatContainer, HSplit,
                                  Layout, ScrollablePane, VSplit, Window)
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.layout.dimension import Dimension as D
from prompt_toolkit.layout.containers import WindowAlign
from prompt_toolkit.mouse_events import MouseEventType
from prompt_toolkit.styles import Style
from prompt_toolkit.output import ColorDepth
from prompt_toolkit.widgets import (Box, Button, Checkbox, Dialog, Frame, Label,
                                   RadioList, TextArea)

from launcher.core import (STAGES, STAGE_NAMES, assign, apply_run_output, run_output_name, command, completed_version_choices, editable_run_inputs,
                           display_command, lookup, named_input_choices, named_input_version, next_run_version,
                           relative_stage_message, resolve_path, run_output_message, run_version_inputs,
                           run_version_rows, run_version_summary, saved_output_names, set_stage_output,
                           stage_output_prefix, show_differential_versions, stage_version_choices, stage_version_label, stage_version_rows,
                           version_scope, DIFFERENTIAL_STAGES, DIFFERENTIAL_VERSION, MAIN_STAGES, RELATIVE_MODES,
                           RELATIVE_STEPS, STAGE_ORDER, relative_range_summary,
                           relative_step_options, selected_run_range)
from launcher.workflow_view import (DATA_SOURCES, RUN_TASKS, TASK_HELP, data_source, suggested_run_range,
                                    input_coverage, input_summary, model_name, output_summary, results_label, route_text,
                                    task_problem, task_range)
from launcher.output_location import OutputLocation, output_problem, results_directory
from launcher.picker_catalog import fetch_catalog, weight_choices
from launcher.presentation import OPTIONS, help_text, label, option_label
from launcher.project_tools import changes, fields, result_summary, change_summary, failure_details
from launcher.terminal_state import TerminalState, validate_model
from launcher.text_edit import EditableTextArea as TextArea
from launcher.interpreter import InterpreterSelection
from launcher.scrolling import FormScrollPane
from launcher.folder_picker import FolderPicker, FilePicker
from launcher.path_fields import path_kind, output_path, initial_path
from launcher.terminal_resize import install_resize_refresh
from launcher.live_progress import output_lines, progress_match, stage_record, status_text, LogFilter
from launcher import terminal_font

PAGES = [('basic', 'Basic settings'), ('model', 'Velocity model'),
         ('download', '00  Waveform input'), ('pick', '01  Phase picking'),
         ('associate', '02  Phase association'), ('absolute', '03  Absolute location'),
         ('absolute_uncertainty', '    Location quality'), ('magnitude', '04  Magnitude estimation'),
         ('relocate', '05  Relative location'), ('bootstrap', '06  Bootstrap'),
         ('runtime', 'ENV Python environment'), ('environment', 'Environment / setup'), ('review', 'Checks / changes'),
         ('output','Output location'), ('run', 'Run and logs'), ('results', 'Results')]
ADVANCED_PAGES = ('model', 'download', 'pick', 'associate', 'absolute',
                  'absolute_uncertainty', 'magnitude', 'relocate', 'bootstrap', 'runtime')
TABS = [('basic','Basic settings'),('advanced','Advanced'),('output','Output location'),('run','Run and logs'),
        ('review','Checks'),('results','Results')]

STYLE = Style.from_dict({
    '': 'bg:#f4f6f8 #293443',
    'header': 'bg:#ffffff #182d43 bold', 'project-name': '#324d67 bold',
    'sidebar': 'bg:#f5f7fa #435971', 'tabs': 'bg:#edf1f5',
    'nav-item': '#435971', 'nav-active': 'bg:#e0edf8 #235f90 bold',
    'nav-focus': 'bg:#d0e4f4 #153e63 bold',
    'button': 'bg:#e8eff5 #324d67', 'button.focused': 'bg:#d0e4f4 #183e61 bold',
    'primary': 'bg:#28679d #ffffff bold', 'primary-focused': 'bg:#205783 #ffffff bold underline',
    'text-area': 'bg:#eff4f8 #293443', 'text-area focused': 'bg:#e0edf8 #182d43',
    'frame.border': '#c7d5e2', 'frame.label': '#435971 bold',
    'section': '#233e58 bold', 'hint': '#536c83', 'status': '#435971',
    'fold-header': 'bg:#edf3f8 #233e58 bold',
    'fold-header.focused': 'bg:#d0e4f4 #153e63 bold',
    'parameter-panel': 'bg:#ffffff #293443',
    'column-header': 'bg:#edf1f5 #435971 bold', 'field-divider': '#c7d5e2',
    'selected-text': 'bg:#b7d7f6 #152c43',
    'input-value': 'bg:#eff4f8 #293443', 'input-active': 'bg:#d9eaf9 #182d43',
    'input-edited': 'bg:#fff3d9 #293443', 'input-edited-active': 'bg:#ffeac2 #182d43',
    'actions': 'bg:#eef2f6 #435971', 'navigation': 'bg:#f5f7fa',
    'scrollbar.background': 'noreverse bg:#eef3f8 #637b91',
    'scrollbar.button': 'noreverse bg:#b8c9d9 #637b91',
    'scrollbar.arrow': 'noreverse bg:#eef3f8 #637b91',
    'scrollbar.start': 'nounderline', 'scrollbar.end': 'nounderline',
    'progress-done': 'bg:#28679d', 'progress-track': 'bg:#dce7f1',
    'run-heading': '#235f90 bold', 'run-line': '#ced9e4',
    'run-status': 'bg:#edf3f8 #233e58', 'run-elapsed': '#536c83',
    'run-complete': '#276347 bold', 'run-failed': '#8e3930 bold',
    'dialog': 'bg:#eef3f8 #293443', 'dialog.body': 'bg:#ffffff #293443',
    'radio-selected': '#205783 bold', 'checkbox-selected': '#205783 bold',
    'dropdown': 'bg:#ffffff #293443',
    'dropdown-selected': 'bg:#d9eaf9 #153e63 bold',
    'dropdown-checked': '#235f90',
})


RUN_STAGE_LABELS = {**STAGE_NAMES, 'ct': 'CT (ph2dt)', 'cc': 'CC (correlation)',
                    'relocate': 'hypoDD'}


def terminal_color_depth():
    if not os.environ.get('PROMPT_TOOLKIT_COLOR_DEPTH') and os.environ.get('COLORTERM','').lower() in ('truecolor','24bit'):
        return ColorDepth.DEPTH_24_BIT
    return None


def compact(value):
    if value is None:return 'null'
    if isinstance(value, list):
        import json
        return json.dumps(value, ensure_ascii=False)
    return str(value)


class FoldHeader(Button):
    """A full-width, left-aligned heading with the normal fold button controls."""
    def __init__(self, text, handler):
        super().__init__(text,handler=handler)
        self.window.align=WindowAlign.LEFT
        self.window.width=None
        self.window.height=None
        self.window.wrap_lines=Condition(lambda:True)
        self.window.char=' '
        self.window.style=lambda:('class:fold-header.focused' if get_app().layout.has_focus(self) else 'class:fold-header')

    def _get_text_fragments(self):
        def click(event):
            if event.event_type==MouseEventType.MOUSE_UP and self.handler:self.handler()
        return [('[SetCursorPosition]',''),('[SetMenuPosition]',''),('',self.text,click)]


def action_button(text, handler, *, primary=False):
    button=FoldHeader(' '+text+' ',handler)
    button.window.width=D.exact(len(text)+2)
    button.window.height=D.exact(1)
    button.window.style=lambda:(
        'class:primary-focused' if get_app().layout.has_focus(button) else 'class:primary'
    ) if primary else (
        'class:button.focused' if get_app().layout.has_focus(button) else 'class:button'
    )
    return button


class SelectorButton(FoldHeader):
    """A compact selector with the same visual cue as the graphical dropdown."""
    def __init__(self,text,handler,width):
        self.columns=width
        super().__init__(text,handler)
        self.window.width=D.exact(width)
        self.window.height=D.exact(1)
        self.window.style=lambda:('class:input-active' if get_app().layout.has_focus(self) else 'class:input-value')

    def _get_text_fragments(self):
        def click(event):
            if event.event_type==MouseEventType.MOUSE_UP:self.handler()
        width=self.columns-4
        text=str(self.text)
        if len(text)>width:text=text[:width-1]+'…'
        return [('[SetCursorPosition]',''),('[SetMenuPosition]',''),('',f' {text:<{width}} ▾ ',click)]


class DropdownList(RadioList):
    """Commit a mouse click or Enter immediately and keep the highlighted item visible."""
    def __init__(self,items,current,on_select):
        self.on_select=on_select
        super().__init__(items,default=current,open_character=' ',close_character=' ',
                         select_character='✓',show_cursor=False,
                         container_style='class:dropdown',selected_style='class:dropdown-selected',
                         checked_style='class:dropdown-checked')
        self.window.char=' '
        self.window.wrap_lines=Condition(lambda:False)

    @property
    def highlighted(self):
        return self.values[self._selected_index][0]

    def _handle_enter(self):
        super()._handle_enter()
        self.on_select(self.current_value)

    def _get_text_fragments(self):
        def mouse(event,original):
            if event.event_type in (MouseEventType.SCROLL_UP,MouseEventType.SCROLL_DOWN):
                direction=-1 if event.event_type==MouseEventType.SCROLL_UP else 1
                self._selected_index=max(0,min(len(self.values)-1,self._selected_index+direction))
                get_app().invalidate()
                return None
            return original(event)
        return [(style,text,lambda event,handler=handler:mouse(event,handler))
                for style,text,handler in super()._get_text_fragments()]


class Choice:
    def __init__(self, owner, values, current, width=25, descriptions=None, display=str):
        self.owner, self.values, self.value = owner, values, current
        self.descriptions=descriptions
        self.display=display
        self.button=SelectorButton(self.display(current),self.choose,width)
        self.width=width
        self.on_select=None

    def choose(self):
        def accept(value):
            self.value=value
            self.button.text=self.display(value)
            if self.on_select:self.on_select()
        items=[(value,self.display(value)) for value in self.values]
        self.owner.dropdown(self.button,items,self.value,accept,width=self.width+2,
                            descriptions=self.descriptions)


class TerminalApp:
    def __init__(self, config, *, input=None, output=None):
        self.state = TerminalState(config)
        self.package = Path(__file__).resolve().parent.parent
        self.page_pane=None
        self.initial_output = output
        self.page = 'basic'; self.bindings = []; self.model_widgets = None
        self.path_picker=None
        self.weight_catalogs={}
        self.body = Label(''); self.modal = None; self.modal_focus = None
        self.notice = ''
        if any(os.environ.get(k) for k in ('SSH_CONNECTION','SSH_CLIENT','SSH_TTY')):
            self.notice = 'SSH terminal · F9 for font settings'
        self.help = 'Tab Move   F3 Fold   Ctrl+S Save   Ctrl+F Search   F9 Font   Ctrl+Q Exit'
        self.log_text = ''; self.worker = None; self.process = None; self.stopping = False
        self.checking=False
        self.close_after_stop = False; self.progress = 'Ready to run'; self.issues = []
        self.progress_ratio=0.;self.stage_status={}
        self.collapsed = set(); self.focus_target = None
        self.advanced_page='download'
        self.version_editor_open=False
        self.version_paths_open=False
        self.version_rows=[]
        self.version_initial=''
        stage_titles=dict(MAIN_STAGES)
        self.input_source = data_source(self.state.basic)
        self.coverage_state = None
        self.run_task = Choice(self, list(RUN_TASKS), 'custom', width=25, display=RUN_TASKS.get)
        self.run_task.on_select = lambda: self.guarded(lambda: self.app.layout.focus(self.run_task.button))
        self.suggested_range = start, last = suggested_run_range(self.state.basic)
        self.first=Choice(self,list(stage_titles),start,width=23,display=stage_titles.get)
        self.last=Choice(self,list(stage_titles),last,width=23,display=stage_titles.get)
        self.relative_mode=Choice(self,list(RELATIVE_MODES),'full',width=20,display=RELATIVE_MODES.get)
        self.relative_first=Choice(self,RELATIVE_STEPS,'ct',width=22,display=RUN_STAGE_LABELS.get)
        self.relative_last=Choice(self,RELATIVE_STEPS,'relocate',width=22,display=RUN_STAGE_LABELS.get)
        self.interpreter_selection=InterpreterSelection(self.package)
        self.python=TextArea(text=self.interpreter_selection.initial,multiline=False,height=1)
        self.resume=Checkbox('Resume verified outputs',checked=False)
        self.resume.window.right_margins=[]
        self.batch_version=TextArea(multiline=False,height=1,focus_on_click=True,
                                    accept_handler=lambda _:self.commit_output_version())
        self.batch_version.buffer.on_text_changed+=lambda _:self.invalidate()
        self.batch_version.window.style=lambda:'class:input-active' if self.app.layout.has_focus(self.batch_version) else 'class:input-value'
        for choice in (self.first,self.last,self.relative_mode,self.relative_first,self.relative_last):
            choice.on_select=lambda choice=choice:self.change_run_range(choice)
        session = terminal_font.take_session(self.state.bundle.path)
        saved=(session.get('first'),session.get('last'))
        for choice,subchoice,key in zip((self.first,self.last),(self.relative_first,self.relative_last),saved):
            if key in STAGE_ORDER:
                self.choose_value(choice,'relocate' if key in RELATIVE_STEPS else key)
                if key in RELATIVE_STEPS:
                    self.choose_value(subchoice,key)
        if all(key in STAGE_ORDER for key in saved):
            self.choose_value(self.run_task, 'custom')
        if all(key in RELATIVE_STEPS for key in saved):
            steps=relative_step_options(self.state.basic)
            mode='full' if saved==(steps[0],steps[-1]) else 'solver' if saved==('relocate','relocate') else 'custom'
            self.choose_value(self.relative_mode,mode)
        if isinstance(session.get('python'), str):self.python.text = session['python']
        if isinstance(session.get('resume'), bool):self.resume.checked = session['resume']
        self.nav=[(key,FoldHeader(title,lambda k=key:self.navigate(k)))
                  for key,title in PAGES if key in ADVANCED_PAGES]
        self.tabs=[(key,action_button(title,lambda k=key:self.navigate(
            self.advanced_page if k=='advanced' else k))) for key,title in TABS]
        for _,button in self.nav:
            button.window.wrap_lines=Condition(lambda:False)
        self.sidebar_pane=FormScrollPane(HSplit([button for _,button in self.nav]),width=28)
        sidebar=ConditionalContainer(
            Box(self.sidebar_pane,padding=1,width=30,style='class:sidebar'),
            filter=Condition(lambda:self.page in ADVANCED_PAGES and self.terminal_columns() >= 96))
        self.font_button=action_button('Font',self.font_settings)
        toolbar=VSplit([
            Window(FormattedTextControl(self.header),height=1,style='class:header',width=D(weight=1)),
            action_button('Project',self.project_menu),
            action_button('Environment',self.environment_menu),
            action_button('Save settings',self.save),
        ],padding=1,height=1,style='class:header')
        self.page_menu = action_button('Pages', self.select_page)
        self.advanced_menu = action_button('Sections', self.select_advanced_section)

        def tab_row():
            columns = self.terminal_columns()
            if columns < 57:
                return VSplit([self.page_menu, Label(lambda: dict(PAGES)[self.page]), Window()], padding=1, height=1)
            short = ['Basic', 'Advanced', 'Output', 'Run', 'Checks', 'Results']
            items = []
            for (key, button), name in zip(self.tabs, short):
                title = name if columns < 104 else dict(TABS)[key]
                button.text = f' {title} '
                button.window.width = D.exact(len(title) + 2)
                items.append(button)
            return VSplit([*items, Window(width=D(weight=1))], padding=1, height=1)

        footer = VSplit([
            Window(FormattedTextControl(self.shortcut_hints),height=1,style='class:hint',wrap_lines=False),
            self.font_button,action_button('Exit',self.quit),
        ],padding=1,height=1,style='class:actions')
        self.screen=HSplit([
            Box(toolbar,padding_left=1,padding_right=1,padding_top=1,padding_bottom=1,style='class:header'),
            Box(DynamicContainer(tab_row),padding=0,padding_left=1,padding_right=1,style='class:tabs'),
            ConditionalContainer(VSplit([self.advanced_menu,Label(lambda:dict(PAGES)[self.page]),Window()],padding=1,height=1),
                                 filter=Condition(lambda:self.page in ADVANCED_PAGES and self.terminal_columns()<96)),
            VSplit([sidebar,DynamicContainer(lambda:self.body)],width=D(weight=1)),
            Window(FormattedTextControl(lambda:self.notice),height=1,style='class:status',wrap_lines=False),
            footer,
        ])
        self.completion_float=Float(xcursor=True,ycursor=True,content=CompletionsMenu(max_height=10,scroll_offset=1))
        self.root = FloatContainer(self.screen, floats=[self.completion_float])
        keys = KeyBindings()
        for seq, fn in [('c-s',self.save), ('c-f',self.search), ('f5',self.check),
                        ('f6',lambda:self.start(True)), ('f7',lambda:self.start(False)),
                        ('f3',self.toggle_focused_group), ('f4',lambda:self.set_groups_closed(True)),
                        ('f8',lambda:self.set_groups_closed(False)),
                        ('f9',self.font_settings),
                        ('c-q',self.quit), ('c-r',self.discard), ('c-c',self.stop)]:
            keys.add(seq)(lambda event, f=fn:f() if self.modal is None else None)
        nav_focus=Condition(lambda:self.app.layout.current_control in [b.control for _,b in self.nav])
        for direction, key_name in [(-1,'up'),(1,'down')]:
            @keys.add(key_name,filter=nav_focus)
            def move_sidebar(event, step=direction):
                index=next(i for i,(_,b) in enumerate(self.nav) if event.app.layout.has_focus(b))
                event.app.layout.focus(self.nav[(index+step)%len(self.nav)][1])
        tab_focus=Condition(lambda:self.app.layout.current_control in [b.control for _,b in self.tabs])
        for direction, key_name in [(-1,'left'),(1,'right')]:
            @keys.add(key_name,filter=tab_focus)
            def move_tab(event, step=direction):
                index=next(i for i,(_,b) in enumerate(self.tabs) if event.app.layout.has_focus(b))
                event.app.layout.focus(self.tabs[(index+step)%len(self.tabs)][1])
        @keys.add('tab')
        def next_field(event):
            self.follow_cursor()
            if event.current_buffer.complete_state:event.current_buffer.complete_next()
            else:event.app.layout.focus_next()
        @keys.add('s-tab')
        def previous_field(event):
            self.follow_cursor();event.app.layout.focus_previous()
        form_page=Condition(lambda:self.modal is None and self.page_pane is not None)
        @keys.add('pageup',filter=form_page)
        def previous_page(event):self.page_pane.page(-1)
        @keys.add('pagedown',filter=form_page)
        def next_page(event):self.page_pane.page(1)
        @keys.add('c-space')
        def complete_path(event):
            if event.current_buffer.completer:event.current_buffer.start_completion(select_first=False)
        @keys.add('escape',is_global=True,eager=True)
        def escape(event):
            closer=getattr(self.app,'_pyquakeloc_edit_menu_close',None)
            if closer:closer();return
            if self.checking:return
            if self.modal is not None:self.close_dialog()
            else:self.focus_navigation()
        self.app = Application(layout=Layout(self.root), key_bindings=keys, style=STYLE,
                               full_screen=True, mouse_support=True, input=input, output=output,
                               color_depth=terminal_color_depth(),
                               min_redraw_interval=.05, refresh_interval=.2, terminal_size_polling_interval=.2)
        self.resize_refresh=install_resize_refresh(self.app,keys)
        self.app.before_render += self.recover_navigation_focus
        self.build_page()
        self.focus_navigation()
        if isinstance(session.get('page'),str) and session['page'] in dict(PAGES):self.navigate(session['page'])

    def font_settings(self):
        if terminal_font.is_ssh():
            self.dialog('Font size - SSH client', Label(
                'Your SSH client draws the text and controls its font size.\n'
                'In FinalShell, open terminal font settings and select size 20 or 22.\n'
                'A remote application cannot reliably change the client font.\n'
                'Your project settings and running workflow are unchanged.'),
                [Button('Close',self.close_dialog)])
            return
        radio=RadioList(terminal_font.SCALES, default=terminal_font.saved_scale())
        body=HSplit([Label('Local GNOME terminal scale (relative to its normal font).'),radio,
                     Label('Save sets the default for future desktop launches.\n'
                           'Open new window applies it without closing this window.')])
        def selected():return radio.values[radio._selected_index][0]
        def save():
            try:terminal_font.save_scale(selected())
            except (OSError,ValueError) as exc:self.error(exc);return
            self.close_dialog();self.notice='Font preference saved for the next local desktop launch.';self.invalidate()
        def open_window():
            try:
                if self.worker or self.checking:raise ValueError('Finish or stop the current task before opening another window.')
                if self.modified():raise ValueError('Save the project changes first. The current window and edits are preserved.')
                scale=selected();terminal_font.save_scale(scale)
            except (OSError,ValueError,TypeError) as exc:self.error(exc);return
            first,last=self.run_range()
            session={'first':first,'last':last,'python':self.python.text,
                     'resume':self.resume.checked,'page':self.page}
            self.close_dialog();self.notice='Opening a resized desktop window...';self.invalidate()
            self.app.create_background_task(self.open_font_window(scale,session))
        buttons=[Button('Save default',save,width=16)]
        if terminal_font.can_open_window():buttons.append(Button('Open new window',open_window,width=20))
        else:body=HSplit([body,Label('For this terminal, use its own font settings to change the current text.')])
        buttons.append(Button('Cancel',self.close_dialog));self.dialog('Font / local window scale',body,buttons)

    async def open_font_window(self,scale,session):
        try:
            await terminal_font.open_window(self.package,self.state.bundle.path,scale,session)
            self.notice='Resized window requested. This window remains open.'
        except (OSError,ValueError,RuntimeError) as exc:self.error(exc)
        self.invalidate()

    def terminal_columns(self):
        output = self.app.output if hasattr(self, 'app') else self.initial_output
        return output.get_size().columns if output is not None else 80

    def select_page(self):
        current = 'advanced' if self.page in ADVANCED_PAGES else self.page
        self.dropdown(self.page_menu, TABS, current,
                      lambda page: self.navigate(self.advanced_page if page == 'advanced' else page), width=25)

    def select_advanced_section(self):
        items = [(key, title) for key, title in PAGES if key in ADVANCED_PAGES]
        self.dropdown(self.advanced_menu, items, self.page, self.navigate, width=30)

    def recover_navigation_focus(self, app):
        focused = app.layout.current_control
        cols = self.terminal_columns()
        if ((cols < 57 and any(button.control is focused for _, button in self.tabs))
                or (cols >= 57 and focused is self.page_menu.control)
                or (cols < 96 and any(button.control is focused for _, button in self.nav))
                or (cols >= 96 and focused is self.advanced_menu.control)):
            self.focus_navigation()

    def shortcut_hints(self):
        if self.terminal_columns() >= 112:
            return self.help
        if self.terminal_columns() < 66:
            return 'F6 preview · F7 run · Esc pages' if self.page == 'run' else 'Ctrl+S save · F3 fold · Esc pages'
        if self.page == 'run':
            return 'Tab move · F6 preview · F7 run · Esc navigation'
        return 'Tab move · Ctrl+S save · F3 fold · Esc navigation'

    def focus_navigation(self):
        cols = self.terminal_columns()
        if self.page in ADVANCED_PAGES and cols < 96:
            self.app.layout.focus(self.advanced_menu)
        elif cols < 57:
            self.app.layout.focus(self.page_menu)
        else:
            target=self.page if self.page in dict(TABS) else 'advanced' if self.page in ADVANCED_PAGES else 'basic'
            self.app.layout.focus(dict(self.tabs)[target])

    def header(self):
        path=Path(self.python.text.strip())
        environment=path.parent.parent.name if path.parent.name=='bin' else path.parent.name
        badge='Unsaved changes' if self.modified() else 'Settings loaded'
        return [('class:header','PyQuakeLoc 1.0   '),
                ('class:project-name',str(self.state.basic['project']['name'])),
                ('class:hint',f'   ·   {environment}   ·   {badge}')]

    def project_menu(self):
        if self.worker:return
        paths=TextArea(text=f'Settings: {self.state.bundle.path}\nPackage: {self.package}',
                       read_only=True,scrollbar=False,height=3,wrap_lines=True,focus_on_click=True)
        def open_settings():
            self.close_dialog()
            self.open_project()
        self.dialog('Project',paths,[Button('Open settings',open_settings),Button('Close',self.close_dialog)])

    def environment_menu(self):
        if self.worker:return
        editor=TextArea(text=self.python.text,multiline=False,height=1,focus_on_click=True)

        def show():
            def apply():
                interpreter=Path(editor.text.strip()).expanduser()
                if not interpreter.is_file() or not os.access(interpreter,os.X_OK):
                    self.notice='Select an executable Python interpreter.'
                    self.invalidate()
                    return
                self.python.text=str(interpreter)
                self.close_dialog()
            def setup():
                self.close_dialog()
                self.open_environment()
            body=HSplit([Label('Python interpreter'),VSplit([editor,Button('Browse',browse,width=10)],padding=1)])
            self.dialog('Environment',body,[Button('Apply',apply),Button('Manage environment',setup),
                                            Button('Close',self.close_dialog)])
            self.app.layout.focus(editor)

        def browse():
            initial=initial_path(editor.text,self.state.bundle.path.parent)
            self.close_dialog()
            self.modal_focus=self.app.layout.current_control
            def selected(value):
                editor.text=str(value)
                self.close_dialog()
                show()
            def cancel():
                self.close_dialog()
                show()
            self.path_picker=FilePicker(initial,selected,cancel,title='Choose Python interpreter')
            self.modal=self.path_picker.container
            self.root.floats.append(Float(content=self.modal))
            self.app.layout.focus(self.path_picker.address)
            self.invalidate()

        show()

    def invalidate(self):self.app.invalidate()

    def follow_cursor(self):
        if self.page_pane is not None:self.page_pane.follow_cursor()

    def modified(self):
        return bool(self.state.dirty() or any(get()!=initial for _,_,_,get,initial in self.bindings)
                    or self.batch_version.text!=self.version_initial
                    or any(field.text != self.state.basic['versions']['outputs'][stage]
                           for stage,field in self.stage_output_fields.items()) or self.model_pending())

    def model_pending(self):
        if not self.model_widgets:return False
        return self.read_model(validate=False) != self.state.model_entry()[1][1]

    def error(self, exc):
        self.dialog('Cannot complete action', Label(str(exc)), [Button('Back',self.close_dialog)])

    def dialog(self, title, body, buttons):
        closer=getattr(self.app,'_pyquakeloc_edit_menu_close',None)
        if closer:closer()
        if self.modal:self.close_dialog()
        self.modal_focus = self.app.layout.current_control
        self.dialog_buttons=buttons
        if not buttons:
            body=Window(FormattedTextControl(body.text,focusable=True),wrap_lines=True,height=3)
        self.modal = Dialog(title=title, body=body, buttons=buttons, width=D(preferred=88,max=100),
                            with_background=True)
        self.root.floats.append(Float(content=self.modal))
        self.app.layout.focus(self.modal); self.invalidate()

    def dropdown(self,anchor,items,current,select,*,width,descriptions=None,refresh=None):
        if self.worker or self.checking or not items:return
        if self.modal:self.close_dialog()
        self.modal_focus=anchor.control

        def accept(value):
            self.close_dialog()
            select(value)
            self.invalidate()

        menu=DropdownList(items,current,accept)
        visible_rows=min(len(items),max(3,min(10,self.app.output.get_size().rows//2-4)))
        menu.window.height=D.exact(visible_rows)
        controls=[menu]
        if descriptions:
            def note():
                description=' '.join((descriptions(menu.highlighted) or '').split())
                return textwrap.shorten(description,width=170,placeholder='…')
            details=Label(note,style='class:hint',wrap_lines=True)
            details.window.height=D(min=1,max=4)
            controls.append(details)
        if refresh:
            controls.append(VSplit([action_button('Refresh list',refresh),
                                    action_button('Close',self.close_dialog)],padding=1))
        popup=Box(Frame(HSplit(controls,width=D(weight=1),style='class:dropdown'),width=D(weight=1)),padding=0,modal=True)
        self.modal=popup
        self.root.floats.append(Float(content=popup,xcursor=True,ycursor=True,
                                     attach_to_window=anchor.window,
                                     width=lambda:min(self.app.output.get_size().columns,max(width,60) if descriptions else width),
                                     z_index=20))
        self.app.layout.focus(menu)
        self.invalidate()

    def close_dialog(self):
        self.root.floats[:]=[self.completion_float]; self.modal=None; self.path_picker=None
        try:self.app.layout.focus(self.modal_focus)
        except (ValueError,AttributeError):self.focus_navigation()
        self.invalidate()

    def title(self, title):return Label(title, style='class:section')

    def group_closed(self, group):
        return group in self.collapsed or (self.group_defaults.get(group,False) and group not in self.expanded)

    def section(self, group, title, content, *, default_closed=False, paths=()):
        self.group_defaults[group]=default_closed
        if self.focus_target and self.focus_target in paths:
            self.collapsed.discard(group);self.expanded.add(group)
        header=FoldHeader('',lambda:self.toggle_group(group))
        self.group_headers[group]=header;self.group_titles[group]=title
        body=Box(HSplit(content or [Label('No settings.')],width=D(weight=1)),
                 padding=0,padding_left=2,padding_right=1,padding_top=1,
                 width=D(weight=1),style='class:parameter-panel')
        section=HSplit([Window(height=1),header,ConditionalContainer(
            body,filter=Condition(lambda:not self.group_closed(group)))],width=D(weight=1))
        self.group_sections[group]=section
        header.text=('  ▸ ' if self.group_closed(group) else '  ▾ ')+title
        return section

    def update_group_headers(self):
        for group,header in self.group_headers.items():
            header.text=('  ▸ ' if self.group_closed(group) else '  ▾ ')+self.group_titles[group]
        self.follow_cursor();self.invalidate()

    def toggle_focused_group(self):
        for group,section in self.group_sections.items():
            if self.app.layout.has_focus(section):self.toggle_group(group);return
        self.notice='Focus a parameter group, then press F3 or click its heading.';self.invalidate()

    def set_groups_closed(self, closed):
        if self.worker or self.checking or not self.group_headers:return
        self.focus_navigation()
        for group in self.group_headers:
            if closed:self.collapsed.add(group);self.expanded.discard(group)
            else:self.collapsed.discard(group);self.expanded.add(group)
        self.update_group_headers()

    def form_field(self, document, path, value, *, inline=False, choices=None):
        try:
            loaded=lookup(self.state.bundle.basic if document=='basic' else self.state.bundle.advanced,path)
        except (TypeError,KeyError):
            loaded=value
        if isinstance(value,bool):
            widget=Checkbox('Enabled',checked=value); control=widget; get=lambda:widget.checked
        elif choices is not None or path in OPTIONS:
            values=choices if choices is not None else OPTIONS[path]
            widget=Choice(self,values,value,width=20 if choices is not None else 12 if inline else 25,
                          display=lambda v:option_label(path,v))
            control=widget.button;get=lambda:widget.value
        else:
            multiline=isinstance(value,str) and '\n' in value
            pathlike=path_kind(path) is not None
            widget=TextArea(text=compact(value).rstrip() if multiline else compact(value),
                            multiline=multiline,height=10 if multiline else 1,
                            scrollbar=multiline,wrap_lines=multiline,focus_on_click=True,
                            completer=PathCompleter(expanduser=True) if pathlike else None,
                            complete_while_typing=False)
            control=widget;get=lambda:widget.text
            widget.window.char=' '
            loaded_text=compact(loaded).rstrip() if multiline else compact(loaded)
            def input_style():
                focused=self.app.layout.has_focus(widget)
                if widget.text!=loaded_text:
                    return 'class:input-edited-active' if focused else 'class:input-edited'
                return 'class:input-active' if focused else 'class:input-value'
            widget.window.style=input_style
            widget.buffer.on_text_changed+=lambda _:(self.follow_cursor(),self.invalidate())
            widget.buffer.on_cursor_position_changed+=lambda _:self.follow_cursor()
        self.controls[(document,path)]=widget
        initial=get();self.bindings.append((document,path,value,get,initial))
        if self.focus_target==(document,path):self.focus_widget=control
        info=self.help_button(path)
        if inline:
            return VSplit([control,info],padding=1,width=D(weight=1))

        original=loaded_text if isinstance(widget,TextArea) else loaded
        def reset():
            if isinstance(widget,TextArea):
                widget.text=original
            elif isinstance(widget,Choice):
                widget.value=original
                widget.button.text=widget.display(original)
            else:
                widget.checked=original
            self.app.layout.focus(control)
            self.invalidate()
        field_actions=VSplit([ConditionalContainer(action_button('Reset',reset),
                                filter=Condition(lambda:get()!=original)),info],padding=1)
        label_widget=Label(label(path),width=self.field_label_width)
        if path in ('methods.pretrained','bootstrap.iteration_timeout_s'):
            if path=='methods.pretrained':
                browse=action_button('Select ▾',lambda:self.choose_weights(widget,browse))
            else:
                browse=action_button('Select ▾',lambda:self.choose_timeout(widget,browse))
            editor=VSplit([widget,browse],padding=0)
        elif isinstance(widget,TextArea) and path_kind(path):
            browse=action_button('Browse',lambda:self.choose_path(document,path,widget))
            editor=VSplit([widget,browse],padding=1)
        elif isinstance(value,str) and '\n' in value:
            return HSplit([VSplit([Label(label(path)),field_actions]),control,Window(height=1)],width=D(weight=1))
        else:
            editor=control if isinstance(widget,TextArea) else VSplit([control,Window(width=D(weight=1))])
        return HSplit([VSplit([label_widget,editor,field_actions],padding=1),Window(height=1)],width=D(weight=1))

    def choose_weights(self,widget,anchor):
        picker=self.controls.get(('basic','methods.picker'))
        model=picker.value if picker else self.state.basic['methods']['picker']
        choices=weight_choices(model,self.weight_catalogs.get(model))

        def select(value):
            widget.text=value

        def refresh():
            self.close_dialog()
            self.checking=True
            self.dialog('SeisBench weight catalog',Label(f'Loading weights for {model}…'),[])

            async def load():
                try:
                    with ThreadPoolExecutor(max_workers=1,thread_name_prefix='pyquakeloc-weights') as pool:
                        self.weight_catalogs[model]=await asyncio.get_running_loop().run_in_executor(
                            pool,fetch_catalog,model)
                except (RuntimeError,ValueError,OSError) as exc:
                    self.notice=str(exc)
                finally:
                    self.checking=False
                    self.close_dialog()
                self.choose_weights(widget,anchor)

            self.app.create_background_task(load())

        self.dropdown(anchor,[(name,name) for name in choices],widget.text,select,
                      width=32,descriptions=choices.get,refresh=refresh)

    def choose_timeout(self,widget,anchor):
        values=list(dict.fromkeys([widget.text,'600','3600','86400','Inf']))
        def select(value):
            widget.text=value
        self.dropdown(anchor,[(value,value) for value in values],widget.text,select,width=23)

    def choose_path(self,document,path,widget):
        if self.worker:return
        results=path=='project.output_dir'
        base=self.state.bundle.path.parent if document=='basic' or self.state.bundle.advanced_path is None else self.state.bundle.advanced_path.parent
        if results:
            base=self.package
        initial=initial_path(widget.text,base)
        if path=='runtime.python' and '/' not in widget.text:
            import shutil
            initial=Path(shutil.which(widget.text) or sys.executable)
        if self.modal:self.close_dialog()
        self.modal_focus=self.app.layout.current_control
        def selected(value):
            widget.text=str(value) if results else os.path.relpath(value,base)
            self.close_dialog();self.app.layout.focus(widget)
            self.notice='Use Save settings to keep this location.' if results else 'Path selected. Save applies the change; no files were moved.'
            self.invalidate()
        if path_kind(path)=='directory':
            title='Choose output parent folder' if results else ('Waveform root — contains YYYYMMDD folders' if path=='inputs.waveform_dir' else 'Choose folder — '+label(path))
            chooser=FolderPicker(initial,selected,self.close_dialog,title=title,require_empty=False,
                                 require_existing=not output_path(path),allow_symlinks=True)
        else:
            chooser=FilePicker(initial,selected,self.close_dialog,title='Choose file — '+label(path),save=output_path(path))
        self.path_picker=chooser;self.modal=chooser.container
        self.root.floats.append(Float(content=self.modal));self.app.layout.focus(chooser.address);self.invalidate()

    def help_button(self,path):
        return action_button('?',lambda:self.show_parameter_help(path))

    def show_parameter_help(self,path):
        text=TextArea(text=help_text(path),read_only=True,scrollbar=True,wrap_lines=True,
                      height=D(min=3,preferred=18,max=24))
        self.dialog(label(path),text,[Button('Back',self.close_dialog)])
        self.app.layout.focus(text)

    def field_label_width(self):
        return D(min=14,preferred=18 if self.app.output.get_size().columns<110 else 30,max=30)

    def flush(self):
        edits=[(d,p,get(),v) for d,p,v,get,initial in self.bindings if get()!=initial]
        # Validate the complete candidate before changing stored values.
        model=self.read_model() if self.model_widgets else None
        settings=self.pending_output_versions()
        if self.page in ('basic', 'download'):
            if self.input_source != 'picks':
                edits = [edit for edit in edits if edit[1] != 'inputs.picks_dir']
                edits.extend([('basic', 'inputs.mode', self.input_source, ''),
                              ('basic', 'inputs.picks_dir', ':null', None)])
        self.state.apply(edits)
        stored=self.state.basic['versions']
        stored['outputs']=settings['outputs']
        if 'launcher' in settings:
            stored['launcher']=settings['launcher']
        if model is not None:self.state.model_entry()[1][1]=model
        self.bindings=[];self.model_widgets=None
        self.build_page()

    def guarded(self, fn):
        try:self.flush();fn()
        except (ValueError,OSError,KeyError,TypeError) as exc:self.error(exc)

    def navigate(self, page, target=None):
        if page=='relocate.cross_correlation':page='relocate'
        if self.checking:return
        if self.worker and page not in ('run','results'):
            self.notice='A workflow is active. Stop it before editing settings.';self.invalidate();return
        def move():
            self.page=page
            if page in ADVANCED_PAGES:self.advanced_page=page
            if page=='run' and target and target[1].startswith('versions.'):
                _,section,key=target[1].split('.')
                rows=run_version_rows(self.state.basic,*self.run_range())
                if section=='inputs' and key in editable_run_inputs(rows):
                    self.version_editor_open=True
            self.focus_target=target;self.build_page()
        self.guarded(move)

    def open_environment(self):
        if self.worker:return
        async def launch():
            async with in_terminal():
                process=await asyncio.create_subprocess_exec(sys.executable,'-E','-s',str(self.package/'launcher/bootstrap.py'),'--terminal','--setup',cwd=self.package)
                await process.wait()
            self.sync_interpreter()
        self.app.create_background_task(launch())

    def sync_interpreter(self):
        if self.worker:return
        selected=self.interpreter_selection.refresh(self.python.text.strip())
        if selected!=self.python.text:
            self.python.text=selected
            self.notice='Python interpreter updated to the selected environment.'
            self.invalidate()

    def build_page(self):
        closer=getattr(self.app,'_pyquakeloc_edit_menu_close',None)
        if closer:closer()
        self.bindings=[];self.controls={};self.stage_output_fields={};self.model_widgets=None;self.focus_widget=None
        self.group_headers={};self.group_titles={};self.group_defaults={};self.group_sections={}
        for key,button in self.nav:
            button.text=('> ' if key==self.page else '  ')+dict(PAGES)[key]
            button.window.style=(lambda b=button,k=key:'class:nav-focus' if self.app.layout.has_focus(b) else 'class:nav-active' if k==self.page else 'class:nav-item')
        tab='advanced' if self.page in ADVANCED_PAGES else self.page
        for key,button in self.tabs:
            button.window.style=lambda k=key,b=button:(
                'class:nav-focus' if self.app.layout.has_focus(b) else
                'class:nav-active' if k==tab else 'class:nav-item')
        content=[]
        name=dict(PAGES)[self.page]
        if self.page=='basic':
            content=self.basic_form()
        elif self.page=='model':content=self.model_form()
        elif self.page=='environment':content=[Label('Find, complete or create a Python environment.'),Button('Open environment manager',self.open_environment)]
        elif self.page=='output':content=self.output_location_form()
        elif self.page=='run':
            suggested = suggested_run_range(self.state.basic)
            for index, choice in enumerate((self.first, self.last)):
                if self.suggested_range is None or choice.value == self.suggested_range[index]:
                    self.choose_value(choice, suggested[index])
            self.suggested_range = suggested
            content=self.run_form()
        elif self.page=='review':content=self.review_form()
        elif self.page=='results':content=self.results_form()
        else:
            if self.page=='download':
                content.append(self.data_source_section('download.source'))
            if self.page in ('associate','absolute','relocate'):
                path='velocity_model.stages.'+self.page
                selected=self.state.basic['velocity_model'].get('stages',{}).get(self.page,'shared')
                content.append(self.section('selection.'+self.page,'Velocity model selection',[
                    Label('Choose shared / 0d / 1d. Edit physical values only on the Velocity model page.',style='class:hint'),
                    self.form_field('basic',path,selected)],paths=[('basic',path)]))
            if not self.state.advanced:content.append(Label('No advanced.yaml selected. Basic settings use internal defaults.'))
            else:
                value=copy.deepcopy(lookup(self.state.advanced,self.page))
                groups={}
                for path,val in fields(value,self.page):
                    if path.startswith('magnitude.response_download.'):continue
                    parent=path.rsplit('.',1)[0]
                    groups.setdefault(parent,[]).append((path,val))
                content.append(VSplit([Label(name,style='class:section'),action_button('Search',self.search)],padding=1))
                if self.page=='relocate':
                    native=groups.pop('relocate.hypodd',[])
                    first=[item for item in native if item[0].endswith('.ph2dt')]
                    last=[item for item in native if not item[0].endswith('.ph2dt')]
                    groups={**{k:v for k,v in groups.items() if not k.startswith('relocate.cross_correlation')},
                            'relocate.hypodd.ph2dt':first,
                            **{k:v for k,v in groups.items() if k.startswith('relocate.cross_correlation')},
                            'relocate.hypodd.control':last}
                for group,items in groups.items():
                    engine=group.split('.')[1] if group.startswith('associate.') else None
                    title=('Method and execution' if group=='relocate' else
                           ' / '.join(label(k) for k in group.split('.')[1:]) or name)
                    if group=='relocate.hypodd.ph2dt':title='ph2dt · CT'
                    elif group=='relocate.cross_correlation':title='Cross-correlation · CC'
                    elif group=='relocate.hypodd.control':title='hypoDD · Relocation'
                    if engine in ('pyocto','gamma'):
                        title+= ' [selected]' if engine==self.state.basic['methods']['association'] else ' [inactive]'
                    content.append(self.section(group,title,
                        [self.form_field('advanced',p,v) for p,v in items],
                        default_closed=engine in ('pyocto','gamma') and engine!=self.state.basic['methods']['association'],
                        paths=[('advanced',p) for p,_ in items]))
        self.page_pane=FormScrollPane(HSplit(content or [Label('No settings.')],width=D(weight=1)),
                                      show_scrollbar=True,width=D(weight=1))
        body = Box(self.page_pane,padding=0,padding_left=2,padding_right=3,padding_top=1,
                   width=D(weight=1),style='class:parameter-panel')
        footer = None
        if self.page == 'basic':
            footer = VSplit([Window(width=D(weight=1)),
                             action_button('Check and continue',lambda:self.check(continue_to_run=True),primary=True)])
        elif self.page == 'run':
            footer = HSplit(self.run_progress()) if self.worker else self.run_actions()
        self.body = HSplit([body, Box(footer, padding=0, padding_left=2, padding_right=3)],
                           style='class:parameter-panel') if footer is not None else body
        if self.focus_widget is not None:
            self.app.layout.focus(self.focus_widget)
        else:
            self.focus_navigation()
        self.focus_target=None;self.invalidate()

    @property
    def expanded(self):
        if not hasattr(self,'_expanded'):self._expanded=set()
        return self._expanded

    def toggle_group(self,group):
        if self.checking or group not in self.group_headers:return
        if self.worker and group not in ('run.stages','run.logs'):return
        self.app.layout.focus(self.group_headers[group])
        if self.group_closed(group):self.collapsed.discard(group);self.expanded.add(group)
        else:self.collapsed.add(group);self.expanded.discard(group)
        self.update_group_headers()

    def waveform_mode(self):
        return self.state.basic['inputs']['mode'] if self.input_source == 'picks' else self.input_source

    def select_data_source(self, control):
        def update():
            self.input_source = control.value
            if self.input_source != 'picks':
                self.state.basic['inputs']['mode'] = self.input_source
                self.state.basic['inputs']['picks_dir'] = None
            self.build_page()
        self.guarded(update)

    def source_status(self):
        basic = copy.deepcopy(self.state.basic)
        keys = ('inputs.waveform_dir', 'inputs.picks_dir', 'download.provider',
                'region.start_time', 'region.end_time')
        for key in keys:
            control = self.controls.get(('basic', key))
            if control is not None:
                value = control.text.strip()
                assign(basic, key, None if value in ('', 'null', ':null') else value)
        if self.input_source == 'picks' and not basic['inputs'].get('picks_dir'):
            return 'Choose daily picks.csv files. The workflow will skip picking.'
        if self.input_source != 'picks':
            basic['inputs']['picks_dir'] = None
        basic['inputs']['mode'] = self.waveform_mode()
        key = (tuple(basic['inputs'].items()), tuple(basic['region'].items()), basic['download'].get('provider'))
        if self.coverage_state is None or self.coverage_state[0] != key:
            self.coverage_state = (key, input_coverage(basic, self.state.advanced, self.state.bundle.path.parent))
        return self.coverage_state[1]

    def data_source_section(self,key):
        basic=self.state.basic
        download=list(fields(basic['download'],'download'))
        picker = Choice(self, list(DATA_SOURCES), self.input_source, display=DATA_SOURCES.get)
        picker.on_select = lambda: self.select_data_source(picker)
        paths=[('basic','inputs.waveform_dir'),('basic','inputs.picks_dir'),*[('basic',p) for p,_ in download]]
        return self.section(key,'Data source',[
            VSplit([Label('Data source', width=self.field_label_width), picker.button,
                    Window(width=D(weight=1))],padding=1),
            ConditionalContainer(HSplit([self.form_field('basic',p,v) for p,v in download]),
                                 filter=Condition(lambda:self.waveform_mode()=='fdsn')),
            ConditionalContainer(self.form_field('basic','inputs.picks_dir',basic['inputs'].get('picks_dir')),
                                 filter=Condition(lambda:self.input_source=='picks')),
            ConditionalContainer(self.form_field('basic','inputs.waveform_dir',basic['inputs'].get('waveform_dir')),
                                 filter=Condition(lambda:self.waveform_mode()=='local')),
            Label(self.source_status,style='class:hint'),
        ],paths=paths)

    def basic_form(self):
        basic=self.state.basic
        def group(key,title,items,closed=False):
            paths=[('basic',path) for path,_ in items]
            rows=[self.form_field('basic',path,value) for path,value in items]
            return self.section(key,title,rows,default_closed=closed,paths=paths)

        source=self.data_source_section('basic.data')
        inputs=[(p,v) for p,v in fields(basic['inputs'],'inputs')
                if p not in ('inputs.mode','inputs.waveform_dir','inputs.picks_dir','inputs.response_file','inputs.response_provider')]
        response_file=self.form_field('basic','inputs.response_file',basic['inputs'].get('response_file'))
        response_provider=self.form_field('basic','inputs.response_provider',basic['inputs']['response_provider'])
        response_control=self.controls['basic','inputs.response_file']
        responses=self.section('basic.responses','Instrument responses',[
            response_file,
            ConditionalContainer(response_provider,filter=Condition(
                lambda:response_control.text.strip() in ('','null',':null'))),
        ],default_closed=True,paths=[('basic','inputs.response_file'),('basic','inputs.response_provider')])
        model=[(p,v) for p,v in fields(basic['velocity_model'],'velocity_model') if not p.startswith('velocity_model.stages.')]
        methods = basic['methods']
        from pyquakeloc.picker_models import pretrained_name
        name = model_name(basic, self.state.bundle.path.parent)
        try:
            weights = pretrained_name(methods['picker'], methods['pretrained'])
        except ValueError:
            weights = str(methods.get('pretrained', ''))
        method = 'Existing picks' if self.input_source == 'picks' else f"{methods['picker']} / {weights}"
        engine = 'PyOcto' if methods['association'] == 'pyocto' else 'GaMMA'
        tuning = self.section('basic.methods', 'Methods and velocity model', [
            *[self.form_field('basic',p,v) for p,v in fields(methods,'methods')],
            *[self.form_field('basic',p,v) for p,v in model],
            action_button('Edit velocity model',lambda:self.navigate('model')),
        ],default_closed=True,paths=[('basic',p) for p,_ in [*fields(methods,'methods'),*model]])
        return [source,Label(f'{method} · {engine} · {name}',style='class:hint'),
                group('basic.region','Time and region',list(fields(basic['region'],'region'))),tuning,
                group('basic.inputs','Optional inputs',inputs,True),responses,
                group('basic.project','Project',[(p,v) for p,v in fields(basic['project'],'project') if p!='project.output_dir'],True),
                group('basic.stages','Optional stages',list(fields(basic['stages'],'stages')),True)]

    def output_location_form(self):
        project=self.state.basic['project']
        path='project.output_dir'
        location=OutputLocation(self.package,self.state.bundle.path.parent,project['output_dir'])
        field=TextArea(text=location.initial_text,multiline=False,height=1,focus_on_click=True,
                       completer=PathCompleter(only_directories=True,expanduser=True,
                                               get_paths=lambda:[str(self.package)]),
                       complete_while_typing=False)
        field.window.style=lambda:'class:input-active' if self.app.layout.has_focus(field) else 'class:input-value'
        field.buffer.on_text_changed+=lambda _:self.invalidate()
        self.controls['basic',path]=field
        read=lambda:location.setting(field.text)
        self.bindings.append(('basic',path,project['output_dir'],read,project['output_dir']))
        if self.focus_target==('basic',path):
            self.focus_widget=field

        def folder():
            target=location.folder(field.text)
            return target/project['run_id'] if project.get('run_id') else target

        def preview():
            try:return str(folder())
            except (OSError,ValueError) as exc:return str(exc)

        def warning():
            try:return output_problem(folder())
            except (OSError,ValueError):return ''

        browse=action_button('Browse',lambda:self.choose_path('basic',path,field))
        reset=action_button('Use package default',lambda:setattr(field,'text',''))
        return [Label('Output parent folder',style='class:section'),
                VSplit([field,browse],padding=1),
                Window(height=1),Label('Results will be saved in',style='class:hint'),
                Label(preview),ConditionalContainer(Label(warning,style='class:hint'),filter=Condition(lambda:bool(warning()))),
                VSplit([reset,Window(width=D(weight=1))])]

    def version_form(self,version_controls):
        basic=self.state.basic
        sources=run_version_inputs(self.version_rows)
        editors=editable_run_inputs(self.version_rows)
        self.version_available={key:completed_version_choices(basic,self.state.bundle.path.parent,key)
                                for key in sources}
        rows=[]
        if sources:
            summary=Label(lambda:self.read_summary()[0],dont_extend_width=True)
            label=Label('Use existing',width=15)
            change=None
            if editors:
                def toggle():
                    self.version_editor_open=not self.version_editor_open
                    change.text=' Done ' if self.version_editor_open else ' Change '
                    self.invalidate()
                change=action_button('Done' if self.version_editor_open else 'Change',toggle)
            def input_summary():
                action=[change] if change is not None else []
                spacer=Window(width=D(weight=1))
                if self.terminal_columns()<96:
                    heading=VSplit([label,*action,spacer],padding=1)
                    return HSplit([heading,Box(summary,padding=0,padding_left=2)])
                return VSplit([label,summary,*action,spacer],padding=1)
            rows.append(DynamicContainer(input_summary))
            fields=[]
            for source in editors:
                path=f'versions.inputs.{source}'
                available=self.version_available[source]
                current=named_input_version(basic['versions']['inputs'][source],available)
                field=self.form_field('basic',path,current,inline=True,choices=named_input_choices(current,available))
                fields.append(VSplit([Label(RUN_STAGE_LABELS[source],width=21),field],padding=1))
            if fields:
                rows.append(ConditionalContainer(HSplit(fields),filter=Condition(lambda:self.version_editor_open)))
        rows.append(ConditionalContainer(Label(self.missing_inputs_message,style='class:run-failed'),
                                         filter=Condition(lambda:bool(self.read_summary()[1]))))
        rows.append(VSplit(version_controls,padding=1))
        rows.append(Label(self.write_summary,style='class:hint'))
        stage_outputs,stage_version=self.stage_output_form()
        rows.extend(stage_outputs)
        rows.append(ConditionalContainer(Label(lambda:self.version_summary()[3],style='class:hint'),
                                         filter=Condition(lambda:bool(self.version_summary()[3]))))
        rows.append(Label(lambda:self.version_summary()[2],style='class:hint'))
        rows.append(Window(height=1))
        def toggle_paths():
            self.version_paths_open=not self.version_paths_open
            view.text='Hide paths' if self.version_paths_open else 'View paths'
            self.invalidate()
        view=action_button('Hide paths' if self.version_paths_open else 'View paths',toggle_paths)
        actions=[stage_version,view] if stage_version is not None else [view]
        rows.append(VSplit([*actions,Window(width=D(weight=1))],padding=1))
        paths=[Label('Paths are relative to the run results folder.',style='class:hint')]
        if sources:
            paths.append(VSplit([Label('Read',width=6),Label(lambda:'   ·   '.join(self.version_summary()[0]))],padding=1))
        paths.append(VSplit([Label('Write',width=6),Label(lambda:'   ·   '.join(self.version_summary()[1]))],padding=1))
        rows.append(ConditionalContainer(HSplit(paths),filter=Condition(lambda:self.version_paths_open)))
        return rows

    def pending_output_versions(self):
        settings=copy.deepcopy(self.state.basic['versions'])
        if self.page=='run' and self.version_rows and self.batch_version.text!=self.version_initial:
            apply_run_output(settings,self.version_rows,self.batch_version.text)
        for stage,field in self.stage_output_fields.items():
            if field.text!=self.state.basic['versions']['outputs'][stage]:
                set_stage_output(settings,stage,field.text)
        return settings

    def write_summary(self):
        try:
            settings = self.pending_output_versions()
            text = output_summary(self.version_rows, settings)
            if len(self.version_rows) == 1:
                stage = self.version_rows[0][0]
                text += f"  ·  {stage_output_prefix(stage)}{settings['outputs'][stage]}"
            return text
        except ValueError:
            return ''

    def input_settings(self):
        settings = self.pending_output_versions()
        for source in editable_run_inputs(self.version_rows):
            field = self.controls['basic', f'versions.inputs.{source}']
            settings['inputs'][source] = field.value
        return settings

    def read_summary(self):
        if not self.version_rows:
            return '', []
        try:
            return input_summary(self.version_rows, self.input_settings(), self.version_available)
        except ValueError:
            return '', []

    def missing_inputs_message(self):
        _, missing = self.read_summary()
        return ('Missing ' + ', '.join(missing) +
                '. Run the missing stage first or choose a saved version.') if missing else ''

    def version_summary(self):
        try:
            settings=self.input_settings()
        except ValueError as exc:
            return [],[],str(exc),''
        summary=run_version_summary(self.version_rows,settings,self.version_available)
        message=run_output_message(self.version_rows,settings,self.version_inventory,resume=self.resume.checked)
        return (*summary,message,relative_stage_message(self.version_rows,settings))

    def change_stage_output(self,stage,*,reset=False):
        def change():
            settings=self.state.basic['versions']
            target=stage
            if stage==DIFFERENTIAL_VERSION:
                show_differential_versions(settings)
                target='ct'
            else:
                set_stage_output(settings,stage,None if reset else settings['outputs'][stage])
            if not reset:
                self.focus_target=('basic',f'versions.outputs.{target}')
            self.build_page()
            if not reset:
                self.stage_output_fields.get(target,self.batch_version).select_all()
        self.guarded(change)

    def commit_stage_output(self,stage):
        self.guarded(lambda:self.app.layout.focus(self.stage_output_fields[stage]))
        return True

    def stage_output_form(self):
        settings=self.state.basic['versions']
        rows=[]
        single = self.version_rows[0][0] if len(self.version_rows) == 1 else None
        stages = [stage for stage in stage_version_rows(settings) if stage != single]
        prefix_width=max((len(stage_output_prefix(stage)) for stage in stages),default=0)
        for stage in stages:
            field=TextArea(text=settings['outputs'][stage],multiline=False,height=1,focus_on_click=True,
                           accept_handler=lambda _,s=stage:self.commit_stage_output(s))
            field.window.style=lambda w=field:'class:input-active' if self.app.layout.has_focus(w) else 'class:input-value'
            field.buffer.on_text_changed+=lambda _:self.invalidate()
            self.stage_output_fields[stage]=field
            if self.focus_target==('basic',f'versions.outputs.{stage}'):
                self.focus_widget=field

            def choose(anchor,s=stage,w=field):
                names=saved_output_names(self.state.basic['versions'],self.version_inventory,[s])
                def select(name):
                    w.text=name
                    self.commit_stage_output(s)
                self.dropdown(anchor,[(name,name) for name in names],w.text,select,width=24)

            arrow=action_button('▾',lambda:None)
            arrow.handler=lambda b=arrow,callback=choose:callback(b)
            reset=action_button('Use v1' if stage in DIFFERENTIAL_STAGES else 'Use default',
                                lambda s=stage:self.change_stage_output(s,reset=True))
            name=Label(RUN_STAGE_LABELS[stage],width=21)
            prefix=stage_output_prefix(stage)
            controls=[Box(field,width=D(min=5,preferred=8,max=14)),arrow,reset]
            if prefix:
                controls.insert(0,Label(prefix,width=prefix_width))
            minimum_width=21+prefix_width+5+arrow.window.width.min+reset.window.width.min+len(controls)+6
            def stage_row(title=name,editor=controls,minimum=minimum_width):
                if self.app.output.get_size().columns<minimum:
                    return HSplit([title,VSplit(editor,padding=1)])
                return VSplit([title,*editor],padding=1)
            rows.append(DynamicContainer(stage_row))

        choices=[(stage,stage_version_label(stage))
                 for stage in stage_version_choices(settings,self.version_scope_rows) if stage != single]
        add=None
        if choices:
            add=action_button('Set stage version',
                              lambda:self.dropdown(add,choices,None,self.change_stage_output,width=36))
        return rows,add

    def model_form(self):
        try:path,(_,model,_)=self.state.model_entry()
        except (ValueError,OSError,KeyError,TypeError) as exc:return [Label(str(exc)),Label('Choose the model file in Basic settings.')]
        widgets={};self.model_widgets=widgets
        def entry(key,value):
            t=TextArea(text=str(value),multiline=False,height=1,focus_on_click=True)
            t.window.style=lambda w=t:'class:input-active' if self.app.layout.has_focus(w) else 'class:input-value'
            t.buffer.on_text_changed+=lambda _:(self.follow_cursor(),self.invalidate())
            t.buffer.on_cursor_position_changed+=lambda _:self.follow_cursor()
            widgets[key]=t
            path='model.id' if key=='id' else 'model.s_wave.'+('offset_s' if key=='offset' else key) if key in ('scale','offset') else 'model.'+key
            return VSplit([t,self.help_button(path)],padding=1)
        mode=Choice(self,['velocity_nodes','affine_p_travel_time'],model['s_wave']['representation'],width=30)
        widgets['mode']=mode
        kind=Choice(self,['1d','0d'],model['model'].get('type','1d'),width=12);widgets['type']=kind
        uniform=model.get('homogeneous',{'vp_km_s':6.,'vs_km_s':3.5})
        result=[Label(str(path),style='class:hint'),
                Label('Define 0D and 1D here; each stage chooses its model on its own page.',style='class:hint'),
                self.section('model.type','Shared default model',[VSplit([kind.button,self.help_button('model.type')],padding=1)]),
                self.section('model.homogeneous','0D / fixed velocities',[
                    Label('Vp (km/s)'),entry('homogeneous.vp_km_s',uniform['vp_km_s']),
                    Label('Vs (km/s)'),entry('homogeneous.vs_km_s',uniform['vs_km_s'])]),
                Label('Mean sea level | positive down | depth: km | velocities: km/s',style='class:hint'),
                self.section('model.identity','Model identity',[entry('id',model['model']['id'])]),
                self.section('model.s_wave','S-wave representation',[VSplit([mode.button,self.help_button('model.s_wave.representation')],padding=1),
                Label('Vs columns apply to velocity_nodes. Scale / offset apply only to affine mode.',style='class:hint'),
                VSplit([HSplit([Label('Scale (dimensionless)'),entry('scale',model['s_wave'].get('scale',''))]),
                        HSplit([Label('Offset (s)'),entry('offset',model['s_wave'].get('offset_s',''))])],padding=2)])]
        nodes=[VSplit([VSplit([Label(title),self.help_button('model.nodes.'+key)],padding=1)
                       for title,key in [('Depth (km)','depth_km'),('Vp (km/s)','vp_km_s'),('Vs (km/s)','vs_km_s')]]+[Label(' ',width=8)],padding=2)]
        widgets['nodes']=[]
        for index,node in enumerate(model['p_velocity_nodes']):
            row=[]
            for key in ['depth_km','vp_km_s','vs_km_s']:
                t=TextArea(text=str(node.get(key,'')),multiline=False,height=1,focus_on_click=True)
                t.window.style=lambda w=t:'class:input-active' if self.app.layout.has_focus(w) else 'class:input-value'
                t.buffer.on_text_changed+=lambda _:(self.follow_cursor(),self.invalidate())
                t.buffer.on_cursor_position_changed+=lambda _:self.follow_cursor();row.append(t)
            widgets['nodes'].append(row)
            nodes.append(VSplit([*row,Button('Delete',lambda i=index:self.delete_node(i),width=8)],padding=2))
        nodes.append(Button('Add node',self.add_node,width=15))
        result.append(self.section('model.nodes','Velocity nodes',nodes))
        grid=[Label('Travel-time table grid; separate from association search cells.',style='class:hint')]
        for key,value in model['grid'].items():grid.extend([Label(label(key)),entry('grid.'+key,value)])
        result.append(self.section('model.grid','Travel-time table coverage',grid))
        result.append(Label('Node depths must increase from 0. Blank values must be filled before saving.',style='class:hint'))
        return result

    def read_model(self, validate=True, skip=None):
        import math
        model=copy.deepcopy(self.state.model_entry()[1][1]);w=self.model_widgets
        if not w:return model
        model['model']['id']=w['id'].text
        model['model']['type']=w['type'].value
        model['homogeneous']={}
        for key in ('vp_km_s','vs_km_s'):
            value=w['homogeneous.'+key].text
            try:value=float(value)
            except ValueError:
                if validate:raise ValueError('0D '+key+': enter a number')
            model['homogeneous'][key]=value
        model['s_wave']['representation']=w['mode'].value
        for key,name in [('scale','scale'),('offset_s','offset')]:
            text=w[name].text.strip()
            if text:
                try:model['s_wave'][key]=float(text)
                except ValueError:
                    if validate:raise ValueError(f'{name}: enter a number.')
                    model['s_wave'][key]=text
        model['p_velocity_nodes']=[]
        for index,row in enumerate(w['nodes']):
            if index==skip:continue
            node={}
            for key,t in zip(['depth_km','vp_km_s','vs_km_s'],row):
                if key=='vs_km_s' and not t.text.strip():continue
                try:node[key]=float(t.text)
                except ValueError:
                    if validate:raise ValueError(f'Node {index+1} / {key}: enter a number.')
                    node[key]=t.text
            model['p_velocity_nodes'].append(node)
        for key in model['grid']:
            text=w['grid.'+key].text
            try:model['grid'][key]=float(text)
            except ValueError:
                if validate:raise ValueError(f'{key}: enter a number.')
                model['grid'][key]=text
        if validate:validate_model(model)
        return model

    def add_node(self):
        def add():
            self.state.model_entry()[1][1]['p_velocity_nodes'].append({'depth_km':'','vp_km_s':'','vs_km_s':''})
            self.build_page()
        self.guarded(add)
        if self.model_widgets and self.model_widgets['nodes']:self.app.layout.focus(self.model_widgets['nodes'][-1][0])

    def delete_node(self,index):
        try:
            model=self.read_model(skip=index)
            self.state.model_entry()[1][1]=model;self.model_widgets=None;self.build_page()
        except (ValueError,KeyError,TypeError) as exc:self.error(exc)

    def save(self):
        if self.worker or self.checking:return
        def save():
            self.state.save();self.notice='Saved. YAML comments retained.';self.build_page()
        self.guarded(save)

    def review_form(self):
        result=[self.title('Configuration checks')]
        for issue in self.issues:
            result.append(Label(f'[{issue["level"]}] {issue["message"]}'))
            if issue.get('path'):
                result.append(Button('Edit '+label(issue['path']),lambda i=issue:self.jump(i['document'],i['path']),width=36))
        if not self.issues:result.append(Label('Use Check / F5 to inspect the current configuration and inputs.'))
        result.extend([Window(height=1),self.title('Unsaved changes')])
        for doc,path,before,after in changes(self.state.bundle,self.state.basic,self.state.advanced):
            result.append(Label(label(path)+': '+change_summary(before,after)))
            result.append(VSplit([
                Button('Edit '+label(path),lambda d=doc,p=path:self.jump(d,p),width=36),
                Button('Details',lambda p=path,a=before,b=after:self.change_details(p,a,b),width=12),
            ],padding=2))
        for path,(before,model,_) in self.state.models.items():
            if before!=model:result.append(Label(f'Velocity model modified: {path}'))
        if self.state.dirty()==0:result.append(Label('No unsaved changes.'))
        result.append(Button('Discard unsaved edits',self.discard,width=30))
        result.append(Button('Open another project',self.open_project,width=30))
        return result

    def change_details(self,path,before,after):
        text=TextArea(text=f'Configuration key: {path}\n\nPrevious value:\n{before}\n\nCurrent value:\n{after}',
                      read_only=True,scrollbar=True,wrap_lines=True,height=D(min=3,preferred=18,max=24))
        self.dialog('Change details',text,[Button('Back',self.close_dialog)]);self.app.layout.focus(text)

    def jump(self,document,path):
        if document=='basic':
            page='download' if path.startswith('download.') else path.rsplit('.',1)[-1] if path.startswith('velocity_model.stages.') else 'run' if path.startswith('versions.') else 'output' if path=='project.output_dir' else 'basic'
        elif document=='model':page='model'
        elif path.startswith('relocate.cross_correlation.'):page='relocate'
        else:page=path.split('.')[0]
        self.navigate(page,(document,path))

    def search(self):
        if self.worker:return
        query=TextArea(multiline=False,height=1,focus_on_click=True)
        def find():
            text=query.text.strip().lower()
            self.close_dialog()
            if not text:return
            candidates=[(d,p) for d,m in [('basic',self.state.basic),('advanced',self.state.advanced)]
                        for p,_ in fields(m)
                        if not p.startswith('magnitude.response_download.')
                        and (p!='inputs.response_provider' or not self.state.basic['inputs'].get('response_file'))
                        and (text in p.lower() or text in label(p).lower())]
            if not candidates:self.notice='No matching parameter.';self.invalidate();return
            radio=RadioList([(i,label(p)+' | '+p) for i,(_,p) in enumerate(candidates)])
            def choose():
                d,p=candidates[radio.current_value];self.close_dialog();self.jump(d,p)
            self.dialog('Search results',Box(radio,height=D(max=18)),[Button('Go to field',choose),Button('Cancel',self.close_dialog)])
        def open_search():
            self.dialog('Search names or full YAML keys',query,[Button('Find',find),Button('Cancel',self.close_dialog)])
        self.guarded(open_search)

    async def check_async(self):
        # Own and close the worker explicitly; avoid retaining a default executor
        # across the application's event-loop teardown.
        with ThreadPoolExecutor(max_workers=1,thread_name_prefix='pyquakeloc-check') as pool:
            return await asyncio.get_running_loop().run_in_executor(pool,self.state.check)

    def check(self, *, continue_to_run=False):
        if self.worker:return
        def checked():
            if self.input_source == 'picks' and not self.state.basic['inputs'].get('picks_dir'):
                self.jump('basic','inputs.picks_dir')
                self.notice = 'Choose a folder containing the existing daily picks.csv files.'
                self.invalidate()
                return
            self.checking=True;self.check_started=time.monotonic()
            self.dialog('Check configuration',Label(lambda:f'Checking settings and inputs... | {int(time.monotonic()-self.check_started)}s'),[])
            async def task():
                try:self.issues=await self.check_async()
                except Exception as exc:self.checking=False;self.close_dialog();self.error(exc);return
                self.checking=False;self.close_dialog()
                errors = [issue for issue in self.issues if issue['level'] == 'error']
                if continue_to_run and not errors:
                    self.navigate('run')
                elif continue_to_run and errors[0].get('path'):
                    self.jump(errors[0].get('document'), errors[0]['path'])
                else:
                    self.navigate('review')
                self.notice = errors[0]['message'] if errors and continue_to_run else (
                    f'Check complete: {len(errors)} error(s).')
            self.app.create_background_task(task())
        self.guarded(checked)

    def discard(self):
        if self.worker or self.checking:return
        def yes():
            self.close_dialog();self.state=TerminalState(self.state.bundle.path)
            self.input_source = data_source(self.state.basic)
            self.coverage_state = None
            self.version_initial=self.batch_version.text=''
            self.bindings=[];self.model_widgets=None;self.issues=[];self.build_page()
        self.dialog('Discard edits?',Label('Reload files from disk and discard all unsaved settings and model edits?'),
                    [Button('Keep editing',self.close_dialog),Button('Discard',yes)])

    def open_project(self):
        if self.modified():self.error('Save or discard unsaved edits before opening another project.');return
        path=TextArea(text=str(self.state.bundle.path),multiline=False,height=1,focus_on_click=True,
                      completer=PathCompleter(expanduser=True),complete_while_typing=False)
        def open_it():
            try:state=TerminalState(Path(path.text).expanduser())
            except (ValueError,OSError) as exc:self.error(exc);return
            self.close_dialog();self.state=state;self.version_initial=self.batch_version.text='';self.version_editor_open=False;self.version_paths_open=False;self.page='basic'
            self.input_source = data_source(self.state.basic)
            self.coverage_state = None
            self.choose_value(self.run_task, 'custom')
            self.suggested_range = None
            self.build_page()
        self.dialog('Open basic.yaml',path,[Button('Open',open_it),Button('Cancel',self.close_dialog)])

    def results_form(self):
        try:r=result_summary(self.state.bundle,self.state.basic)
        except (ValueError,OSError,KeyError) as exc:return [Label(str(exc))]
        rows=[Label('Status: '+r['status']),Label('Folder: '+r['run_folder'])]
        rows.extend(Label(f"{x['stage']}: {x['events']} {x.get('count_kind','events')} / {x.get('total_events',x['events'])} total\n{x['path']}") for x in r['catalogs'])
        if not r['catalogs']:rows.append(Label('No exported catalogs. Preview does not compute events.'))
        rows.append(Button('Refresh',lambda:self.navigate('results'),width=15))
        return rows

    def elapsed_text(self):
        end=time.monotonic() if self.worker else getattr(self,'execution_ended',self.execution_started)
        minutes,seconds=divmod(max(0,int(end-self.execution_started)),60)
        return f'{minutes}:{seconds:02d} elapsed'

    def progress_bar(self):
        width=max(1,self.app.output.get_size().columns-8)
        if self.progress_ratio is None:
            size=max(1,width//6)
            position=int(time.monotonic()*8)%max(1,2*(width-size))
            offset=min(position,2*(width-size)-position)
            return [('class:progress-track',' '*offset),('class:progress-done',' '*size),
                    ('class:progress-track',' '*(width-offset-size))]
        done=round(width*self.progress_ratio)
        return [('class:progress-done',' '*done),('class:progress-track',' '*(width-done))]

    @staticmethod
    def choose_value(choice,value):
        choice.value=value
        choice.button.text=choice.display(value)

    def run_range(self):
        if self.run_task.value != 'custom':
            return task_range(self.run_task.value)
        return selected_run_range(self.state.basic,self.first.value,self.last.value,
                                  self.relative_mode.value,self.relative_first.value,self.relative_last.value)

    def relative_range_controls(self):
        steps=relative_step_options(self.state.basic)
        if len(steps)==1:
            return []
        for choice,default in ((self.relative_first,steps[0]),(self.relative_last,steps[-1])):
            choice.values=steps
            if choice.value not in steps:
                self.choose_value(choice,default)
        summary=relative_range_summary(self.state.basic,self.run_range())
        first,last=self.first.value,self.last.value
        relative='relocate'
        if relative not in (first,last):
            return []
        within=first==last==relative
        rows=[VSplit([Label('Relative steps',width=21),self.relative_mode.button],padding=1)] if within else []
        if not within or self.relative_mode.value=='custom':
            if first==relative:
                rows.append(VSplit([Label('Start at',width=21),self.relative_first.button],padding=1))
            if last==relative:
                rows.append(VSplit([Label('Stop after',width=21),self.relative_last.button],padding=1))
        if not summary or (within and self.relative_mode.value=='full'):
            rows.append(Label(summary or 'Choose the first and last steps in order.',style='class:hint'))
        return rows

    def change_run_range(self,choice):
        if self.page=='run' and not self.worker:
            self.guarded(lambda:self.app.layout.focus(choice.button))

    def commit_output_version(self):
        if not self.worker and not self.checking:
            self.guarded(lambda:self.app.layout.focus(self.batch_version))
        return True

    def choose_run_version(self,anchor):
        scope = [self.version_rows[0][0]] if len(self.version_rows) == 1 else self.version_inventory[0].keys()-set(DIFFERENTIAL_STAGES)
        names=saved_output_names(self.state.basic['versions'],self.version_inventory,scope)
        def select(name):
            self.batch_version.text=name
            self.commit_output_version()
        self.dropdown(anchor,[(name,name) for name in sorted(names)],self.batch_version.text,select,width=24)

    def new_output_version(self):
        try:
            rows,inventory=version_scope(self.state.basic,self.state.bundle.path.parent)
        except OSError as exc:
            self.error(exc)
            return
        scope = self.version_rows if len(self.version_rows) == 1 else rows
        self.batch_version.text=next_run_version(self.state.basic['versions'],scope,
                                                  inventory,self.batch_version.text)
        self.commit_output_version()
        self.batch_version.select_all()

    def run_heading(self,title):
        return VSplit([Label(title,style='class:run-heading',dont_extend_width=True),
                       Window(width=D(weight=1),height=1,char='─',style='class:run-line')],padding=1)

    def stages_form(self):
        def range_controls():
            narrow = self.terminal_columns() < 96
            width = 23 if narrow else 25
            for choice in (self.first, self.last):
                choice.button.columns=width
                choice.button.window.width=D.exact(width)
            first=[Label('From',width=5),self.first.button]
            last=[Label('To',width=5),self.last.button]
            if narrow:
                return HSplit([VSplit(first,padding=1),VSplit(last,padding=1)])
            return VSplit([*first,Window(width=2),*last],padding=1)

        task = self.run_task.value
        note = task_problem(task,self.state.basic) or TASK_HELP[task]
        row = VSplit([Label('Run task',width=12),self.run_task.button,Window(width=D(weight=1))],padding=1)
        result = [row,Label(note,style='class:hint')]
        if task == 'custom':
            result.extend([DynamicContainer(range_controls),*self.relative_range_controls()])
        else:
            result.append(Label(lambda:route_text(*self.run_range()),style='class:section'))
        return result

    def run_actions(self):
        actions=[action_button('Check settings',self.check),
                 action_button('Preview',lambda:self.start(True)),
                 Window(width=D(weight=1)),
                 action_button('Check and run',lambda:self.start(False),primary=True)]
        def controls():
            if self.app.output.get_size().columns<88:
                return HSplit([self.resume,VSplit(actions,padding=1)],padding=1)
            resume=Box(self.resume,padding=0,width=32)
            return VSplit([resume,*actions],padding=1)
        return DynamicContainer(controls)

    def run_progress(self):
        active=self.worker is not None
        heading=self.run_heading('Run progress')
        if not active and not hasattr(self,'execution_started'):
            return [VSplit([heading,Label(lambda:self.progress,style='class:hint',dont_extend_width=True)],padding=2)]
        if active:
            heading=VSplit([heading,action_button('Stop',self.stop)],padding=1)
        def status_style():
            if self.progress.startswith('Failed'):
                return 'class:run-failed'
            if hasattr(self,'execution_ended') and not self.worker and self.progress_ratio==1:
                return 'class:run-complete'
            return 'class:section'
        status=Label(lambda:self.progress)
        status.window.style=status_style
        elapsed=Label(self.elapsed_text,width=16,style='class:run-elapsed')
        def timing():
            if not hasattr(self,'execution_started'):
                return status
            if self.app.output.get_size().columns<70:
                return HSplit([status,elapsed])
            return VSplit([status,elapsed],padding=2)
        rows=[DynamicContainer(timing)]
        if active or (hasattr(self,'execution_ended') and self.progress_ratio==1):
            rows.append(Window(FormattedTextControl(self.progress_bar),height=1,style='class:progress-track'))
        return [heading,Box(HSplit(rows),padding=1,style='class:run-status')]

    def run_form(self):
        self.console=TextArea(text=self.log_text,read_only=True,scrollbar=True,wrap_lines=True,
                              focus_on_click=True,height=D(min=4,preferred=10,max=14))
        rows=[]
        folder=results_directory(self.state.basic,self.state.bundle.path.parent)
        if self.worker is None:
            self.version_rows=run_version_rows(self.state.basic,*self.run_range())
            self.version_scope_rows,self.version_inventory=version_scope(self.state.basic,self.state.bundle.path.parent)
            self.version_initial=run_output_name(self.state.basic['versions'],self.version_rows)
            self.batch_version.text=self.version_initial
            if self.focus_target and self.focus_target[1].startswith('versions.outputs.') and self.version_rows:
                self.focus_widget=self.batch_version
            rows.extend(self.stages_form())
            rows.extend([Window(height=1),self.run_heading('Results and versions')])
            if folder is not None:
                rows.append(VSplit([Label('Results folder',width=21),Label(results_label(folder,self.package))],padding=1))
            if self.version_rows:
                choose=action_button('▾',lambda:self.choose_run_version(choose))
                batch=Box(self.batch_version,padding=0,width=D(min=6,preferred=10,max=11))
                new=action_button('New version',self.new_output_version)
                rows.extend(self.version_form([Label('Save results to',width=15),batch,choose,new]))
            rows.extend([Window(height=1),*self.run_progress()])
        else:
            first,last=self.run_range()
            span=RUN_STAGE_LABELS[first] if first==last else f'{RUN_STAGE_LABELS[first]} → {RUN_STAGE_LABELS[last]}'
            rows.append(Label(span,style='class:hint'))
            if folder is not None:
                rows.append(Label(f'Results folder  {results_label(folder,self.package)}',style='class:hint'))
        details=[VSplit([Label(RUN_STAGE_LABELS[stage],width=23),
                         Label(lambda key=stage:self.stage_status.get(key,'Not run'))],padding=2)
                 for stage,_ in STAGES]
        rows.append(self.section('run.stages','Stage details',details,default_closed=True))
        rows.append(self.section('run.logs','Detailed logs',[self.console],default_closed=True))
        return rows

    def start(self,dry):
        if self.worker:self.notice='A workflow is already active.';self.invalidate();return
        def prepare():
            self.sync_interpreter()
            self.page='run';self.build_page()
            first,last=self.run_range()
            if STAGE_ORDER.index(first)>STAGE_ORDER.index(last):
                self.error('The first stage must not follow the last stage.');return
            problem = task_problem(self.run_task.value,self.state.basic)
            if problem:
                self.error(problem)
                return
            if self.input_source == 'picks' and not self.state.basic['inputs'].get('picks_dir'):
                self.error('Select the folder containing your existing picks.')
                return
            if not self.version_rows and self.state.basic['versions'].get('enabled', True):
                self.error('The selected range has no enabled stages.')
                return
            if not dry and self.missing_inputs_message():
                self.notice = self.missing_inputs_message()
                self.invalidate()
                return
            if not dry:
                self.checking=True;self.check_started=time.monotonic()
                self.dialog('Preflight',Label(lambda:f'Checking settings and inputs... | {int(time.monotonic()-self.check_started)}s'),[])
                async def preflight():
                    try:self.issues=await self.check_async()
                    except Exception as exc:self.checking=False;self.close_dialog();self.error(exc);return
                    self.checking=False;self.close_dialog()
                    if any(i['level']=='error' for i in self.issues):
                        self.navigate('review');self.notice='Fix errors before running. Preview remains available.';return
                    self.confirm_run(dry)
                self.app.create_background_task(preflight())
            else:self.confirm_run(dry)
        self.guarded(prepare)

    def confirm_run(self,dry):
        title='Start preview?' if dry else 'Start computation?'
        first,last=self.run_range()
        def yes():
            self.close_dialog()
            try:
                folder=results_directory(self.state.basic,self.state.bundle.path.parent)
                if folder is None:
                    raise ValueError('Choose a results folder in Output location.')
                config=self.state.snapshot(folder/'.sessions',version_rows=self.version_rows)
                args=command(self.python.text.strip(),config,first=first,last=last,
                             dry=dry,resume=self.resume.checked)
                self.log_text=display_command(args)+'\nSnapshot: '+str(config.parent)+'\n'
                self.progress='Running preview…' if dry else 'Starting workflow…'
                self.progress_ratio=None
                self.stage_status={}
                self.execution_started=time.monotonic()
                self.notice='Running. You can read logs; settings are locked until completion.'
                self.stopping=False
                self.worker=self.app.create_background_task(self.execute(args,config,dry))
                self.page='run';self.build_page()
            except (ValueError,OSError,KeyError) as exc:self.error(exc)
        inputs, _ = self.read_summary()
        destination = results_directory(self.state.basic,self.state.bundle.path.parent)
        details = [route_text(first,last), 'Use existing: ' + inputs if inputs else '',
                   'Save: ' + output_summary(self.version_rows,self.state.basic['versions']),
                   str(destination),self.version_summary()[2] if not dry else 'Preview only. No stage is executed.']
        self.dialog(title,Label('\n'.join(detail for detail in details if detail)),
                    [Button('Cancel',self.close_dialog),Button('Start',yes)])

    async def execute(self,args,config,dry):
        self.execution_started=time.monotonic();self.execution_wall_started=time.time()
        worker=[sys.executable,str(self.package/'launcher/process_worker.py'),'--cwd',str(self.package),
                '--log',str(config.parent/'launcher.log'),'--',*args]
        code=-1;last_stage_log=None;last_error=None
        try:
            env=dict(os.environ,PYTHONUNBUFFERED='1',PYQUAKELOC_PROGRESS='always')
            self.process=await asyncio.create_subprocess_exec(*worker,cwd=self.package,env=env,
                stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.STDOUT,start_new_session=True)
            if self.stopping:self.process.send_signal(signal.SIGINT)
            decoder=codecs.getincrementaldecoder('utf-8')('replace');partial='';log_filter=LogFilter();last_stage_log=None
            while True:
                chunk=await self.process.stdout.read(8192)
                if not chunk:break
                text=decoder.decode(chunk)
                clean=re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]','',text)
                self.log_text=(self.log_text+log_filter.feed(text))[-100000:]
                lines,partial=output_lines(partial,clean)
                for line in lines:
                    if line.strip().startswith('Log: '):last_stage_log=line.strip()[5:].strip()
                    if line.startswith('ERROR: '):last_error=line[7:].strip()
                    stage=stage_record(line)
                    if stage:
                        key,detail,_=stage
                        if key in STAGE_NAMES:
                            self.stage_status[key]=detail
                            self.progress=f'{STAGE_NAMES[key]} · {detail}'
                            if 'started' in detail:self.progress_ratio=None
                    measurement=progress_match(line)
                    if measurement:
                        self.progress=status_text(line)
                        self.progress_ratio=None if measurement['working'] else max(0.,min(1.,
                            float(measurement['completed'])/max(1.,float(measurement['total']))))
                if self.page=='run':
                    self.console.text=self.log_text
                    self.console.buffer.cursor_position=len(self.log_text)
                self.invalidate()
            self.log_text=(self.log_text+log_filter.feed(decoder.decode(b'',final=True),final=True))[-100000:]
            code=await self.process.wait()
        except (OSError,ValueError) as exc:
            self.log_text+='\nCannot launch workflow: '+str(exc)+'\n'
        finally:
            if self.process and self.process.returncode is None:
                self.process.send_signal(signal.SIGINT);await self.process.wait()
            self.execution_ended=time.monotonic()
            self.process=None;self.worker=None
            self.progress_ratio=1. if code==0 and not self.stopping else 0.
            self.progress=('Stopped' if self.stopping else 'Preview complete' if dry and code==0 else
                           'Workflow complete' if code==0 else f'Failed | exit code {code}')
            if code!=0 and not self.stopping:
                self.collapsed.discard('run.logs');self.expanded.add('run.logs')
                detail=failure_details(last_stage_log,getattr(self,'execution_wall_started',None))
                if detail:
                    self.progress='Failed | '+detail['message']
                    self.log_text+='\nCause: '+detail['message']+'\nNative error log: '+detail['log']+'\n'
                elif last_error:self.progress='Failed | '+last_error
            self.notice=self.progress
            if self.page=='run':self.build_page()
            if self.close_after_stop:self.app.exit(result=0)
            self.invalidate()

    def stop(self):
        if not self.worker:self.notice='No workflow is running.';self.invalidate();return
        self.stopping=True;self.progress='Stopping workflow and child processes...'
        if self.process:
            try:self.process.send_signal(signal.SIGINT)
            except ProcessLookupError:pass
        self.invalidate()

    def quit(self):
        if self.worker:
            def stop_exit():self.close_dialog();self.close_after_stop=True;self.stop()
            self.dialog('Workflow active',Label('Stop the workflow and all its child processes before exiting?'),
                        [Button('Keep running',self.close_dialog),Button('Stop and exit',stop_exit)])
        elif self.modified():
            self.dialog('Unsaved edits',Label('Save settings or discard edits before exiting.'),
                        [Button('Keep editing',self.close_dialog),
                         Button('Discard and exit',lambda:self.app.exit(result=0))])
        else:self.app.exit(result=0)

    def run(self):
        return self.app.run()
