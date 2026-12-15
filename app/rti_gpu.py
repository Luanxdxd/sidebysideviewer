#!/usr/bin/env python3

"""Relighting RTI captures on the graphics card (OpenGL 2).

Not intended as a script. Used by rti_canvas.py.

The coefficients of a capture are packed four at a time into RGBA textures. The light only
changes a few numbers (the weights), so moving it costs no copying: the fragment shader
computes  value = raw * weights + constant  for every screen pixel, like rti_formats.py
does with numpy.

Textures belong to the RtiImage, not to a canvas: the canvases share them (the contexts must
share resources, see setup_before_app). OpenGL 2 with the default (compatibility) profile is
used on purpose: it is available on both Windows and macOS, and PyQt5 has functions for it.
"""
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import time
import weakref

import numpy as np
from PyQt5 import QtCore, QtGui, sip

try:
    # PyQt5 imports this by name at run time; importing it here makes PyInstaller include it.
    import PyQt5._QOpenGLFunctions_2_0  # noqa: F401
    HAVE_FUNCTIONS = True
except ImportError:
    HAVE_FUNCTIONS = False

GL_NO_ERROR = 0
GL_OUT_OF_MEMORY = 0x0505
GL_TRIANGLE_STRIP = 0x0005
GL_DEPTH_TEST = 0x0B71
GL_STENCIL_TEST = 0x0B90
GL_BLEND = 0x0BE2
GL_CULL_FACE = 0x0B44
GL_SCISSOR_TEST = 0x0C11
GL_MAX_TEXTURE_SIZE = 0x0D33
GL_RENDERER = 0x1F01
GL_COLOR_BUFFER_BIT = 0x4000
GL_MAX_TEXTURE_IMAGE_UNITS = 0x8872

SOFTWARE_RENDERERS = ("llvmpipe", "softpipe", "swiftshader", "gdi generic", "basic render")
UPLOAD_BYTES = 8 * 1024 * 1024  # per strip; small strips are much slower in total
UPLOAD_SECONDS = 0.02           # per drawn frame, so the window stays responsive

VERTEX_SHADER = """
#version 120
varying vec2 uv;
void main() {
    uv = gl_MultiTexCoord0.xy;
    gl_Position = gl_Vertex;
}
"""


class GpuError(Exception):
    """The graphics card cannot be used (for this image); the numpy renderer takes over."""


def setup_before_app():
    """Must be called before the QApplication is created."""
    QtCore.QCoreApplication.setAttribute(QtCore.Qt.AA_ShareOpenGLContexts, True)
    fmt = QtGui.QSurfaceFormat.defaultFormat()
    fmt.setSamples(4)  # smooth edges for the overlays
    QtGui.QSurfaceFormat.setDefaultFormat(fmt)


def functions(context):
    """OpenGL 2.0 functions of a context that is current."""
    profile = QtGui.QOpenGLVersionProfile()
    profile.setVersion(2, 0)
    gl = context.versionFunctions(profile)
    if gl is None or not gl.initializeOpenGLFunctions():
        raise GpuError("OpenGL 2.0 is not available")
    return gl


def probe():
    """(usable, description): can this computer relight on the graphics card?

    Set the environment variable RTI_COMPARE_CPU=1 to switch the graphics card off.
    """
    if os.environ.get("RTI_COMPARE_CPU", "") not in ("", "0"):
        return False, "switched off with RTI_COMPARE_CPU"
    if QtGui.QGuiApplication.platformName() in ("offscreen", "minimal"):
        return False, "no screen"
    if not HAVE_FUNCTIONS:
        return False, "PyQt5 has no OpenGL 2.0 functions"
    surface = QtGui.QOffscreenSurface()
    surface.create()
    context = QtGui.QOpenGLContext()
    if not context.create() or not context.makeCurrent(surface):
        return False, "OpenGL is not available"
    try:
        if context.isOpenGLES():
            return False, "only OpenGL ES is available"
        gl = functions(context)
        name = str(gl.glGetString(GL_RENDERER))
        if any(s in name.lower() for s in SOFTWARE_RENDERERS):
            return False, "no graphics card driver (%s)" % name
        build_program(16, 3, False)  # the biggest shader: does it compile here?
        return True, name
    except Exception as e:
        return False, str(e)
    finally:
        context.doneCurrent()


# ----------------------------------------------------------------------------- shader

def build_program(terms, bands, has_rgb):
    """Shader for images with `bands` x `terms` coefficients, plus a stored colour (PTM LRGB)."""
    textures = texture_count(terms, bands, has_rgb)
    src = ["#version 120", "varying vec2 uv;",
           "uniform vec4 weights[%d];" % (bands * textures), "uniform float constant;"]
    src += ["uniform sampler2D tex%d;" % i for i in range(textures)]
    src.append("void main() {")
    # slightly negative bias: a bit sharper than standard mipmapping
    src += ["    vec4 t%d = texture2D(tex%d, uv, -0.5);" % (i, i) for i in range(textures)]
    for b in range(bands):
        total = " + ".join("dot(t%d, weights[%d])" % (i, b * textures + i) for i in range(textures))
        src.append("    float v%d = %s + constant;" % (b, total))
    if has_rgb:
        first = bands * terms
        rgb = ", ".join("t%d[%d]" % divmod(first + c, 4) for c in range(3))
        # v0 is the luminance / 255, see draw()
        src.append("    vec3 color = vec3(%s) * (v0 * 255.0);" % rgb)
    elif bands == 1:
        src.append("    vec3 color = vec3(v0);")
    else:
        src.append("    vec3 color = vec3(v0, v1, v2);")
    src += ["    gl_FragColor = vec4(clamp(color, 0.0, 1.0), 1.0);", "}"]

    program = QtGui.QOpenGLShaderProgram()
    if not (program.addShaderFromSourceCode(QtGui.QOpenGLShader.Vertex, VERTEX_SHADER.strip())
            and program.addShaderFromSourceCode(QtGui.QOpenGLShader.Fragment, "\n".join(src))
            and program.link()):
        raise GpuError("Shader error: " + program.log())
    return program


def texture_count(terms, bands, has_rgb):
    return (bands * terms + (3 if has_rgb else 0) + 3) // 4


# ----------------------------------------------------------------------------- textures

def pack(planes):
    """Up to four (h, w) uint8 arrays -> one contiguous array with four bytes per pixel."""
    first = planes[0]
    addresses = [p.__array_interface__["data"][0] - first.__array_interface__["data"][0] for p in planes]
    if addresses == [0, 1, 2, 3] and all(p.strides == first.strides for p in planes):
        # the four bytes are next to each other in the file: copy them at once (3x faster)
        block = np.lib.stride_tricks.as_strided(first, first.shape + (4,), first.strides + (1,))
        return np.ascontiguousarray(block.view("V4")[..., 0])
    out = np.zeros(first.shape + (4,), np.uint8)
    for c, plane in enumerate(planes):
        out[:, :, c] = plane
    return out


class GpuImage:
    """The textures of one RtiImage. Filled a bit at a time by upload()."""

    def __init__(self, gl, image):
        self.terms, self.bands = image.coefs.shape[3], image.coefs.shape[2]
        self.has_rgb = getattr(image, "rgb", None) is not None
        self.size = (image.width, image.height)
        self.textures = []
        self.ready = False
        self.smooth = True
        count = texture_count(self.terms, self.bands, self.has_rgb)
        if self.bands not in (1, 3):
            raise GpuError("Unexpected number of colour bands")
        if max(self.size) > gl.glGetIntegerv(GL_MAX_TEXTURE_SIZE):
            raise GpuError("The image is too big for this graphics card")
        if count > gl.glGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS):
            raise GpuError("The image has too many coefficients for this graphics card")
        self._count = count
        self._steps = None

    def upload(self, gl, image):
        """Copy the next part to the graphics card; returns True when everything is there."""
        if self.ready:
            return True
        if self._steps is None:
            planes = [image.coefs[:, :, b, t] for b in range(self.bands) for t in range(self.terms)]
            if self.has_rgb:
                planes += [image.rgb[:, :, c] for c in range(3)]
            self._steps = self._upload_steps(planes)  # not `image`: that would keep it alive
            next(self._steps)
        end = time.perf_counter() + UPLOAD_SECONDS
        while time.perf_counter() < end:
            try:
                self._steps.send(gl)  # may come from another canvas than the previous call
            except StopIteration:
                self._steps = None
                self.ready = True
                break
        return self.ready

    def _upload_steps(self, planes):
        gl = yield
        w, h = self.size
        rows = max(1, UPLOAD_BYTES // (w * 4))
        for i in range(self._count):
            self._clear_errors(gl)
            texture = QtGui.QOpenGLTexture(QtGui.QOpenGLTexture.Target2D)
            self.textures.append(texture)
            texture.setFormat(QtGui.QOpenGLTexture.RGBA8_UNorm)
            texture.setSize(w, h)
            texture.setMipLevels(texture.maximumMipLevels())
            texture.allocateStorage()
            texture.setMinMagFilters(QtGui.QOpenGLTexture.LinearMipMapLinear, QtGui.QOpenGLTexture.Linear)
            texture.setWrapMode(QtGui.QOpenGLTexture.ClampToEdge)
            self._check(gl)
            for y in range(0, h, rows):
                n = min(rows, h - y)
                self._clear_errors(gl)
                strip = pack([plane[y:y + n] for plane in planes[i * 4:i * 4 + 4]])
                # not gl.glTexSubImage2D: PyQt5's functions that take pixels crash (PyQt5 5.15.11, Windows)
                texture.setData(0, y, 0, w, n, 1, QtGui.QOpenGLTexture.RGBA, QtGui.QOpenGLTexture.UInt8,
                                sip.voidptr(strip.ctypes.data, strip.nbytes))
                self._check(gl)
                gl = yield
            self._clear_errors(gl)
            texture.generateMipMaps()
            self._check(gl)
            gl.glFlush()  # make the result visible to the other canvases
            gl = yield

    @staticmethod
    def _clear_errors(gl):
        """Forget errors left behind by others (Qt draws in between our steps)."""
        for _ in range(16):
            if gl.glGetError() == GL_NO_ERROR:
                break

    @staticmethod
    def _check(gl):
        error = gl.glGetError()
        if error != GL_NO_ERROR:
            raise GpuError("%s (OpenGL error 0x%x)" % (
                "Not enough graphics memory" if error == GL_OUT_OF_MEMORY else "Copying to the graphics card failed", error))


class GpuRenderer:
    """Draws RtiImages with OpenGL. One for the whole app; needs a current context for every call."""

    def __init__(self):
        self._programs = {}
        self._images = weakref.WeakKeyDictionary()  # RtiImage -> GpuImage, or None: use numpy
        self._trash = []  # textures of images that are gone; destroyed when a context is current

    def prepare(self, gl, image):
        """'ready', 'busy' (call again) or 'failed' (use numpy for this image)."""
        self._empty_trash()
        try:
            if image not in self._images:
                self._images[image] = gpu = GpuImage(gl, image)
                weakref.finalize(image, self._trash.append, gpu.textures).atexit = False
            gpu = self._images[image]
            if gpu is None:
                return "failed"
            return "ready" if gpu.upload(gl, image) else "busy"
        except GpuError as e:
            print("RTI Compare: %s: %s. Using the processor instead." % (image.name, e))
            gpu = self._images.get(image)
            if gpu is not None:
                self._destroy(gpu.textures)
            self._images[image] = None
            return "failed"

    def draw(self, gl, image, light, corners, smooth, scissor=None):
        """Draw a prepared image.

        Args:
            corners: top left, top right, bottom left, bottom right in OpenGL coordinates (-1..1, y up).
            smooth (bool): Interpolate when magnified; False shows the pixels as squares.
            scissor: (x, y, w, h) in physical pixels from the bottom left, or None.
        """
        gpu = self._images[image]
        key = (gpu.terms, gpu.bands, gpu.has_rgb)
        if key not in self._programs:
            self._programs[key] = build_program(*key)
        program = self._programs[key]

        if smooth != gpu.smooth:
            for texture in gpu.textures:
                texture.setMagnificationFilter(
                    QtGui.QOpenGLTexture.Linear if smooth else QtGui.QOpenGLTexture.Nearest)
            gpu.smooth = smooth

        # value (0..255) = raw (0..255) * weights + constant. Textures give raw / 255, so
        # value / 255 = texture * weights + constant / 255.
        weights, constant = image._weights(light)
        count = len(gpu.textures)
        table = np.zeros((gpu.bands, count * 4), np.float64)
        for b in range(gpu.bands):
            table[b, b * gpu.terms:(b + 1) * gpu.terms] = weights
        vectors = [QtGui.QVector4D(*map(float, v)) for v in table.reshape(-1, 4)]

        for flag in (GL_DEPTH_TEST, GL_STENCIL_TEST, GL_BLEND, GL_CULL_FACE):
            gl.glDisable(flag)
        if scissor is not None:
            gl.glEnable(GL_SCISSOR_TEST)
            gl.glScissor(*scissor)
        program.bind()
        program.setUniformValueArray("weights", vectors)
        program.setUniformValue("constant", float(constant) / 255.0)
        for i, texture in enumerate(gpu.textures):
            texture.bind(i)
            program.setUniformValue("tex%d" % i, i)
        gl.glBegin(GL_TRIANGLE_STRIP)
        for (u, v), (x, y) in zip(((0, 0), (1, 0), (0, 1), (1, 1)), corners):
            gl.glTexCoord2f(u, v)
            gl.glVertex2f(x, y)
        gl.glEnd()
        for i, texture in enumerate(gpu.textures):
            texture.release(i, QtGui.QOpenGLTexture.ResetTextureUnit)
        program.release()
        if scissor is not None:
            gl.glDisable(GL_SCISSOR_TEST)

    def release_all(self):
        """Give all graphics memory back (when the window closes)."""
        self._empty_trash()
        for gpu in self._images.values():
            if gpu is not None:
                self._destroy(gpu.textures)
        self._images.clear()
        self._programs.clear()

    def _empty_trash(self):
        while self._trash:
            self._destroy(self._trash.pop())

    @staticmethod
    def _destroy(textures):
        for texture in textures:
            texture.destroy()
        textures.clear()
