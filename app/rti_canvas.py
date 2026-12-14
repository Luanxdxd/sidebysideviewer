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
"""
# SPDX-License-Identifier: GPL-3.0-or-later

import math

from PyQt5 import QtCore, QtGui, QtWidgets

import theme

DEFAULT_LIGHT = (0.5, 0.5)  # same starting light as the OpenLIME exports
MAX_ZOOM = 16.0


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


class RtiCanvas(QtWidgets.QWidget):
    """Shows layers[0] (A) and/or layers[1] (B).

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
        mx, my = needed_rect.width() // 4 + step, needed_rect.height() // 4 + step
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

    def paint_layers(self, painter, only=None, split=None):
        """Draw the captures (without overlays). only: None, 0 or 1. split: override the curtain."""
        split = self.split if split is None else split
        ref_to_screen = self.ref_to_screen()
        for index, layer in self.visible_layers():
            if only is not None and index != only:
                continue
            painter.save()
            if self.show == "curtain" and only is None:
                split_x = round(split * self.width())
                clip = QtCore.QRect(0, 0, split_x, self.height()) if index == 0 else \
                    QtCore.QRect(split_x, 0, self.width() - split_x, self.height())
                if clip.width() <= 0:
                    painter.restore()
                    continue
                painter.setClipRect(clip)
            to_screen = layer.to_ref * ref_to_screen
            from_screen, ok = to_screen.inverted()
            if not ok:
                painter.restore()
                continue
            needed = from_screen.mapRect(QtCore.QRectF(self.rect())).toAlignedRect().intersected(
                QtCore.QRect(0, 0, layer.image.width, layer.image.height))
            if needed.isEmpty():
                painter.restore()
                continue
            # screen pixels per image pixel along x (includes alignment scale)
            p0, p1 = to_screen.map(QtCore.QPointF(0, 0)), to_screen.map(QtCore.QPointF(1, 0))
            scale = math.hypot(p1.x() - p0.x(), p1.y() - p0.y())
            step = max(1, int(1.0 / scale)) if scale > 0 else 1
            if self.draft:
                step *= 3
            rect, qimg = self._render_layer(layer, needed, step)
            painter.setTransform(to_screen)
            painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, scale < 2)
            painter.drawImage(QtCore.QRectF(rect), qimg)
            painter.restore()

    def paintEvent(self, event):
        if not self.fitted and self.reference_size():
            self.fit_view()
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor(theme.BG))
        try:
            self.paint_layers(painter)
        except MemoryError:
            self.set_status("Not enough memory to draw this view.", True)
        self._paint_overlays(painter)
        painter.end()

    def _paint_overlays(self, painter):
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        painter.setRenderHint(QtGui.QPainter.TextAntialiasing)
        font = QtGui.QFont(self.font())
        font.setPointSizeF(9.5)
        font.setWeight(QtGui.QFont.DemiBold)
        painter.setFont(font)
        fm = QtGui.QFontMetrics(font)
        card = QtGui.QColor(17, 17, 17, 190)

        def pill(text, color, right=False):
            if not text:
                return
            w = fm.horizontalAdvance(text) + 36
            h = fm.height() + 12
            x = self.width() - w - 12 if right else 12
            rect = QtCore.QRectF(x, 12, w, h)
            painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 30), 1))
            painter.setBrush(card)
            painter.drawRoundedRect(rect, h / 2, h / 2)
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(QtGui.QColor(color))
            painter.drawEllipse(QtCore.QPointF(x + 14, rect.center().y()), 4.5, 4.5)
            painter.setPen(QtGui.QColor(theme.TEXT))
            painter.drawText(rect.adjusted(26, 0, -10, 0), QtCore.Qt.AlignVCenter | QtCore.Qt.AlignLeft, text)

        for i, layer in self.visible_layers():
            pill(layer.label, theme.COLOR_A if i == 0 else theme.COLOR_B,
                 right=(self.show == "curtain" and i == 1))

        if self.show == "curtain" and self.reference_size():
            x = round(self.split * self.width())
            painter.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 90), 4))
            painter.drawLine(x, 0, x, self.height())
            painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 235), 2))
            painter.drawLine(x, 0, x, self.height())
            c = QtCore.QPointF(x, self.height() / 2)
            painter.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 80), 6))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawEllipse(c, 18, 18)
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(QtGui.QColor(theme.ACCENT))
            painter.drawEllipse(c, 18, 18)
            # two small arrows
            painter.setBrush(QtGui.QColor("#111111"))
            for sign in (-1, 1):
                tip = c + QtCore.QPointF(sign * 11, 0)
                painter.drawPolygon(QtGui.QPolygonF([
                    tip, c + QtCore.QPointF(sign * 4, -6), c + QtCore.QPointF(sign * 4, 6)]))

        if self.reference_size():
            # light card: ball with a highlight where the light comes from, plus angles
            x, y = self.light
            d = 40
            elevation, azimuth = describe_light(self.light)
            small = QtGui.QFont(font)
            small.setPointSizeF(8.5)
            small.setWeight(QtGui.QFont.Normal)
            sfm = QtGui.QFontMetrics(small)
            lines = ["Elevation %d°" % elevation, "Direction %d°" % azimuth]
            text_w = max(sfm.horizontalAdvance(t) for t in lines)
            rect = QtCore.QRectF(12, self.height() - d - 24, d + text_w + 34, d + 12)
            painter.setPen(QtGui.QPen(QtGui.QColor(255, 255, 255, 30), 1))
            painter.setBrush(card)
            painter.drawRoundedRect(rect, 12, 12)
            box = QtCore.QRectF(rect.left() + 6, rect.top() + 6, d, d)
            hx, hy = box.center().x() + x * d / 2, box.center().y() - y * d / 2
            grad = QtGui.QRadialGradient(QtCore.QPointF(hx, hy), d * 0.9)
            grad.setColorAt(0.0, QtGui.QColor("#ffffff"))
            grad.setColorAt(0.12, QtGui.QColor("#d9d9d9"))
            grad.setColorAt(0.45, QtGui.QColor("#6d6d6d"))
            grad.setColorAt(0.8, QtGui.QColor("#1d1d1d"))
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(QtGui.QBrush(grad))
            painter.drawEllipse(box)
            painter.setBrush(QtGui.QColor(theme.ACCENT))
            painter.drawEllipse(QtCore.QPointF(hx, hy), 3, 3)
            painter.setFont(small)
            painter.setPen(QtGui.QColor(theme.TEXT))
            tx = box.right() + 12
            painter.drawText(QtCore.QRectF(tx, box.top(), text_w + 10, d / 2),
                             QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, lines[0])
            painter.setPen(QtGui.QColor(theme.MUTED))
            painter.drawText(QtCore.QRectF(tx, box.center().y(), text_w + 10, d / 2),
                             QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter, lines[1])
            painter.setFont(font)

        if self._drag == "light":
            # guide circle: the whole hemisphere of light directions
            r = min(self.width(), self.height()) / 2
            c = QtCore.QPointF(self.width() / 2, self.height() / 2)
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.setPen(QtGui.QPen(QtGui.QColor(242, 193, 78, 150), 1.5, QtCore.Qt.DashLine))
            painter.drawEllipse(c, r, r)
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(QtGui.QColor(theme.ACCENT))
            painter.drawEllipse(c + QtCore.QPointF(self.light[0] * r, -self.light[1] * r), 7, 7)

        if self.status:
            painter.setPen(QtGui.QColor(theme.ERROR) if self.status_is_error else QtGui.QColor(theme.TEXT))
            rect = self.rect().adjusted(40, 40, -40, -40)
            painter.drawText(rect, QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap, self.status)
        elif not self.reference_size():
            # empty state: a drop zone
            zone = QtCore.QRectF(self.rect()).adjusted(24, 24, -24, -24)
            painter.setPen(QtGui.QPen(QtGui.QColor(theme.BORDER), 1.5, QtCore.Qt.DashLine))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawRoundedRect(zone, 14, 14)
            which = {"A": "capture A", "B": "capture B", "curtain": "captures A and B"}[self.show]
            big = QtGui.QFont(font)
            big.setPointSizeF(12)
            painter.setFont(big)
            painter.setPen(QtGui.QColor(theme.TEXT))
            painter.drawText(zone.adjusted(0, 0, 0, -24), QtCore.Qt.AlignCenter, "Drop %s here" % which)
            painter.setFont(font)
            painter.setPen(QtGui.QColor(theme.MUTED))
            painter.drawText(zone.adjusted(0, 28, 0, 0), QtCore.Qt.AlignCenter,
                             "or click Choose… above  ·  .ptm or .rti")

    # ------------------------------------------------------------------ mouse & keys

    def _near_handle(self, pos):
        return self.show == "curtain" and abs(pos.x() - self.split * self.width()) < 20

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
        """Render capture `only` (0 = A, 1 = B) as the canvas currently shows it, without overlays."""
        img = QtGui.QImage(self.size(), QtGui.QImage.Format_RGB32)
        img.fill(QtCore.Qt.black)
        painter = QtGui.QPainter(img)
        draft, self.draft = self.draft, False
        self.paint_layers(painter, only=only)
        self.draft = draft
        painter.end()
        return img
