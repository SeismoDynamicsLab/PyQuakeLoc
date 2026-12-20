"""Scrollable parameter help shared by Qt project and velocity-model editors."""
import html
import re
from PyQt5 import QtWidgets as W
from launcher.presentation import help_text, label


def show_parameter_help(parent,path):
    dialog=W.QDialog(parent)
    dialog.setWindowTitle(label(path));dialog.resize(720,560)
    layout=W.QVBoxLayout(dialog)
    text=W.QTextBrowser();text.setOpenExternalLinks(True)
    escaped=html.escape(help_text(path))
    escaped=re.sub(r'https://[^\s<]+',lambda match:'<a href="'+match[0]+'">'+match[0]+'</a>',escaped)
    text.setHtml('<div style="white-space:pre-wrap;font-family:sans-serif;font-size:16px;line-height:1.4">'+escaped+'</div>')
    layout.addWidget(text)
    buttons=W.QDialogButtonBox(W.QDialogButtonBox.Close);buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.exec_()
