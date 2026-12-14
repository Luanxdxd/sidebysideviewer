#!/usr/bin/env python3

"""Dark, flat look for RTI Compare (same colours as the rti-compare web tool).

Not intended as a script. Used by rti_compare.py.
"""
# SPDX-License-Identifier: GPL-3.0-or-later

from PyQt5 import QtGui, QtWidgets

BG = "#111111"
PANEL = "#1c1c1e"
RAISED = "#2a2a2d"
HOVER = "#343438"
BORDER = "#333336"
TEXT = "#e8e8e8"
MUTED = "#9a9a9a"
ACCENT = "#f2c14e"
COLOR_A = "#6fb7ff"
COLOR_B = "#ff9f6f"
ERROR = "#ff6b6b"

STYLESHEET = f"""
* {{
    color: {TEXT};
    font-size: 10pt;
}}
QMainWindow, QWidget#stage {{
    background: {BG};
}}
QWidget#header {{
    background: {PANEL};
    border-bottom: 1px solid {BORDER};
}}
QLabel#title {{
    color: {ACCENT};
    font-size: 13pt;
    font-weight: 600;
}}
QLabel#muted, QLabel#groupTitle {{
    color: {MUTED};
}}
QLabel#groupTitle {{
    font-size: 8pt;
    font-weight: 600;
    letter-spacing: 1px;
}}
QFrame#divider {{
    background: {BORDER};
    max-width: 1px;
    min-width: 1px;
}}
QLabel#tagA, QLabel#tagB {{
    color: #000000;
    font-weight: 700;
    border-radius: 11px;
    min-width: 22px; max-width: 22px;
    min-height: 22px; max-height: 22px;
}}
QLabel#tagA {{ background: {COLOR_A}; }}
QLabel#tagB {{ background: {COLOR_B}; }}

QLineEdit, QComboBox, QDoubleSpinBox {{
    background: {RAISED};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 5px 8px;
    selection-background-color: {ACCENT};
    selection-color: #000000;
}}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus {{
    border-color: {ACCENT};
}}
QLineEdit[readOnly="true"] {{
    background: {BG};
    color: {MUTED};
}}
QComboBox::drop-down {{
    border: none;
    width: 18px;
}}
QComboBox QAbstractItemView {{
    background: {RAISED};
    border: 1px solid {BORDER};
    selection-background-color: {HOVER};
    outline: none;
}}
QPushButton, QToolButton {{
    background: {RAISED};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 5px 12px;
}}
QPushButton:hover, QToolButton:hover {{
    background: {HOVER};
    border-color: {ACCENT};
}}
QPushButton:pressed, QToolButton:pressed {{
    background: {BORDER};
}}
QPushButton:disabled {{
    color: {MUTED};
    border-color: {BORDER};
}}
QPushButton:checked {{
    background: {ACCENT};
    color: #000000;
    border-color: {ACCENT};
}}
QPushButton#primary {{
    background: {ACCENT};
    color: #000000;
    border-color: {ACCENT};
    font-weight: 600;
}}
QPushButton#primary:hover {{
    background: #f5cf73;
}}
QToolButton#menuButton {{
    padding: 5px 9px;
    font-size: 12pt;
}}
QToolButton#menuButton::menu-indicator {{
    image: none;
}}

/* Segmented controls: buttons glued together */
QPushButton#segLeft, QPushButton#segMid, QPushButton#segRight {{
    border-radius: 0px;
    padding: 5px 14px;
}}
QPushButton#segLeft {{
    border-top-left-radius: 6px;
    border-bottom-left-radius: 6px;
}}
QPushButton#segRight {{
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
}}
QPushButton#segMid, QPushButton#segRight {{
    border-left: none;
}}

/* Switches instead of old-style checkboxes */
QCheckBox {{
    spacing: 8px;
}}
QCheckBox::indicator {{
    width: 30px;
    height: 16px;
    border-radius: 8px;
    background: {BORDER};
    image: url(none);
}}
QCheckBox::indicator:checked {{
    background: {ACCENT};
}}
QCheckBox:disabled {{
    color: {MUTED};
}}

QMenu {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px;
}}
QMenu::item {{
    padding: 6px 24px 6px 12px;
    border-radius: 4px;
}}
QMenu::item:selected {{
    background: {HOVER};
}}
QMenu::separator {{
    height: 1px;
    background: {BORDER};
    margin: 4px 6px;
}}
QMenu::indicator {{
    width: 14px;
    height: 14px;
}}

QDockWidget {{
    titlebar-close-icon: none;
}}
QDockWidget::title {{
    background: {PANEL};
    padding: 10px 12px;
    border-bottom: 1px solid {BORDER};
}}
QWidget#alignPanel {{
    background: {PANEL};
}}

QSplitter::handle {{
    background: {BORDER};
}}
QStatusBar {{
    background: {PANEL};
    border-top: 1px solid {BORDER};
    color: {MUTED};
}}
QStatusBar QLabel {{
    color: {MUTED};
    padding: 0 6px;
}}
QToolTip {{
    background: {PANEL};
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 4px 6px;
}}
QMessageBox, QFileDialog {{
    background: {PANEL};
}}
QScrollBar:vertical, QScrollBar:horizontal {{
    background: {PANEL};
    width: 10px; height: 10px;
}}
QScrollBar::handle {{
    background: {BORDER};
    border-radius: 5px;
}}
"""


def apply_theme(app):
    """Fusion style (same look on Windows, Mac and Linux) with a dark palette and the stylesheet."""
    app.setStyle(QtWidgets.QStyleFactory.create("Fusion"))
    p = QtGui.QPalette()
    for role, color in [
        (QtGui.QPalette.Window, PANEL), (QtGui.QPalette.WindowText, TEXT),
        (QtGui.QPalette.Base, RAISED), (QtGui.QPalette.AlternateBase, PANEL),
        (QtGui.QPalette.Text, TEXT), (QtGui.QPalette.Button, RAISED),
        (QtGui.QPalette.ButtonText, TEXT), (QtGui.QPalette.Highlight, ACCENT),
        (QtGui.QPalette.HighlightedText, "#000000"), (QtGui.QPalette.ToolTipBase, PANEL),
        (QtGui.QPalette.ToolTipText, TEXT), (QtGui.QPalette.PlaceholderText, MUTED),
        (QtGui.QPalette.Link, ACCENT),
    ]:
        p.setColor(role, QtGui.QColor(color))
    for role in (QtGui.QPalette.Text, QtGui.QPalette.ButtonText, QtGui.QPalette.WindowText):
        p.setColor(QtGui.QPalette.Disabled, role, QtGui.QColor(MUTED))
    app.setPalette(p)
    app.setStyleSheet(STYLESHEET)
