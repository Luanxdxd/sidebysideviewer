#!/usr/bin/env python3

"""RTI Compare: compare two RTI captures (.ptm or .rti) side by side or with a curtain.

Start this file to open the app:  python rti_compare.py  [A.ptm] [B.ptm]

Started as a fork of Butterfly Viewer (https://github.com/olive-groves/butterfly_viewer).
The comparison features are ported from the web tool "RTI Compare":
linked view and light, raking light presets, alignment of B, and PNG screenshots.
"""
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import sys
from datetime import datetime

from PyQt5 import QtCore, QtGui, QtWidgets

from rti_formats import load_rti, RtiError, FILE_FILTER
import rti_gpu
from rti_canvas import make_canvases, Layer, DEFAULT_LIGHT, describe_light, preset_light

APPNAME = "RTI Compare"
NO_ALIGNMENT = {"dx": 0.0, "dy": 0.0, "scale": 100.0, "rotation": 0.0}


def is_aligned(align):
    return align != NO_ALIGNMENT


def describe_alignment(a):
    return "B shifted %g, %g px · scale %g%% · rotation %g°" % (a["dx"], a["dy"], a["scale"], a["rotation"])


class LoadWorker(QtCore.QThread):
    """Loads a file in the background, so the window does not freeze on big files."""

    loaded = QtCore.pyqtSignal(int, object)
    failed = QtCore.pyqtSignal(int, str)

    def __init__(self, index, path, flip, parent=None):
        super().__init__(parent)
        self.index, self.path, self.flip = index, path, flip

    def run(self):
        try:
            self.loaded.emit(self.index, load_rti(self.path, self.flip))
        except RtiError as e:
            self.failed.emit(self.index, str(e))
        except Exception as e:  # unexpected: still show it instead of crashing
            self.failed.emit(self.index, "Could not load the file: %r" % e)


class SourceRow(QtWidgets.QWidget):
    """'A [label] [file] [Choose file…]' row in the toolbar."""

    def __init__(self, letter, color, parent=None):
        super().__init__(parent)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        tag = QtWidgets.QLabel(letter)
        tag.setFixedWidth(24)
        tag.setAlignment(QtCore.Qt.AlignCenter)
        tag.setStyleSheet("background:%s;color:black;font-weight:bold;border-radius:4px;padding:2px;" % color)
        self.label_edit = QtWidgets.QLineEdit()
        self.label_edit.setPlaceholderText("Label, e.g. Capture %s – 19 Oct" % letter)
        self.label_edit.setFixedWidth(190)
        self.path_edit = QtWidgets.QLineEdit()
        self.path_edit.setReadOnly(True)
        self.path_edit.setPlaceholderText("No file chosen (.ptm or .rti)")
        self.button = QtWidgets.QPushButton("Choose file…")
        for w in (tag, self.label_edit, self.path_edit, self.button):
            layout.addWidget(w)


class RtiCompareWindow(QtWidgets.QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APPNAME)
        self.settings = QtCore.QSettings()
        self.images = [None, None]
        self.paths = ["", ""]
        self.workers = []
        self.mode = "side"
        self.align = dict(NO_ALIGNMENT)
        self._syncing = False

        self._build_canvases()
        self._build_toolbar()
        self._build_align_dock()
        self._build_menus()
        self.statusBar().showMessage(
            "Drag: pan  ·  Scroll wheel: zoom  ·  Ctrl/⌘ + drag: move light (centre = from above, edge = raking light)"
            "  ·  Curtain: drag the handle or use ← →")
        self._restore_settings()
        self.set_mode(self.mode, force=True)

    # ------------------------------------------------------------------ UI

    def _build_canvases(self):
        canvases, self.uses_gpu, self.renderer_name = make_canvases(["A", "B", "curtain"])
        self.canvas_a, self.canvas_b, self.canvas_c = canvases
        side = QtWidgets.QSplitter()
        side.addWidget(self.canvas_a)
        side.addWidget(self.canvas_b)
        side.setHandleWidth(4)
        self.stack = QtWidgets.QStackedWidget()
        self.stack.addWidget(side)
        self.stack.addWidget(self.canvas_c)
        self.setCentralWidget(self.stack)

        for canvas in self.canvases():
            canvas.viewChanged.connect(lambda c=canvas: self.on_view_changed(c))
            canvas.lightChanged.connect(lambda c=canvas: self.on_light_changed(c))
            canvas.fileDropped.connect(self.load_file)
        self.canvas_c.splitChanged.connect(lambda s: self.settings.setValue("split", s))

    def canvases(self):
        return [self.canvas_a, self.canvas_b, self.canvas_c]

    def active_canvases(self):
        return [self.canvas_c] if self.mode == "curtain" else [self.canvas_a, self.canvas_b]

    def _build_toolbar(self):
        bar = QtWidgets.QWidget()
        grid = QtWidgets.QVBoxLayout(bar)
        grid.setContentsMargins(8, 6, 8, 6)

        self.sources = [SourceRow("A", "#6fb7ff"), SourceRow("B", "#ffb36f")]
        for i, row in enumerate(self.sources):
            row.button.clicked.connect(lambda _, i=i: self.choose_file(i))
            row.label_edit.textChanged.connect(lambda text, i=i: self.on_label_changed(i, text))
            grid.addWidget(row)

        controls = QtWidgets.QHBoxLayout()
        self.btn_side = QtWidgets.QPushButton("Side by side", checkable=True)
        self.btn_curtain = QtWidgets.QPushButton("Curtain", checkable=True)
        group = QtWidgets.QButtonGroup(self)
        group.addButton(self.btn_side)
        group.addButton(self.btn_curtain)
        self.btn_side.clicked.connect(lambda: self.set_mode("side"))
        self.btn_curtain.clicked.connect(lambda: self.set_mode("curtain"))
        self.chk_link_view = QtWidgets.QCheckBox("Link view", checked=True)
        self.chk_link_light = QtWidgets.QCheckBox("Link light", checked=True)
        self.chk_link_view.toggled.connect(lambda on: on and self.on_view_changed(self._last_view or self.canvas_a))
        self.chk_link_light.toggled.connect(lambda on: on and self.on_light_changed(self._last_light or self.canvas_a))
        self._last_view = self._last_light = None
        btn_reset_view = QtWidgets.QPushButton("Reset view")
        btn_reset_view.clicked.connect(self.reset_view)
        btn_reset_light = QtWidgets.QPushButton("Reset light")
        btn_reset_light.clicked.connect(lambda: self.set_light_all(DEFAULT_LIGHT))
        for w in (self.btn_side, self.btn_curtain):
            controls.addWidget(w)
        controls.addSpacing(16)
        for w in (self.chk_link_view, self.chk_link_light, btn_reset_view, btn_reset_light):
            controls.addWidget(w)
        controls.addSpacing(16)

        controls.addWidget(QtWidgets.QLabel("Raking light from"))
        for direction in ("top", "right", "bottom", "left"):
            b = QtWidgets.QPushButton(direction.capitalize())
            b.setToolTip("Light from the %s" % direction)
            b.clicked.connect(lambda _, d=direction: self.apply_preset(d))
            controls.addWidget(b)
        controls.addWidget(QtWidgets.QLabel("at"))
        self.elevation = QtWidgets.QComboBox()
        for deg in (5, 10, 15, 20, 30, 45):
            self.elevation.addItem("%d°" % deg, deg)
        self.elevation.setCurrentIndex(2)
        self.elevation.setToolTip("Elevation of the light above the surface")
        controls.addWidget(self.elevation)
        b = QtWidgets.QPushButton("Overhead")
        b.setToolTip("Light straight from above")
        b.clicked.connect(lambda: self.apply_preset("overhead"))
        controls.addWidget(b)
        controls.addSpacing(16)

        self.btn_align = QtWidgets.QPushButton("Align B…", checkable=True)
        self.btn_align.toggled.connect(lambda on: self.align_dock.setVisible(on))
        btn_shot = QtWidgets.QPushButton("Screenshot (PNG)")
        btn_shot.clicked.connect(self.screenshot)
        controls.addWidget(self.btn_align)
        controls.addWidget(btn_shot)
        controls.addStretch(1)
        grid.addLayout(controls)

        toolbar = QtWidgets.QToolBar("Controls")
        toolbar.setMovable(False)
        toolbar.addWidget(bar)
        self.addToolBar(QtCore.Qt.TopToolBarArea, toolbar)

        renderer = QtWidgets.QLabel("Graphics card" if self.uses_gpu else "No graphics card: slower light")
        renderer.setToolTip("The light is calculated by the %s.\n%s" % (
            "graphics card" if self.uses_gpu else "processor", self.renderer_name))
        self.statusBar().addPermanentWidget(renderer)

    def _build_align_dock(self):
        self.align_dock = QtWidgets.QDockWidget("Align capture B", self)
        self.align_dock.setFeatures(QtWidgets.QDockWidget.DockWidgetClosable)
        panel = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(panel)
        self.align_inputs = {}
        specs = [("dx", "Shift →", "px", -100000, 100000, 1, 0),
                 ("dy", "Shift ↓", "px", -100000, 100000, 1, 0),
                 ("scale", "Scale", "%", 1, 1000, 0.1, 2),
                 ("rotation", "Rotation", "°", -360, 360, 0.1, 2)]
        for key, label, suffix, lo, hi, step, decimals in specs:
            box = QtWidgets.QDoubleSpinBox()
            box.setRange(lo, hi)
            box.setSingleStep(step)
            box.setDecimals(decimals)
            box.setSuffix(" " + suffix)
            box.setKeyboardTracking(False)
            box.valueChanged.connect(self.on_align_input)
            form.addRow(label, box)
            self.align_inputs[key] = box
        reset = QtWidgets.QPushButton("Reset alignment")
        reset.clicked.connect(lambda: self.write_align(NO_ALIGNMENT) or self.on_align_input())
        form.addRow(reset)
        hint = QtWidgets.QLabel(
            "Tip: switch to <b>Curtain</b> and move the handle over a sharp detail. "
            "Click in a field and use the arrow keys ↑ ↓ to adjust in small steps. "
            "Pixels are image pixels of capture A. The alignment is remembered per pair of files.")
        hint.setWordWrap(True)
        form.addRow(hint)
        self.align_dock.setWidget(panel)
        self.addDockWidget(QtCore.Qt.RightDockWidgetArea, self.align_dock)
        self.align_dock.hide()
        self.align_dock.visibilityChanged.connect(lambda v: self.btn_align.setChecked(v))

    def _build_menus(self):
        m = self.menuBar().addMenu("&File")
        m.addAction("Open capture &A…", lambda: self.choose_file(0), "Ctrl+1")
        m.addAction("Open capture &B…", lambda: self.choose_file(1), "Ctrl+2")
        m.addSeparator()
        m.addAction("&Screenshot (PNG)…", self.screenshot, "Ctrl+S")
        m.addSeparator()
        m.addAction("&Quit", self.close, "Ctrl+Q")

        m = self.menuBar().addMenu("&View")
        m.addAction("&Side by side", lambda: self.set_mode("side"), "Ctrl+D")
        m.addAction("&Curtain", lambda: self.set_mode("curtain"), "Ctrl+K")
        m.addAction("&Reset view", self.reset_view, "Ctrl+0")
        m.addSeparator()
        self.act_flip = m.addAction("Files are stored bottom-up (flip vertically)")
        self.act_flip.setCheckable(True)
        self.act_flip.setChecked(True)
        self.act_flip.setToolTip("PTM and RTI files store the bottom row first. "
                                 "Switch off if your captures appear upside down.")
        self.act_flip.toggled.connect(self.reload_all)

        m = self.menuBar().addMenu("&Help")
        m.addAction("How to use", self.show_help)

    # ------------------------------------------------------------------ files

    def choose_file(self, index):
        start = self.paths[index] or self.paths[1 - index] or self.settings.value("lastDir", "")
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Choose capture %s" % "AB"[index], start, FILE_FILTER)
        if path:
            self.load_file(index, path)

    def load_file(self, index, path):
        self.paths[index] = path
        self.settings.setValue("lastDir", os.path.dirname(path))
        self.settings.setValue("path%s" % "AB"[index], path)
        row = self.sources[index]
        row.path_edit.setText(path)
        row.path_edit.setToolTip(path)
        if not row.label_edit.text():
            row.label_edit.setText(os.path.splitext(os.path.basename(path))[0])
        self.images[index] = None
        self._set_layers()
        for canvas in self._canvases_showing(index):
            canvas.set_status("Loading %s…" % os.path.basename(path))
        worker = LoadWorker(index, path, self.act_flip.isChecked(), self)
        worker.loaded.connect(self.on_loaded)
        worker.failed.connect(self.on_failed)
        worker.finished.connect(lambda w=worker: self.workers.remove(w) if w in self.workers else None)
        self.workers.append(worker)
        worker.start()

    def reload_all(self):
        for i, path in enumerate(self.paths):
            if path:
                self.load_file(i, path)

    def _canvases_showing(self, index):
        return [self.canvas_a if index == 0 else self.canvas_b, self.canvas_c]

    def on_loaded(self, index, image):
        if image.path != self.paths[index]:
            return  # a newer file was chosen meanwhile
        self.images[index] = image
        for canvas in self._canvases_showing(index):
            canvas.set_status("")
        self.restore_alignment()
        first = not any(c.fitted for c in self.canvases())
        self._set_layers()
        if first or self.images[1 - index] is None:
            self.reset_view()
        self.sources[index].path_edit.setToolTip("%s\n%s, %d × %d px" % (image.path, image.kind, image.width, image.height))

    def on_failed(self, index, message):
        for canvas in self._canvases_showing(index):
            canvas.set_status("%s: %s" % ("AB"[index], message), error=True)

    def _set_layers(self):
        """(Re)build the layers on all canvases from the loaded images and alignment."""
        labels = [row.label_edit.text() or "AB"[i] for i, row in enumerate(self.sources)]
        for canvas in self.canvases():
            for i, image in enumerate(self.images):
                old = canvas.layers[i]
                if image is None:
                    canvas.set_layer(i, None)
                    continue
                layer = old if old is not None and old.image is image else Layer(image)
                layer.label = labels[i]
                if i == 1:
                    layer.to_ref = self.alignment_transform()
                canvas.set_layer(i, layer)

    def on_label_changed(self, index, text):
        for canvas in self.canvases():
            if canvas.layers[index] is not None:
                canvas.layers[index].label = text or "AB"[index]
                canvas.update()
        self.settings.setValue("label%s" % "AB"[index], text)

    # ------------------------------------------------------------------ alignment

    def alignment_transform(self):
        """B pixels -> A pixels: scale and rotate around B's centre, then shift."""
        a, b = self.images
        if a is None or b is None:
            return QtGui.QTransform()
        base_scale = a.width / b.width  # different resolution: make B as wide as A
        s = base_scale * self.align["scale"] / 100.0
        t = QtGui.QTransform()
        t.translate(a.width / 2 + self.align["dx"], a.height / 2 + self.align["dy"])
        t.rotate(self.align["rotation"])
        t.scale(s, s)
        t.translate(-b.width / 2, -b.height / 2)
        return t

    def pair_key(self):
        return " | ".join(self.paths)

    def read_align(self):
        return {k: float(box.value()) for k, box in self.align_inputs.items()}

    def write_align(self, align):
        for k, box in self.align_inputs.items():
            box.blockSignals(True)
            box.setValue(align[k])
            box.blockSignals(False)

    def on_align_input(self):
        self.align = self.read_align()
        alignments = self._alignments()
        alignments[self.pair_key()] = self.align
        self.settings.setValue("alignments", json.dumps(alignments))
        self._set_layers()

    def _alignments(self):
        try:
            return json.loads(self.settings.value("alignments", "{}") or "{}")
        except ValueError:
            return {}

    def restore_alignment(self):
        self.align = dict(NO_ALIGNMENT, **self._alignments().get(self.pair_key(), {}))
        self.write_align(self.align)

    # ------------------------------------------------------------------ modes, view, light

    def set_mode(self, mode, force=False):
        if mode == self.mode and not force:
            return
        # take view and light along to the other mode
        src = self.active_canvases()[0] if not force else None
        self.mode = mode
        curtain = mode == "curtain"
        self.stack.setCurrentIndex(1 if curtain else 0)
        self.btn_side.setChecked(not curtain)
        self.btn_curtain.setChecked(curtain)
        self.chk_link_view.setEnabled(not curtain)   # one viewer: always linked
        self.chk_link_light.setEnabled(not curtain)
        self.settings.setValue("mode", mode)
        if src is not None and src.fitted:
            for canvas in self.active_canvases():
                canvas.set_view(src.get_view())
                canvas.set_light(src.light)
        if curtain:
            self.canvas_c.setFocus()

    def on_view_changed(self, source):
        self._last_view = source
        if self._syncing or source is self.canvas_c or not self.chk_link_view.isChecked():
            return
        self._syncing = True
        other = self.canvas_b if source is self.canvas_a else self.canvas_a
        other.set_view(source.get_view())
        self._syncing = False

    def on_light_changed(self, source):
        self._last_light = source
        if source is self.canvas_c or not self.chk_link_light.isChecked():
            return
        other = self.canvas_b if source is self.canvas_a else self.canvas_a
        other.draft = source.draft
        other.set_light(source.light)

    def set_light_all(self, light):
        for canvas in self.canvases():
            canvas.set_light(light)

    def apply_preset(self, direction):
        self.set_light_all(preset_light(direction, self.elevation.currentData()))

    def reset_view(self):
        for canvas in self.canvases():
            canvas.fitted = False
            canvas.fit_view()

    # ------------------------------------------------------------------ screenshot

    def screenshot(self):
        if any(img is None for img in self.images):
            QtWidgets.QMessageBox.information(self, APPNAME, "Load both captures (A and B) first.")
            return
        if self.mode == "curtain":
            shots = [self.canvas_c.capture(0), self.canvas_c.capture(1)]
            lights = [self.canvas_c.light] * 2
        else:
            shots = [self.canvas_a.capture(0), self.canvas_b.capture(1)]
            lights = [self.canvas_a.light, self.canvas_b.light]
        labels = [row.label_edit.text() or "AB"[i] for i, row in enumerate(self.sources)]
        out = compose_screenshot(shots, labels, lights,
                                 describe_alignment(self.align) if is_aligned(self.align) else "")
        name = "rti-compare_%s.png" % datetime.now().strftime("%Y-%m-%d_%H%M")
        folder = self.settings.value("screenshotDir", "") or os.path.dirname(self.paths[0])
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Save screenshot", os.path.join(folder, name), "PNG image (*.png)")
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
        if out.save(path, "PNG"):
            self.settings.setValue("screenshotDir", os.path.dirname(path))
            self.statusBar().showMessage("Screenshot saved: " + path, 8000)
        else:
            QtWidgets.QMessageBox.warning(self, APPNAME, "Could not save the screenshot to\n" + path)

    # ------------------------------------------------------------------ help

    def show_help(self):
        QtWidgets.QMessageBox.information(self, "How to use", (
            "1. Click 'Choose file…' at A and at B and pick a .ptm or .rti file\n"
            "   (or drag a file onto the left/right picture).\n"
            "2. Choose 'Side by side' or 'Curtain'.\n\n"
            "Drag: pan\nScroll wheel: zoom around the mouse\n"
            "Ctrl + drag (Mac: ⌘ + drag): light direction; centre = from above, edge = raking light\n"
            "Curtain: drag the white handle, or use the arrow keys (Shift = bigger steps)\n\n"
            "Link view / Link light: A and B move and are lit together.\n"
            "Raking light from …: fixed light directions, to compare exactly the same light.\n"
            "Align B…: shift, scale or rotate B if the captures don't line up. Check with the curtain.\n"
            "Screenshot: A and B next to each other with labels, light, alignment and date.\n\n"
            "If your captures appear upside down: menu View → 'Files are stored bottom-up'."))

    # ------------------------------------------------------------------ settings

    def _restore_settings(self):
        geometry = self.settings.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        else:
            self.resize(1400, 850)
        self.mode = self.settings.value("mode", "side")
        if self.mode not in ("side", "curtain"):
            self.mode = "side"
        try:
            self.canvas_c.split = float(self.settings.value("split", 0.5))
        except (TypeError, ValueError):
            pass
        for i, row in enumerate(self.sources):
            row.label_edit.setText(self.settings.value("label%s" % "AB"[i], "") or "")

    def restore_last_files(self):
        for i in range(2):
            path = self.settings.value("path%s" % "AB"[i], "")
            if path and os.path.isfile(path):
                self.load_file(i, path)

    def closeEvent(self, e):
        self.settings.setValue("geometry", self.saveGeometry())
        for worker in list(self.workers):
            worker.wait(5000)
        if self.uses_gpu:
            for canvas in self.canvases():
                canvas.hide()  # no more drawing
            next((c for c in self.canvases() if c.gl is not None), self.canvas_a).release_graphics()
        super().closeEvent(e)


def compose_screenshot(shots, labels, lights, footer=""):
    """A and B next to each other in one image, with labels, light direction and date."""
    w = max(s.width() for s in shots)
    h = max(s.height() for s in shots)
    unit = max(12, round(w / 60))
    gap = round(unit / 2)
    footer_h = round(unit * 3.2)
    out = QtGui.QImage(len(shots) * w + (len(shots) - 1) * gap, h + footer_h, QtGui.QImage.Format_RGB32)
    out.fill(QtGui.QColor("#111111"))
    p = QtGui.QPainter(out)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setRenderHint(QtGui.QPainter.TextAntialiasing)
    for i, (shot, label, light) in enumerate(zip(shots, labels, lights)):
        x = i * (w + gap)
        p.drawImage(x, 0, shot)
        font = QtGui.QFont()
        font.setPixelSize(unit)
        font.setWeight(QtGui.QFont.DemiBold)
        p.setFont(font)
        pad = round(unit * 0.4)
        tw = QtGui.QFontMetrics(font).horizontalAdvance(label)
        box = QtCore.QRect(x + pad, pad, tw + 2 * pad, round(unit * 1.5))
        p.fillRect(box, QtGui.QColor(0, 0, 0, 150))
        p.setPen(QtCore.Qt.white)
        p.drawText(box, QtCore.Qt.AlignCenter, label)
        elevation, azimuth = describe_light(light)
        font.setPixelSize(round(unit * 0.85))
        font.setWeight(QtGui.QFont.Normal)
        p.setFont(font)
        p.setPen(QtGui.QColor("#e8e8e8"))
        p.drawText(QtCore.QPointF(x + pad, h + unit * 1.3),
                   "%s — light: elevation %d°, direction %d°" % (label, elevation, azimuth))
    font = QtGui.QFont()
    font.setPixelSize(round(unit * 0.7))
    p.setFont(font)
    p.setPen(QtGui.QColor("#9a9a9a"))
    stamp = datetime.now().strftime("%d/%m/%Y, %H:%M:%S")
    p.drawText(QtCore.QPointF(unit * 0.4, h + unit * 2.6),
               "RTI Compare · %s%s" % (stamp, " · " + footer if footer else ""))
    p.end()
    return out


def selftest(paths):
    """Used by the automatic builds: load and render the given files, draw the window, exit.

    Exit code 0 = everything works. No window is shown.
    """
    win = RtiCompareWindow()
    win.resize(1200, 800)
    win.images = [load_rti(os.path.abspath(p)) for p in paths[:2]]
    win.paths = [os.path.abspath(p) for p in paths[:2]]
    win._set_layers()
    for mode in ("side", "curtain"):
        win.set_mode(mode)
        win.reset_view()
        win.grab()
    for image in win.images:
        image.render((0.3, 0.4), step=4)
    return 0


def main():
    if "--selftest" in sys.argv:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    QtCore.QSettings.setDefaultFormat(QtCore.QSettings.IniFormat)
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_EnableHighDpiScaling, True)
    QtWidgets.QApplication.setAttribute(QtCore.Qt.AA_UseHighDpiPixmaps, True)
    rti_gpu.setup_before_app()
    app = QtWidgets.QApplication(sys.argv)
    app.setOrganizationName("sidebysideviewer")
    app.setApplicationName(APPNAME)
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if "--selftest" in sys.argv:
        try:
            sys.exit(selftest(args))
        except Exception:
            sys.exit(1)
    win = RtiCompareWindow()
    if args:
        for i, path in enumerate(args[:2]):
            win.load_file(i, os.path.abspath(path))
    else:
        win.restore_last_files()
    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
