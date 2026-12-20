"""Consistent editor shortcuts for terminal parameter and path fields."""
from prompt_toolkit.filters import Condition
from prompt_toolkit.key_binding import KeyBindings, merge_key_bindings
from prompt_toolkit.key_binding.bindings.named_commands import get_by_name
from prompt_toolkit.keys import Keys
from prompt_toolkit.widgets import TextArea


class EditableTextArea(TextArea):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        keys = KeyBindings()
        editable = Condition(lambda: not self.buffer.read_only())
        selected = Condition(lambda: self.buffer.selection_state is not None)

        @keys.add('c-a', filter=editable)
        @keys.add('f2', filter=editable)
        def select_all(event):
            self.select_all()

        @keys.add('c-u', filter=editable)
        def clear(event):
            self.buffer.text = ''
            self.buffer.cursor_position = 0
            self.buffer.selection_state = None

        @keys.add('c-z', filter=editable, save_before=lambda event: False)
        def undo(event):
            self.buffer.selection_state = None
            self.buffer.undo()

        @keys.add('c-y', filter=editable, save_before=lambda event: False)
        def redo(event):
            self.buffer.selection_state = None
            self.buffer.redo()

        @keys.add('c-w', filter=editable)
        def delete_word(event):
            if self.buffer.selection_state:
                self.buffer.cut_selection()
            else:
                get_by_name('unix-word-rubout').call(event)

        @keys.add('left', filter=editable & selected)
        @keys.add('right', filter=editable & selected)
        def leave_selection(event):
            start, end = self.buffer.document.selection_range()
            self.buffer.selection_state = None
            self.buffer.cursor_position = start if event.key_sequence[-1].key == 'left' else end

        @keys.add('home', filter=editable & selected)
        @keys.add('end', filter=editable & selected)
        def line_edge(event):
            self.buffer.selection_state = None
            offset = (self.buffer.document.get_start_of_line_position()
                      if event.key_sequence[-1].key == 'home'
                      else self.buffer.document.get_end_of_line_position())
            self.buffer.cursor_position += offset

        @keys.add('up', filter=editable & selected)
        @keys.add('down', filter=editable & selected)
        def move_line(event):
            self.buffer.selection_state = None
            if event.key_sequence[-1].key == 'up':
                self.buffer.cursor_up(count=event.arg)
            else:
                self.buffer.cursor_down(count=event.arg)

        @keys.add(Keys.Any, filter=editable & selected)
        def replace_selection(event):
            if not event.data.isprintable():
                return
            self.buffer.cut_selection()
            self.buffer.insert_text(event.data * event.arg)

        @keys.add(Keys.BracketedPaste, filter=editable)
        def paste(event):
            data = event.data.replace('\r\n', '\n').replace('\r', '\n')
            if not self.buffer.multiline() and '\n' in data:
                # A newline in a path or scalar must not create hidden rows.
                event.app.output.bell()
                return
            if self.buffer.selection_state:
                self.buffer.cut_selection()
            self.buffer.insert_text(data)

        @keys.add('backspace', filter=editable & selected)
        @keys.add('delete', filter=editable & selected)
        def delete_selection(event):
            self.buffer.cut_selection()

        from prompt_toolkit.mouse_events import MouseButton, MouseEventType
        from prompt_toolkit.application import get_app
        original_mouse = self.control.mouse_handler
        def mouse(event):
            if not self.buffer.read_only():
                if event.button == MouseButton.RIGHT:
                    if event.event_type == MouseEventType.MOUSE_UP:
                        self.open_edit_menu()
                    return None
                if event.button == MouseButton.LEFT and event.event_type == MouseEventType.MOUSE_DOWN:
                    closer = getattr(get_app(), '_pyquakeloc_edit_menu_close', None)
                    if closer:
                        closer()
                    get_app().layout.focus(self)
            return original_mouse(event)
        self.control.mouse_handler = mouse

        self.control.key_bindings = merge_key_bindings([
            self.control.key_bindings or KeyBindings(), keys])

    def select_all(self):
        self.buffer.cursor_position = 0
        self.buffer.start_selection()
        self.buffer.cursor_position = len(self.buffer.text)

    def open_edit_menu(self):
        from prompt_toolkit.application import get_app
        from prompt_toolkit.layout import Float, HSplit
        from prompt_toolkit.layout.containers import to_container
        from prompt_toolkit.layout.dimension import Dimension as D
        from prompt_toolkit.widgets import Button, Dialog
        app = get_app()
        root = app.layout.container
        if not hasattr(root, 'floats') or self.buffer.read_only():
            return
        previous = getattr(app, '_pyquakeloc_edit_menu_close', None)
        if previous:
            previous()
        app.layout.focus(self)
        popup = None

        def close():
            if popup in root.floats:
                root.floats.remove(popup)
            app._pyquakeloc_edit_menu_close = None
            try:app.layout.focus(self)
            except ValueError:pass
            app.invalidate()

        def action(fn, modifies=False):
            def apply():
                if modifies:
                    self.buffer.save_to_undo_stack()
                fn()
                close()
            return apply

        def clear():
            self.buffer.selection_state = None
            self.buffer.text = ''
            self.buffer.cursor_position = 0

        def delete():
            if self.buffer.selection_state:
                self.buffer.cut_selection()

        def undo():
            self.buffer.selection_state = None
            self.buffer.undo()

        def redo():
            self.buffer.selection_state = None
            self.buffer.redo()

        buttons = [Button('Select all', action(self.select_all), width=24)]
        if self.buffer.selection_state:
            buttons.append(Button('Delete selection', action(delete, True), width=24))
        buttons.extend([Button('Clear field', action(clear, True), width=24),
                        Button('Undo', action(undo), width=24),
                        Button('Redo', action(redo), width=24)])
        keys = KeyBindings()
        @keys.add('escape', eager=True)
        def dismiss(event):
            close()
        body = HSplit(buttons, key_bindings=keys)
        menu = Dialog(title='Edit value', body=body, buttons=[Button('Close', close)],
                      width=D(preferred=32, max=36))
        screen = app.renderer._last_screen
        point = screen.cursor_positions.get(self.window) if screen else None
        placement = screen.visible_windows_to_write_positions.get(self.window) if screen else None
        x = point.x if point else placement.xpos if placement else 0
        y = point.y if point else placement.ypos if placement else 0
        size = app.output.get_size()
        width = min(32, size.columns)
        height = min(size.rows, to_container(menu).preferred_height(width, size.rows).preferred)
        top = y + 1 if y + 1 + height <= size.rows else max(0, y - height)
        popup = Float(content=menu, left=max(0, min(x, max(0, size.columns-width))),
                      top=top, width=width, height=height)
        app._pyquakeloc_edit_menu_close = close
        root.floats.append(popup)
        app.layout.focus(buttons[0])
        app.invalidate()
