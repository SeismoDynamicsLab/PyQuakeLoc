"""Track a verified environment without overwriting explicit session overrides."""
import sys
from launcher.environment import selected_python


class InterpreterSelection:
    def __init__(self, package):
        self.package=package
        self.selected=selected_python(package)
        self.initial=self.selected or sys.executable

    def refresh(self, current):
        selected=selected_python(self.package)
        previous=self.selected
        self.selected=selected
        if selected and selected!=previous:
            return selected
        return current
