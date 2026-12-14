#!/usr/bin/env python3

"""Reading and relighting RTI captures: .ptm (Polynomial Texture Map) and .rti (HSH).

Not intended as a script. Used by rti_compare.py.

Supported:
    .ptm  PTM_FORMAT_LRGB, PTM_FORMAT_RGB, PTM_FORMAT_LUM (uncompressed, as written by RTIBuilder / PTMfitter)
    .rti  HSH (Hemispherical Harmonics) with 4, 9 or 16 terms, 8-bit coefficients (RTIBuilder)

Not supported: JPEG-compressed PTMs (PTM_FORMAT_JPEG_*). Export those again as uncompressed.

Light direction everywhere is (x, y) with -1 <= x, y <= 1:
    x = left (-1) / right (+1), y = bottom (-1) / top (+1), height z = sqrt(1 - x^2 - y^2).
    (0, 0) = light straight from above; on the unit circle = raking light.

Images are stored top-down (row 0 = top of the picture). Both file formats store
rows bottom-up, so they are flipped on load (can be switched off with flip=False).
"""
# SPDX-License-Identifier: GPL-3.0-or-later

import math
import os

import numpy as np


class RtiError(Exception):
    """Error with an explanation that can be shown to the user."""


class _Reader:
    """Reads a text header followed by binary data."""

    def __init__(self, data):
        self.data = data
        self.pos = 0
        self.tokens = []

    def line(self):
        end = self.data.find(b"\n", self.pos)
        if end < 0:
            raise RtiError("The file ends unexpectedly (header incomplete).")
        text = self.data[self.pos:end]
        self.pos = end + 1
        return text.strip().decode("latin-1")

    def numbers(self, count, kind=float):
        """Read `count` numbers from the header, however they are spread over lines."""
        while len(self.tokens) < count:
            text = self.line()
            if text.startswith("#") or not text:
                continue
            self.tokens.extend(text.split())
        values, self.tokens = self.tokens[:count], self.tokens[count:]
        try:
            return [kind(float(v)) if kind is int else kind(v) for v in values]
        except ValueError:
            raise RtiError("Unexpected text in the header: " + " ".join(values))

    def array(self, count, dtype=np.uint8):
        size = count * np.dtype(dtype).itemsize
        if self.pos + size > len(self.data):
            raise RtiError("The file is shorter than its header says (damaged or incomplete download?).")
        arr = np.frombuffer(self.data, dtype=dtype, count=count, offset=self.pos)
        self.pos += size
        return arr


def light_z(x, y):
    return math.sqrt(max(0.0, 1.0 - x * x - y * y))


class RtiImage:
    """A loaded RTI capture that can be rendered for any light direction.

    Attributes:
        path (str): File path.
        name (str): File name.
        kind (str): Human readable format, e.g. "PTM LRGB" or "HSH 9 terms".
        width, height (int): Size in pixels.
    """

    def __init__(self, path, kind, width, height):
        self.path = path
        self.name = os.path.basename(path)
        self.kind = kind
        self.width = width
        self.height = height

    # Subclasses fill these in.
    def _weights(self, light):
        """Return (weights, constant) so that value = raw @ weights + constant."""
        raise NotImplementedError

    def _region(self, y0, y1, x0, x1, step):
        """Raw coefficient arrays for a region, shape (h, w, channels, terms)."""
        raise NotImplementedError

    def _finish(self, values, y0, y1, x0, x1, step):
        """Turn computed values (h, w, channels) into 0..255 floats (h, w, 3)."""
        return values

    def render(self, light, x0=0, y0=0, x1=None, y1=None, step=1):
        """Relight a region of the image.

        Args:
            light (tuple): (x, y) light direction, see module docstring.
            x0, y0, x1, y1 (int): Region in image pixels (x1, y1 exclusive). Default: whole image.
            step (int): Take every step-th pixel (for fast, zoomed-out previews).

        Returns:
            np.ndarray: uint8 array, shape (h, w, 3), C-contiguous RGB.
        """
        x1 = self.width if x1 is None else x1
        y1 = self.height if y1 is None else y1
        x0, y0 = max(0, int(x0)), max(0, int(y0))
        x1, y1 = min(self.width, int(x1)), min(self.height, int(y1))
        step = max(1, int(step))
        if x1 <= x0 or y1 <= y0:
            return np.zeros((0, 0, 3), np.uint8)

        weights, constant = self._weights(light)
        weights = np.asarray(weights, np.float32)
        raw = self._region(y0, y1, x0, x1, step)
        h, w = raw.shape[:2]
        out = np.empty((h, w, 3), np.uint8)
        block = max(1, 400000 // max(1, w))  # rows per block: keeps memory use small
        for r in range(0, h, block):
            values = raw[r:r + block].astype(np.float32) @ weights + np.float32(constant)
            rows = (r, min(h, r + block))
            values = self._finish(values, y0 + rows[0] * step, y0 + rows[1] * step, x0, x1, step)
            if values.shape[-1] == 1:
                values = np.repeat(values, 3, axis=-1)
            np.clip(values, 0, 255, out=values)
            out[r:r + block] = values.astype(np.uint8)
        return out


# ----------------------------------------------------------------------------- PTM

class PtmImage(RtiImage):
    """Polynomial Texture Map: value = a0*u^2 + a1*v^2 + a2*u*v + a3*u + a4*v + a5."""

    def __init__(self, path, fmt, width, height, scale, bias, coefs, rgb):
        kind = {"PTM_FORMAT_LRGB": "PTM LRGB", "PTM_FORMAT_RGB": "PTM RGB", "PTM_FORMAT_LUM": "PTM LUM"}[fmt]
        super().__init__(path, kind, width, height)
        self.fmt = fmt
        self.scale = np.asarray(scale, np.float32)
        self.bias = np.asarray(bias, np.float32)
        self.coefs = coefs  # (h, w, channels, 6) uint8
        self.rgb = rgb      # (h, w, 3) uint8 for LRGB, else None

    def _weights(self, light):
        u, v = light
        basis = np.array([u * u, v * v, u * v, u, v, 1.0], np.float32)
        weights = basis * self.scale
        return weights, -float(np.dot(weights, self.bias))

    def _region(self, y0, y1, x0, x1, step):
        return self.coefs[y0:y1:step, x0:x1:step]

    def _finish(self, values, y0, y1, x0, x1, step):
        if self.rgb is None:
            return values
        # LRGB: luminance (about 0..1) times the stored colour.
        return self.rgb[y0:y1:step, x0:x1:step].astype(np.float32) * values


def load_ptm(path, flip=True):
    with open(path, "rb") as f:
        data = f.read()
    rd = _Reader(data)
    version = rd.line()
    if not version.startswith("PTM_1."):
        raise RtiError("This is not a PTM file (first line is not 'PTM_1.x').")
    fmt = rd.line()
    if "JPEG" in fmt:
        raise RtiError("This PTM is JPEG-compressed (%s), which is not supported.\n"
                       "Export it again as an uncompressed PTM (LRGB or RGB)." % fmt)
    if fmt not in ("PTM_FORMAT_LRGB", "PTM_FORMAT_RGB", "PTM_FORMAT_LUM"):
        raise RtiError("PTM format '%s' is not supported (only LRGB, RGB and LUM)." % fmt)

    width, height = rd.numbers(2, int)
    scale = rd.numbers(6, float)
    bias = rd.numbers(6, int)
    n = width * height

    rgb = None
    if fmt == "PTM_FORMAT_LRGB":
        coefs = rd.array(n * 6).reshape(height, width, 1, 6)
        rgb = rd.array(n * 3).reshape(height, width, 3)
    elif fmt == "PTM_FORMAT_RGB":
        # One block per colour: all red coefficients, then green, then blue.
        coefs = rd.array(n * 18).reshape(3, height, width, 6).transpose(1, 2, 0, 3)
    else:
        coefs = rd.array(n * 6).reshape(height, width, 1, 6)

    if flip:
        coefs = coefs[::-1]
        rgb = rgb[::-1] if rgb is not None else None
    return PtmImage(path, fmt, width, height, scale, bias, coefs, rgb)


# ----------------------------------------------------------------------------- HSH (.rti)

def hsh_basis(light, terms):
    """Hemispherical harmonics basis values for a light direction (as in RTIViewer)."""
    x, y = light
    z = light_z(x, y)
    phi = math.atan2(y, x)
    if phi < 0:
        phi += 2 * math.pi
    theta = min(math.acos(min(1.0, z)), math.pi / 2 - 0.04)
    c = math.cos(theta)
    s = math.sqrt(max(0.0, c - c * c))
    pi = math.pi
    w = [
        1 / math.sqrt(2 * pi),
        math.sqrt(6 / pi) * math.cos(phi) * s,
        math.sqrt(3 / (2 * pi)) * (-1 + 2 * c),
        math.sqrt(6 / pi) * s * math.sin(phi),
    ]
    if terms > 4:
        w += [
            math.sqrt(30 / pi) * math.cos(2 * phi) * (-c + c * c),
            math.sqrt(30 / pi) * math.cos(phi) * (-1 + 2 * c) * s,
            math.sqrt(5 / (2 * pi)) * (1 - 6 * c + 6 * c * c),
            math.sqrt(30 / pi) * (-1 + 2 * c) * s * math.sin(phi),
            math.sqrt(30 / pi) * (-c + c * c) * math.sin(2 * phi),
        ]
    if terms > 9:
        cc = c - c * c
        w += [
            2 * math.sqrt(35 / pi) * math.cos(3 * phi) * cc ** 1.5,
            math.sqrt(210 / pi) * math.cos(2 * phi) * (-1 + 2 * c) * cc,
            2 * math.sqrt(21 / pi) * math.cos(phi) * s * (1 - 5 * c + 5 * c * c),
            math.sqrt(7 / (2 * pi)) * (-1 + 12 * c - 30 * c * c + 20 * c ** 3),
            2 * math.sqrt(21 / pi) * s * (1 - 5 * c + 5 * c * c) * math.sin(phi),
            math.sqrt(210 / pi) * (-1 + 2 * c) * cc * math.sin(2 * phi),
            2 * math.sqrt(35 / pi) * cc ** 1.5 * math.sin(3 * phi),
        ]
    return np.array(w[:terms], np.float32)


class HshImage(RtiImage):
    """HSH .rti file: value = sum_k basis_k(light) * (raw_k / 255 * scale_k + bias_k)."""

    def __init__(self, path, width, height, terms, scale, bias, coefs):
        super().__init__(path, "HSH %d terms" % terms, width, height)
        self.terms = terms
        self.scale = np.asarray(scale, np.float32)
        self.bias = np.asarray(bias, np.float32)
        self.coefs = coefs  # (h, w, bands, terms) uint8

    def _weights(self, light):
        # Result in 0..1, times 255 for display: the 1/255 of raw cancels against it.
        basis = hsh_basis(light, self.terms)
        return basis * self.scale, 255.0 * float(np.dot(basis, self.bias))

    def _region(self, y0, y1, x0, x1, step):
        return self.coefs[y0:y1:step, x0:x1:step]


def load_hsh(path, flip=True):
    with open(path, "rb") as f:
        data = f.read()
    rd = _Reader(data)
    file_type, = rd.numbers(1, int)
    if file_type != 3:
        raise RtiError("This .rti file has type %d; only HSH (type 3) is supported.\n"
                       "For PTM data, use the .ptm file." % file_type)
    width, height, bands = rd.numbers(3, int)
    terms, basis_type, element_size = rd.numbers(3, int)
    if element_size != 1:
        raise RtiError("Only 8-bit .rti files are supported (element size %d)." % element_size)
    if terms not in (4, 9, 16):
        raise RtiError("Unexpected number of HSH terms: %d (expected 4, 9 or 16)." % terms)
    scale = rd.array(terms, np.dtype("<f4"))
    bias = rd.array(terms, np.dtype("<f4"))
    coefs = rd.array(width * height * bands * terms).reshape(height, width, bands, terms)
    if flip:
        coefs = coefs[::-1]
    return HshImage(path, width, height, terms, scale, bias, coefs)


# ----------------------------------------------------------------------------- entry point

SUPPORTED_EXTENSIONS = (".ptm", ".rti", ".hsh")
FILE_FILTER = "RTI captures (*.ptm *.rti *.hsh);;All files (*)"


def load_rti(path, flip=True):
    """Load a .ptm or .rti/.hsh file. Raises RtiError with an explanation on failure."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".ptm":
            return load_ptm(path, flip)
        if ext in (".rti", ".hsh"):
            return load_hsh(path, flip)
    except MemoryError:
        raise RtiError("Not enough memory to load this file.")
    except OSError as e:
        raise RtiError("Could not read the file: %s" % e)
    raise RtiError("Unknown file type '%s'. Choose a .ptm or .rti file." % ext)
