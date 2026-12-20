"""Wheel and scrollbar handling for terminal forms, without moving input values."""
from prompt_toolkit.application import get_app
from prompt_toolkit.filters import Condition
from prompt_toolkit.layout import ScrollablePane
from prompt_toolkit.mouse_events import MouseEventType


class FormScrollPane(ScrollablePane):
    """Let manual scrolling temporarily take precedence over cursor following."""
    def __init__(self, content, **kwargs):
        self.manual = False
        self.viewport_height = 1
        self.maximum_scroll = 0
        self.focused_window = None
        self._viewport_size = None
        self._resize_positions = {}
        super().__init__(content,
            keep_cursor_visible=Condition(lambda:not self.manual),
            keep_focused_window_visible=Condition(lambda:not self.manual), **kwargs)

    def follow_cursor(self):
        self.manual = False
        self._resize_positions.clear()

    def scroll(self, amount):
        self.manual = True
        self._resize_positions.clear()
        self.vertical_scroll = max(0,min(self.maximum_scroll,self.vertical_scroll+amount))
        get_app().invalidate()

    def page(self, direction):
        self.scroll(direction*max(1,self.viewport_height-2))

    def write_to_screen(self, screen, mouse_handlers, write_position,
                        parent_style, erase_bg, z_index):
        current=get_app().layout.current_window
        if current is not self.focused_window:
            self.follow_cursor();self.focused_window=current
        viewport_size=(write_position.width,write_position.height)
        if viewport_size != self._viewport_size:
            # Shrinking can scroll to the focused field. Returning to an earlier
            # size should restore its viewport, not leave the headings hidden.
            if viewport_size in self._resize_positions:
                self.vertical_scroll=self._resize_positions[viewport_size]
            self._viewport_size=viewport_size
        self.viewport_height=write_position.height
        width=max(1,write_position.width-(1 if self.show_scrollbar() else 0))
        height=self.content.preferred_height(width,self.max_available_height).preferred
        self.maximum_scroll=max(0,min(height,self.max_available_height)-write_position.height)
        self.vertical_scroll=max(0,min(self.maximum_scroll,self.vertical_scroll))
        super().write_to_screen(screen,mouse_handlers,write_position,parent_style,erase_bg,z_index)
        self._resize_positions[viewport_size]=self.vertical_scroll
        if len(self._resize_positions)>12:
            # Keep the original viewport through a long continuous drag.
            del self._resize_positions[list(self._resize_positions)[1]]
        handlers=mouse_handlers.mouse_handlers
        left,top=write_position.xpos,write_position.ypos
        right,bottom=left+write_position.width,top+write_position.height
        # Cover labels, blank space, input fields and the scrollbar. The base
        # pane forwards events to child controls, which often ignore the wheel.
        for y in range(top,bottom):
            for x in range(left,right):
                original=handlers[y].get(x)
                bar=self.show_scrollbar() and x==right-1
                def handle(event,original=original,bar=bar):
                    if event.event_type==MouseEventType.SCROLL_UP:
                        self.scroll(-3);return
                    if event.event_type==MouseEventType.SCROLL_DOWN:
                        self.scroll(3);return
                    if bar and event.event_type==MouseEventType.MOUSE_UP:
                        row=event.position.y-top
                        if row==0:self.scroll(-1)
                        elif row==self.viewport_height-1:self.scroll(1)
                        else:
                            target=round((row-1)/max(1,self.viewport_height-3)*self.maximum_scroll)
                            self.scroll(target-self.vertical_scroll)
                        return
                    if original is not None:
                        # Hovering must not resume tracking the old input cursor.
                        # Actual focus changes are handled by write_to_screen;
                        # keyboard edits explicitly request cursor following.
                        return original(event)
                    return NotImplemented
                handlers[y][x]=handle
