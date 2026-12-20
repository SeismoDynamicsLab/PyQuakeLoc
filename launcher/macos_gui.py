#!/usr/bin/env python3
"""macOS desktop shell around the shared workflow and parameter editors."""
from __future__ import annotations
import argparse
import hashlib
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
from PyQt5 import QtCore as C, QtGui as G, QtWidgets as W
from launcher.app import MainWindow, STYLE


class MacWindow(MainWindow):
    def __init__(self, package, config=None):
        super().__init__(package, config)
        self.setWindowTitle('PyQuakeLoc 1.0')
        self.setUnifiedTitleAndToolBarOnMac(True)
        key = hashlib.sha256(str(self.package).encode()).hexdigest()[:16]
        self.desktop_settings = C.QSettings('PyQuakeLoc', 'Desktop-' + key)
        self.zoom = max(90, min(150, int(self.desktop_settings.value('zoom', 100))))
        self.desktop_actions = {}
        self._edit_target = None
        self._menu_selection = None
        W.QApplication.instance().installEventFilter(self)
        W.QApplication.instance().focusChanged.connect(self.remember_editor)
        self.build_desktop_menu()
        self.apply_zoom()
        saved = self.desktop_settings.value('geometry')
        if isinstance(saved, C.QByteArray):
            self.restoreGeometry(saved)
        screen = W.QApplication.primaryScreen()
        if screen and os.environ.get('QT_QPA_PLATFORM') != 'offscreen':
            area = screen.availableGeometry()
            self.setMinimumSize(min(1040, area.width()), min(720, area.height()))
            self.resize(min(self.width(), area.width()), min(self.height(), area.height()))
        self.setWindowFilePath(str(self.bundle.path))

    def add_action(self, menu, key, title, callback, shortcut=None, role=None):
        action = W.QAction(title, self)
        if shortcut is not None:
            action.setShortcut(G.QKeySequence(shortcut))
        if role is not None:
            action.setMenuRole(role)
        action.triggered.connect(callback)
        menu.addAction(action)
        self.desktop_actions[key] = action
        return action

    def build_desktop_menu(self):
        bar = self.menuBar()
        bar.setNativeMenuBar(sys.platform == 'darwin')
        file_menu = bar.addMenu('File')
        self.add_action(file_menu, 'open', 'Open settings…', self.open_config, G.QKeySequence.Open)
        self.add_action(file_menu, 'save', 'Save settings', self.save, G.QKeySequence.Save)
        self.add_action(file_menu, 'save_as', 'Save project…', self.new_project, G.QKeySequence.SaveAs)
        file_menu.addSeparator()
        self.add_action(file_menu, 'results', 'Open results folder', self.open_results)
        self.add_action(file_menu, 'config_folder', 'Open configuration folder', lambda: self.open_local(self.bundle.path.parent))
        file_menu.addSeparator()
        self.add_action(file_menu, 'quit', 'Quit PyQuakeLoc', self.close, G.QKeySequence.Quit, W.QAction.QuitRole)
        edit = bar.addMenu('Edit')
        for key, title, shortcut in [('undo','Undo',G.QKeySequence.Undo), ('redo','Redo',G.QKeySequence.Redo),
                                     ('cut','Cut',G.QKeySequence.Cut), ('copy','Copy',G.QKeySequence.Copy),
                                     ('paste','Paste',G.QKeySequence.Paste), ('selectAll','Select all',G.QKeySequence.SelectAll)]:
            self.add_action(edit, key, title, lambda checked=False, op=key:self.edit_focused(op), shortcut)
        edit.aboutToShow.connect(self.update_edit_actions)
        view = bar.addMenu('View')
        self.add_action(view, 'zoom_in', 'Larger text', lambda:self.set_zoom(self.zoom+10), G.QKeySequence.ZoomIn)
        self.add_action(view, 'zoom_out', 'Smaller text', lambda:self.set_zoom(self.zoom-10), G.QKeySequence.ZoomOut)
        self.add_action(view, 'zoom_reset', 'Default text size', lambda:self.set_zoom(100), 'Ctrl+0')
        self.add_action(view, 'zoom_choose', 'Text size…', self.choose_zoom)
        environment = bar.addMenu('Environment')
        self.add_action(environment, 'environment', 'Choose or repair environment…', self.open_environment)
        self.add_action(environment, 'python', 'Python interpreter…', self.choose_python)
        help_menu = bar.addMenu('Help')
        self.add_action(help_menu, 'guide', 'macOS user guide', lambda:self.open_local(self.package/'README_MACOS_GUI.md'))
        self.add_action(help_menu, 'about', 'About PyQuakeLoc', self.about, role=W.QAction.AboutRole)

    def eventFilter(self, watched, event):
        if event.type() == C.QEvent.FocusOut and isinstance(watched, W.QLineEdit):
            if watched.hasSelectedText():
                self._menu_selection = (watched, watched.text(), watched.selectionStart(), len(watched.selectedText()))
        return super().eventFilter(watched, event)

    def remember_editor(self, previous, current):
        if isinstance(current, (W.QLineEdit, W.QPlainTextEdit, W.QTextEdit)):
            self._edit_target = current

    def editing_widget(self):
        current = W.QApplication.focusWidget()
        if isinstance(current, (W.QLineEdit, W.QPlainTextEdit, W.QTextEdit)):
            return current
        try:
            target = self._edit_target if self._edit_target is not None and self._edit_target.isVisible() else None
            saved = self._menu_selection
            if isinstance(current, (W.QMenuBar, W.QMenu)) and saved and target is saved[0] and target.text() == saved[1]:
                target.setSelection(saved[2], saved[3])
            return target
        except RuntimeError:
            return None

    def edit_focused(self, operation):
        widget = self.editing_widget()
        if isinstance(widget, (W.QLineEdit, W.QPlainTextEdit, W.QTextEdit)):
            if operation in ('cut', 'paste') and widget.isReadOnly():
                return
            callback = getattr(widget, operation, None)
            if callback:
                callback()

    def update_edit_actions(self):
        widget = self.editing_widget()
        is_editor = isinstance(widget, (W.QLineEdit, W.QPlainTextEdit, W.QTextEdit))
        for name in ('undo', 'redo', 'cut', 'copy', 'paste', 'selectAll'):
            enabled = is_editor
            if is_editor:
                selected = widget.hasSelectedText() if isinstance(widget, W.QLineEdit) else widget.textCursor().hasSelection()
                if name in ('copy','cut'):
                    enabled = selected
                if name in ('undo','redo','cut','paste'):
                    enabled = enabled and not widget.isReadOnly()
            self.desktop_actions[name].setEnabled(enabled)

    def set_zoom(self, percent):
        self.zoom = max(90, min(150, int(percent)))
        self.desktop_settings.setValue('zoom', self.zoom)
        self.apply_zoom()
        self.statusBar().showMessage(f'Text size: {self.zoom}%')

    def apply_zoom(self):
        factor = self.zoom/100
        self.setStyleSheet(re.sub(r'(\d+(?:\.\d+)?)px', lambda m:f'{float(m[1])*factor:g}px', STYLE))
        fixed = G.QFontDatabase.systemFont(G.QFontDatabase.FixedFont)
        fixed.setPointSizeF(12*factor)
        for widget in self.findChildren(W.QPlainTextEdit):
            widget.setFont(fixed)
        for document, path, field in self.bindings:
            if isinstance(field.input, W.QPlainTextEdit):
                field.input.setFixedHeight(round((78 if path.endswith('ph2dt') else 330)*factor))
            for button in field.findChildren(W.QPushButton):
                if button.objectName()=='FieldHelp':
                    button.setFixedWidth(round(32*factor))

    def choose_zoom(self):
        percent, ok = W.QInputDialog.getInt(self,'Text size','Size (%)',self.zoom,90,150,10)
        if ok:self.set_zoom(percent)

    def open_local(self, path):
        G.QDesktopServices.openUrl(C.QUrl.fromLocalFile(str(path)))

    def about(self):
        W.QMessageBox.about(self,'PyQuakeLoc','PyQuakeLoc 1.0\nmacOS graphical launcher\n\nShared scientific workflow and configuration.\nNative macOS runtime validation is pending.')

    def closeEvent(self, event):
        super().closeEvent(event)
        if event.isAccepted():
            self.desktop_settings.setValue('geometry',self.saveGeometry())
            self.desktop_settings.sync()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package',type=Path,default=HERE.parent)
    parser.add_argument('--config',type=Path)
    parser.add_argument('--screenshots',type=Path,help='Render previews; does not execute a workflow.')
    args=parser.parse_args()
    if args.screenshots:os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
    W.QApplication.setAttribute(C.Qt.AA_EnableHighDpiScaling,True)
    W.QApplication.setAttribute(C.Qt.AA_UseHighDpiPixmaps,True)
    app=W.QApplication(sys.argv[:1])
    app.setApplicationName('PyQuakeLoc')
    app.setApplicationVersion('1.0')
    app.setOrganizationName('PyQuakeLoc')
    app.setWindowIcon(G.QIcon(str(HERE/'PyQuakeLoc.png')))
    if sys.platform=='darwin' and 'macintosh' in W.QStyleFactory.keys():app.setStyle('macintosh')
    window=MacWindow(args.package,args.config)
    if args.screenshots:window.resize(1440,1000)
    window.show()
    if args.screenshots:
        folder=args.screenshots;folder.mkdir(parents=True,exist_ok=True)
        def capture():
            for _ in range(8):app.processEvents()
            window.grab().save(str(folder/'01_basic_settings.png'))
            window.tabs.setCurrentWidget(window.params_page)
            window.stage_list.setCurrentRow(window.page_meta.index('relocate'))
            for prefix,fold in window.folds:
                if prefix.startswith('relocate.'):fold.button.setChecked(False)
            for _ in range(8):app.processEvents()
            window.grab().save(str(folder/'02_relative_location.png'))
            window.tabs.setCurrentWidget(window.run_page)
            for _ in range(8):app.processEvents()
            window.grab().save(str(folder/'03_run_and_environment.png'))
            window.tabs.setCurrentWidget(window.params_page)
            window.stage_list.setCurrentRow(window.page_meta.index('absolute'))
            for _ in range(8):app.processEvents()
            window.grab().save(str(folder/'04_absolute_location.png'))
            window.close();app.quit()
        C.QTimer.singleShot(200,capture)
    return app.exec_()

if __name__=='__main__':raise SystemExit(main())
