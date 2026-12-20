"""Repaint terminal forms after resize/reflow without rebuilding editable widgets."""


class ResizeRefresh:
    """Invalidate the renderer's diff screen on size changes and once after settling."""
    def __init__(self, app):
        self.app = app
        self.size = None
        self.force = False
        self.pending = None
        app.before_render += self.before_render

    def request(self):
        self.force = True
        self.app.invalidate()

    def settled(self):
        self.pending = None
        if self.app.is_running:
            self.request()

    def before_render(self, app):
        size = app.output.get_size()
        changed = self.size is not None and size != self.size
        self.size = size
        if changed:
            if self.pending is not None:
                self.pending.cancel()
            if app.loop is not None:
                self.pending = app.loop.call_later(.2, self.settled)
        if changed or self.force:
            self.force = False
            # Erase the real screen as well as the diff cache: terminal reflow
            # may have moved cells that no longer match the cached positions.
            app.renderer.erase(leave_alternate_screen=False)
            app.output.erase_screen()
            app.output.cursor_goto(0, 0)
            app.output.flush()


def install_resize_refresh(app, keys):
    refresh = ResizeRefresh(app)

    @keys.add('c-l', is_global=True)
    def repaint(event):
        refresh.request()

    return refresh
