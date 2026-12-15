#!/usr/bin/env python3

"""Canvas that shows one or two RTI captures with pan, zoom, light control and an optional curtain.

Not intended as a script. Used by rti_compare.py.

Ported from the web tool "RTI Compare" (viewer.js, light.js, curtain.js):
    drag                      pan
    scroll wheel              zoom around the mouse
    Ctrl/Cmd + click or drag  light direction (centre = from above, edge = raking light)
    drag curtain handle       move the curtain (also with the arrow keys)

Coordinates: the "reference" image is capture A (or B if only B is loaded). The camera
(centre + zoom) is expressed in reference pixels. Capture B is placed on A through its
alignment transform (B pixels -> A pixels), so a curtain and linked views stay aligned.

Two versions with the same behaviour, see make_canvas():
    GpuCanvas  relights on the graphics card (rti_gpu.py): full resolution while dragging the light
    CpuCanvas  relights with numpy: works everywhere, coarser while dragging the light
"""
# SPDX-License-Identifier: GPL-3.0-or-later

import math

from PyQt5 import QtCore, QtGui, QtWidgets

import rti_gpu

DEFAULT_LIGHT = (0.5, 0.5)  # same starting light as the OpenLIME exports
MAX_ZOOM = 16.0
SQUARE_PIXELS_FROM = 2.0  # from this magnification, show image pixels as squares


def describe_light(light):
    """(elevation, direction) in degrees. Direction 0 = from the top, clockwise."""
    x, y = light
    z = math.sqrt(max(0.0, 1 - x * x - y * y))
    elevation = round(math.degrees(math.asin(min(1.0, z))))
    azimuth = round(math.degrees(math.atan2(x, y))) % 360
    return elevation, azimuth


def preset_light(direction, elevation_deg):
    """Raking light from 'top', 'right', 'bottom', 'left' at an elevation; anything else = overhead."""
    r = math.cos(math.radians(elevation_deg))
    return {"top": (0.0, r), "right": (r, 0.0), "bottom": (0.0, -r), "left": (-r, 0.0)}.get(direction, (0.0, 0.0))


def is_light_modifier(modifiers):
    # On macOS Qt reports Cmd as ControlModifier and Ctrl as MetaModifier: accept both.
    return bool(modifiers & (QtCore.Qt.ControlModifier | QtCore.Qt.MetaModifier))


class Layer:
    """One capture on a canvas, with a render cache."""

    def __init__(self, image, label=""):
        self.image = image
        self.label = label
        self.to_ref = QtGui.QTransform()  # image pixels -> reference pixels
        self.cache = None                 # (key, QRect region in image pixels, step, QImage)

    def invalidate(self):
        self.cache = None


class RtiCanvas:
    """Shows layers[0] (A) and/or layers[1] (B). Base of CpuCanvas and GpuCanvas.

    show: 'A', 'B' or 'curtain' (A left of the handle, B right of it).
    """

    viewChanged = QtCore.pyqtSignal()       # pan/zoom changed by the user
    lightChanged = QtCore.pyqtSignal()      # light changed by the user
    splitChanged = QtCore.pyqtSignal(float)
    fileDropped = QtCore.pyqtSignal(int, str)  # 0 = A, 1 = B

    def __init__(self, show="A", parent=None):
        super().__init__(parent)
        self.show = show
        self.layers = [None, None]
        self.light = DEFAULT_LIGHT
        self.split = 0.5
        self.center = QtCore.QPointF(0, 0)  # reference pixels at the widget centre
        self.zoom = 1.0                     # screen pixels per reference pixel
        self.fitted = False
        self.status = ""
        self.status_is_error = False
        self.draft = False                  # faster, coarser rendering while dragging the light

        self._drag = None                   # 'pan', 'light', 'split'
        self._last_pos = None

        self.setMouseTracking(True)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        self.setAcceptDrops(True)
        self.setMinimumSize(200, 200)
        self.setAttribute(QtCore.Qt.WA_OpaquePaintEvent)

        self._full_render_timer = QtCore.QTimer(self, singleShot=True, interval=120)
        self._full_render_timer.timeout.connect(self._end_draft)

    # ------------------------------------------------------------------ content

    def set_layer(self, index, layer):
        self.layers[index] = layer
        self.update()

    def set_status(self, text, error=False):
        self.status = text
        self.status_is_error = error
        self.update()

    def visible_layers(self):
        """[(index, layer)] drawn in the current mode."""
        wanted = {"A": [0], "B": [1], "curtain": [0, 1]}[self.show]
        return [(i, self.layers[i]) for i in wanted if self.layers[i] is not None]

    def reference_size(self):
        for layer in self.layers:
            if layer is not None:
                return layer.image.width, layer.image.height
        return None

    # ------------------------------------------------------------------ camera

    def fit_view(self):
        size = self.reference_size()
        if not size or self.width() < 2:
            return
        w, h = size
        self.zoom = 0.98 * min(self.width() / w, self.height() / h)
        self.center = QtCore.QPointF(w / 2, h / 2)
        self.fitted = True
        self.update()

    def get_view(self):
        return (self.center.x(), self.center.y(), self.zoom)

    def set_view(self, view):
        if view is None:
            return
        self.center = QtCore.QPointF(view[0], view[1])
        self.zoom = view[2]
        self.fitted = True
        self.update()

    def ref_to_screen(self):
        t = QtGui.QTransform()
        t.translate(self.width() / 2, self.height() / 2)
        t.scale(self.zoom, self.zoom)
        t.translate(-self.center.x(), -self.center.y())
        return t

    def zoom_at(self, factor, pos):
        size = self.reference_size()
        if not size:
            return
        fit = min(self.width() / size[0], self.height() / size[1])
        new_zoom = max(fit * 0.1, min(MAX_ZOOM, self.zoom * factor))
        inv, _ = self.ref_to_screen().inverted()
        anchor = inv.map(QtCore.QPointF(pos))
        self.zoom = new_zoom
        # keep the reference point under the mouse in place
        self.center = anchor - (QtCore.QPointF(pos) - QtCore.QPointF(self.width() / 2, self.height() / 2)) / self.zoom
        self.update()
        self.viewChanged.emit()

    # ------------------------------------------------------------------ light

    def set_light(self, light):
        self.light = (float(light[0]), float(light[1]))
        self.update()

    def pointer_to_light(self, pos):
        r = min(self.width(), self.height()) / 2
        x = (pos.x() - self.width() / 2) / r
        y = -(pos.y() - self.height() / 2) / r  # screen y goes down, light y goes up
        length = math.hypot(x, y)
        if length > 0.995:  # stay just inside the edge, otherwise height is exactly 0
            x, y = x * 0.995 / length, y * 0.995 / length
        return (x, y)

    def _end_draft(self):
        if self.draft and self._drag != "light":
            self.draft = False
            self.update()

    # ------------------------------------------------------------------ rendering

    def _render_layer(self, layer, needed_rect, step):
        """QImage plus the image-pixel rect it covers, using the cache when possible."""
        key = (round(self.light[0], 4), round(self.light[1], 4))
        if layer.cache:
            c_key, c_rect, c_step, c_img = layer.cache
            if c_key == key and c_step == step and c_rect.contains(needed_rect):
                return c_rect, c_img
        # render a margin around the visible part, so small pans reuse the cache
        # (not while dragging the light: then every picture is used only once)
        mx, my = (step, step) if self.draft else \
            (needed_rect.width() // 4 + step, needed_rect.height() // 4 + step)
        rect = needed_rect.adjusted(-mx, -my, mx, my).intersected(
            QtCore.QRect(0, 0, layer.image.width, layer.image.height))
        # align to the step grid
        x0 = (rect.left() // step) * step
        y0 = (rect.top() // step) * step
        arr = layer.image.render(self.light, x0, y0, rect.right() + 1, rect.bottom() + 1, step)
        h, w = arr.shape[:2]
        qimg = QtGui.QImage(arr.data, w, h, 3 * w, QtGui.QImage.Format_RGB888).copy()
        covered = QtCore.QRect(x0, y0, min(w * step, layer.image.width - x0), min(h * step, layer.image.height - y0))
        layer.cache = (key, covered, step, qimg)
        return covered, qimg

    def placed_layers(self, only=None):
        """[(layer, clip, to_screen, scale)] to draw. only: None, 0 or 1 (then without curtain).

        clip: part of the widget (QRect) the layer may cover.
        to_screen: image pixels -> widget pixels. scale: widget pixels per image pixel.
        """
        placed = []
        ref_to_screen = self.ref_to_screen()
        for index, layer in self.visible_layers():
            if only is not None and index != only:
                continue
            clip = self.rect()
            if self.show == "curtain" and only is None:
                split_x = round(self.split * self.width())
                clip = QtCore.QRect(0, 0, split_x, self.height()) if index == 0 else \
                    QtCore.QRect(split_x, 0, self.width() - split_x, self.height())
            to_screen = layer.to_ref * ref_to_screen
            if clip.width() <= 0 or not to_screen.isInvertible():
                continue
            # screen pixels per image pixel along x (includes alignment scale)
            p0, p1 = to_screen.map(QtCore.QPointF(0, 0)), to_screen.map(QtCore.QPointF(1, 0))
            placed.append((layer, clip, to_screen, math.hypot(p1.x() - p0.x(), p1.y() - p0.y())))
        return placed

    def paint_with_numpy(self, painter, layer, clip, to_screen, scale):
        """Draw one placed layer without the graphics card."""
        from_screen, _ = to_screen.inverted()
        needed = from_screen.mapRect(QtCore.QRectF(self.rect())).toAlignedRect().intersected(
            QtCore.QRect(0, 0, layer.image.width, layer.image.height))
        if needed.isEmpty():
            return
        step = max(1, int(1.0 / scale)) if scale > 0 else 1
        if self.draft:
            step *= 3
        rect, qimg = self._render_layer(layer, needed, step)
        painter.save()
        painter.setClipRect(clip)
        painter.setTransform(to_screen)
        painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, scale < SQUARE_PIXELS_FROM)
        painter.drawImage(QtCore.QRectF(rect), qimg)
        painter.restore()

    def _paint_overlays(self, painter):
        font = painter.font()
        font.setPointSizeF(10)
        painter.setFont(font)
        fm = QtGui.QFontMetrics(font)

        def tag(text, right=False):
            if not text:
                return
            w = fm.horizontalAdvance(text) + 16
            x = self.width() - w - 8 if right else 8
            painter.fillRect(QtCore.QRect(x, 8, w, fm.height() + 8), QtGui.QColor(0, 0, 0, 160))
            painter.setPen(QtCore.Qt.white)
            painter.drawText(QtCore.QRect(x, 8, w, fm.height() + 8), QtCore.Qt.AlignCenter, text)

        labels = [(i, l.label) for i, l in self.visible_layers()]
        for i, text in labels:
            tag(text, right=(self.show == "curtain" and i == 1))

        if self.show == "curtain" and self.reference_size():
            x = round(self.split * self.width())
            painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 220), 2))
            painter.drawLine(x, 0, x, self.height())
            knob = QtCore.QRectF(x - 18, self.height() / 2 - 14, 36, 28)
            painter.setBrush(QtGui.QColor(255, 255, 255, 230))
            painter.setPen(QtCore.Qt.NoPen)
            painter.drawRoundedRect(knob, 14, 14)
            painter.setPen(QtCore.Qt.black)
            painter.drawText(knob, QtCore.Qt.AlignCenter, "◀▶")

        if self.reference_size():
            # light ball: a highlight where the light comes from
            x, y = self.light
            d = 46
            box = QtCore.QRectF(10, self.height() - d - 30, d, d)
            hx, hy = box.center().x() + x * d / 2, box.center().y() - y * d / 2
            grad = QtGui.QRadialGradient(QtCore.QPointF(hx, hy), d * 0.9)
            grad.setColorAt(0.0, QtGui.QColor("#ffffff"))
            grad.setColorAt(0.12, QtGui.QColor("#d9d9d9"))
            grad.setColorAt(0.45, QtGui.QColor("#6d6d6d"))
            grad.setColorAt(0.8, QtGui.QColor("#1d1d1d"))
            painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 90), 1))
            painter.setBrush(QtGui.QBrush(grad))
            painter.drawEllipse(box)
            painter.setBrush(QtGui.QColor("#ffcc33"))
            painter.setPen(QtCore.Qt.NoPen)
            painter.drawEllipse(QtCore.QPointF(hx, hy), 3, 3)
            elevation, azimuth = describe_light(self.light)
            text = "elevation %d° · direction %d°" % (elevation, azimuth)
            painter.setPen(QtCore.Qt.white)
            painter.drawText(QtCore.QPointF(10, self.height() - 12), text)

        if self._drag == "light":
            # guide circle: the whole hemisphere of light directions
            r = min(self.width(), self.height()) / 2
            c = QtCore.QPointF(self.width() / 2, self.height() / 2)
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(QtGui.QPen(QtGui.QColor(255, 204, 51, 160), 1, QtCore.Qt.DashLine))
            painter.drawEllipse(c, r, r)
            painter.setBrush(QtGui.QColor("#ffcc33"))
            painter.drawEllipse(c + QtCore.QPointF(self.light[0] * r, -self.light[1] * r), 6, 6)

        if self.status:
            painter.setPen(QtGui.QColor("#ff8080") if self.status_is_error else QtCore.Qt.white)
            rect = self.rect().adjusted(40, 40, -40, -40)
            painter.drawText(rect, QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap, self.status)
        elif not self.reference_size():
            painter.setPen(QtGui.QColor("#9a9a9a"))
            painter.drawText(self.rect(), QtCore.Qt.AlignCenter,
                             "Choose a .ptm or .rti file above,\nor drop one here.")

    # ------------------------------------------------------------------ mouse & keys

    def _near_handle(self, pos):
        return self.show == "curtain" and abs(pos.x() - self.split * self.width()) < 12

    def mousePressEvent(self, e):
        if e.button() != QtCore.Qt.LeftButton:
            return
        self._last_pos = e.pos()
        if is_light_modifier(e.modifiers()):
            self._drag = "light"
            self.draft = True
            self.light = self.pointer_to_light(e.pos())
            self.lightChanged.emit()
            self.update()
        elif self._near_handle(e.pos()):
            self._drag = "split"
        else:
            self._drag = "pan"
            self.setCursor(QtCore.Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._drag == "light":
            self.light = self.pointer_to_light(e.pos())
            self.lightChanged.emit()
            self.update()
        elif self._drag == "split":
            self.set_split(e.pos().x() / max(1, self.width()))
        elif self._drag == "pan":
            delta = e.pos() - self._last_pos
            self._last_pos = e.pos()
            self.center -= QtCore.QPointF(delta) / self.zoom
            self.update()
            self.viewChanged.emit()
        else:
            if is_light_modifier(e.modifiers()):
                self.setCursor(QtCore.Qt.CrossCursor)
            elif self._near_handle(e.pos()):
                self.setCursor(QtCore.Qt.SplitHCursor)
            else:
                self.setCursor(QtCore.Qt.OpenHandCursor)

    def mouseReleaseEvent(self, e):
        was_light = self._drag == "light"
        self._drag = None
        self.setCursor(QtCore.Qt.OpenHandCursor)
        if was_light:
            self.draft = False
            self.lightChanged.emit()
            self.update()

    def wheelEvent(self, e):
        steps = e.angleDelta().y() / 120.0
        if steps:
            self.zoom_at(1.2 ** steps, e.pos())

    def set_split(self, split):
        self.split = min(1.0, max(0.0, split))
        self.update()
        self.splitChanged.emit(self.split)

    def keyPressEvent(self, e):
        if self.show == "curtain" and e.key() in (QtCore.Qt.Key_Left, QtCore.Qt.Key_Right):
            step = 0.1 if e.modifiers() & QtCore.Qt.ShiftModifier else 0.01
            self.set_split(self.split + (step if e.key() == QtCore.Qt.Key_Right else -step))
        elif is_light_modifier(e.modifiers()):
            self.setCursor(QtCore.Qt.CrossCursor)
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if not is_light_modifier(e.modifiers()) and self._drag is None:
            self.setCursor(QtCore.Qt.OpenHandCursor)
        super().keyReleaseEvent(e)

    def contextMenuEvent(self, e):
        e.accept()  # Ctrl + click on a Mac is a right click: don't open a menu

    def resizeEvent(self, e):
        old, new = e.oldSize(), e.size()
        if self.fitted and old.width() > 0 and old.height() > 0:
            # keep the same part of the image visible
            self.zoom *= min(new.width() / old.width(), new.height() / old.height())
        super().resizeEvent(e)

    # ------------------------------------------------------------------ drag & drop of files

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if not urls:
            return
        if len(urls) >= 2:
            self.fileDropped.emit(0, urls[0])
            self.fileDropped.emit(1, urls[1])
        elif self.show == "curtain":
            self.fileDropped.emit(0 if e.pos().x() < self.split * self.width() else 1, urls[0])
        else:
            self.fileDropped.emit(0 if self.show == "A" else 1, urls[0])

    # ------------------------------------------------------------------ screenshot

    def capture(self, only):
        """Capture `only` (0 = A, 1 = B) as the canvas currently shows it, without overlays (QImage)."""
        img = QtGui.QImage(self.size(), QtGui.QImage.Format_RGB32)
        img.fill(QtCore.Qt.black)
        painter = QtGui.QPainter(img)
        draft, self.draft = self.draft, False
        for placed in self.placed_layers(only):
            self.paint_with_numpy(painter, *placed)
        self.draft = draft
        painter.end()
        return img


class CpuCanvas(RtiCanvas, QtWidgets.QWidget):
    """Relights with numpy."""

    def paintEvent(self, event):
        if not self.fitted and self.reference_size():
            self.fit_view()
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtCore.Qt.black)
        try:
            for placed in self.placed_layers():
                self.paint_with_numpy(painter, *placed)
        except MemoryError:
            self.set_status("Not enough memory to draw this view.", True)
        self._paint_overlays(painter)
        painter.end()


class GpuCanvas(RtiCanvas, QtWidgets.QOpenGLWidget):
    """Relights on the graphics card.

    A layer is drawn with numpy as long as its image is still being copied to the graphics
    card, or if it doesn't fit there.
    """

    def __init__(self, show, renderer, parent=None):
        self.renderer = renderer  # shared by all canvases
        self.gl = None
        super().__init__(show, parent)

    def initializeGL(self):
        self.gl = rti_gpu.functions(self.context())

    def _draw(self, placed, width, height, use_scissor):
        """Draw a prepared layer into the current framebuffer of width x height physical pixels."""
        layer, clip, to_screen, scale = placed
        w, h = layer.image.width, layer.image.height
        corners = []
        for x, y in ((0, 0), (w, 0), (0, h), (w, h)):
            p = to_screen.map(QtCore.QPointF(x, y))
            corners.append((2 * p.x() / self.width() - 1, 1 - 2 * p.y() / self.height()))
        scissor = None
        if use_scissor:
            ratio = width / self.width()
            x0, x1 = round(clip.left() * ratio), round((clip.left() + clip.width()) * ratio)
            scissor = (x0, 0, x1 - x0, height)
        self.renderer.draw(self.gl, layer.image, self.light, corners, scale < SQUARE_PIXELS_FROM, scissor)

    def paintGL(self):
        if not self.fitted and self.reference_size():
            self.fit_view()
        self.gl.glClearColor(0.0, 0.0, 0.0, 1.0)
        self.gl.glClear(rti_gpu.GL_COLOR_BUFFER_BIT)
        ratio = self.devicePixelRatioF()
        width, height = round(self.width() * ratio), round(self.height() * ratio)
        with_numpy = []
        for placed in self.placed_layers():
            state = self.renderer.prepare(self.gl, placed[0].image)
            if state == "ready":
                placed[0].invalidate()  # the numpy picture is no longer needed
                self._draw(placed, width, height, self.show == "curtain")
            else:
                with_numpy.append(placed)
                if state == "busy":
                    QtCore.QTimer.singleShot(0, self.update)
        painter = QtGui.QPainter(self)
        try:
            for placed in with_numpy:
                self.paint_with_numpy(painter, *placed)
        except MemoryError:
            self.set_status("Not enough memory to draw this view.", True)
        self._paint_overlays(painter)
        painter.end()

    def capture(self, only):
        placed = self.placed_layers(only)
        if not placed or self.gl is None:
            return super().capture(only)
        ratio = self.devicePixelRatioF()
        width, height = round(self.width() * ratio), round(self.height() * ratio)
        self.makeCurrent()
        try:
            if self.renderer.prepare(self.gl, placed[0][0].image) != "ready":
                return super().capture(only)
            fbo = QtGui.QOpenGLFramebufferObject(width, height)
            fbo.bind()
            self.gl.glViewport(0, 0, width, height)
            self.gl.glClearColor(0.0, 0.0, 0.0, 1.0)
            self.gl.glClear(rti_gpu.GL_COLOR_BUFFER_BIT)
            self._draw(placed[0], width, height, False)
            fbo.release()
            return fbo.toImage().convertToFormat(QtGui.QImage.Format_RGB32)
        finally:
            fbo = None  # destroy it while the context is current
            self.doneCurrent()

    def release_graphics(self):
        if self.gl is not None:
            self.makeCurrent()
            self.renderer.release_all()
            self.doneCurrent()


def make_canvases(shows):
    """(canvases, uses_gpu, description) for e.g. ['A', 'B', 'curtain']."""
    usable, description = rti_gpu.probe()
    if usable:
        renderer = rti_gpu.GpuRenderer()
        return [GpuCanvas(show, renderer) for show in shows], True, description
    return [CpuCanvas(show) for show in shows], False, description
