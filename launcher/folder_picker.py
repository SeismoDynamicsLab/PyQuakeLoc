"""A filesystem folder chooser for the dependency-independent terminal launcher."""
from pathlib import Path
import os
from prompt_toolkit.layout import HSplit,VSplit,DynamicContainer
from prompt_toolkit.layout.dimension import Dimension as D
from prompt_toolkit.widgets import Button,Checkbox,Dialog,Label,RadioList,TextArea
from prompt_toolkit.completion import PathCompleter
try:
    from .text_edit import EditableTextArea as TextArea
except ImportError:
    from text_edit import EditableTextArea as TextArea


class FolderPicker:
    def __init__(self,initial,on_choose,on_cancel,*,title='Choose new environment folder',require_empty=True,require_existing=False,allow_symlinks=False):
        self.on_choose=on_choose;self.on_cancel=on_cancel;self.message=''
        self.require_empty=require_empty;self.require_existing=require_existing;self.allow_symlinks=allow_symlinks
        target=Path(os.path.abspath(os.path.expandvars(os.path.expanduser(str(initial)))))
        self.current=target if target.is_dir() else target.parent
        while not self.current.is_dir() and self.current!=self.current.parent:self.current=self.current.parent
        self.address=TextArea(text=str(self.current),multiline=False,height=1,focus_on_click=True,
                              completer=PathCompleter(only_directories=True,expanduser=True))
        self.name=TextArea(text='' if target.is_dir() else target.name,multiline=False,height=1,focus_on_click=True)
        self.hidden=Checkbox('Show hidden folders',checked=False)
        original_toggle=self.hidden._handle_enter
        def toggle_hidden():original_toggle();self.refresh()
        self.hidden._handle_enter=toggle_hidden
        self.list=RadioList([(None,'Loading folders...')]);self.list._handle_enter=self.open_selected
        self.refresh()
        self.container=Dialog(title=title,body=HSplit([
            Label('Current folder (edit the path and select Go):'),
            VSplit([self.address,Button('Go',self.go,width=8)],padding=1),
            VSplit([Button('Up',self.up,width=8),Button('Home',self.home,width=8),self.hidden],padding=2),
            DynamicContainer(lambda:self.list),
            Label('Name (optional; blank uses the current folder):'),self.name,
            Label(lambda:self.message or 'Selected path: '+str(self.target()),dont_extend_height=True),
            Label('Ctrl+A: select all | Ctrl+U: clear | Ctrl+Z: undo | Enter / click opens a folder. Choose confirms; Esc cancels.')
        ],padding=0),buttons=[Button('Cancel',self.on_cancel),Button('Choose',self.choose)],width=D(preferred=88,max=110))

    def target(self):return self.current/self.name.text.strip() if self.name.text.strip() else self.current

    def refresh(self):
        try:
            folders=sorted((p for p in self.current.iterdir() if p.is_dir() and (self.hidden.checked or not p.name.startswith('.'))),key=lambda p:p.name.casefold())
        except OSError as exc:self.message='Cannot list this folder: '+str(exc);folders=[]
        self.list=RadioList([(str(p),p.name+'/') for p in folders] or [(None,'(No subfolders)')])
        self.list._handle_enter=self.open_selected
        self.list.window.height=D(min=3,preferred=9,max=12)
        # Dynamic content replacement must not leave keyboard focus on an old list.
        from prompt_toolkit.application import get_app
        app=get_app()
        if hasattr(self,'container'):
            app.layout.focus(self.list);app.invalidate()

    def navigate(self,path):
        path=Path(os.path.expandvars(os.path.expanduser(str(path))))
        if not path.is_absolute():path=self.current/path
        if not path.is_dir():self.message='Folder does not exist: '+str(path);return
        self.current=Path(os.path.abspath(path));self.address.text=str(self.current);self.message='';self.refresh()

    def go(self):self.navigate(self.address.text.strip())
    def up(self):self.navigate(self.current.parent)
    def home(self):self.navigate(Path.home())
    def open_selected(self):
        value=self.list.values[self.list._selected_index][0]
        if value:self.navigate(value)

    def choose(self):
        entered=Path(os.path.expandvars(os.path.expanduser(self.address.text.strip())))
        if not entered.is_absolute():entered=self.current/entered
        entered=Path(os.path.abspath(entered))
        if entered!=self.current:
            self.navigate(entered)
            entered=Path(os.path.abspath(entered))
        if entered!=self.current:return
        name=self.name.text.strip()
        if name in ('.','..') or '/' in name or '\x00' in name or '\n' in name or '\r' in name:
            self.message='Enter a single subfolder name; use Current folder to change the parent.';return
        target=self.target()
        if target.exists() and (not target.is_dir() or (not self.allow_symlinks and target.is_symlink())):
            self.message='Choose a real directory, not a file or a symbolic link.';return
        if self.require_existing and not target.is_dir():
            self.message='Choose an existing folder.';return
        try:
            if self.require_empty and target.is_dir() and any(target.iterdir()) and not (target/'.pyquakeloc-managed').is_file():
                self.message='Folder is not empty. Enter a new subfolder name or choose an empty folder.';return
        except OSError as exc:self.message='Cannot use this folder: '+str(exc);return
        self.on_choose(str(target))


class FilePicker(FolderPicker):
    """Select an existing file, or an output filename, using the same navigator."""
    def __init__(self, initial, on_choose, on_cancel, *, title='Choose file', save=False):
        self.save=save
        super().__init__(initial,on_choose,on_cancel,title=title,require_empty=False,allow_symlinks=True)

    def refresh(self):
        try:
            items=sorted((p for p in self.current.iterdir() if (p.is_dir() or p.is_file()) and (self.hidden.checked or not p.name.startswith('.'))),key=lambda p:(not p.is_dir(),p.name.casefold()))
        except OSError as exc:self.message='Cannot list this folder: '+str(exc);items=[]
        self.list=RadioList([(str(p),p.name+('/' if p.is_dir() else '')) for p in items] or [(None,'(No files or folders)')])
        self.list._handle_enter=self.open_selected
        self.list.window.height=D(min=3,preferred=9,max=12)
        from prompt_toolkit.application import get_app
        if hasattr(self,'container'):
            app=get_app();app.layout.focus(self.list);app.invalidate()

    def navigate(self,path):
        before=self.current
        super().navigate(path)
        if self.current!=before:self.name.text=''

    def open_selected(self):
        value=self.list.values[self.list._selected_index][0]
        if value:
            if Path(value).is_dir():self.navigate(value)
            else:self.name.text=Path(value).name;self.message=''

    def choose(self):
        entered=Path(os.path.expandvars(os.path.expanduser(self.address.text.strip())))
        if not entered.is_absolute():entered=self.current/entered
        if Path(os.path.abspath(entered))!=self.current:
            self.navigate(entered)
            if Path(os.path.abspath(entered))!=self.current:return
        name=self.name.text.strip()
        if not name or name in ('.','..') or any(c in name for c in ('/','\x00','\n','\r')):
            self.message='Choose a file from the list or enter one filename.';return
        target=self.target()
        if target.is_dir():self.message='Select a file, not a folder.';return
        if not self.save and not target.is_file():self.message='Choose an existing file.';return
        self.on_choose(str(target))
