#!/usr/bin/env python3
"""Minimal deterministic software rasterizer + PNG writer (Python 3.9 stdlib only).

Used for PNG previews/exports when no imaging library is available.
Text is drawn with a built-in 5x7 ASCII bitmap font; lowercase letters use
uppercase glyphs and unsupported characters render as a hollow box. This is a
documented approximation for raster output only; the SVG keeps real text.
"""
import struct
import zlib

FONT = {
    "A": (14, 17, 17, 31, 17, 17, 17), "B": (30, 17, 17, 30, 17, 17, 30),
    "C": (14, 17, 16, 16, 16, 17, 14), "D": (30, 17, 17, 17, 17, 17, 30),
    "E": (31, 16, 16, 30, 16, 16, 31), "F": (31, 16, 16, 30, 16, 16, 16),
    "G": (14, 17, 16, 23, 17, 17, 15), "H": (17, 17, 17, 31, 17, 17, 17),
    "I": (14, 4, 4, 4, 4, 4, 14), "J": (7, 2, 2, 2, 2, 18, 12),
    "K": (17, 18, 20, 24, 20, 18, 17), "L": (16, 16, 16, 16, 16, 16, 31),
    "M": (17, 27, 21, 21, 17, 17, 17), "N": (17, 25, 21, 19, 17, 17, 17),
    "O": (14, 17, 17, 17, 17, 17, 14), "P": (30, 17, 17, 30, 16, 16, 16),
    "Q": (14, 17, 17, 17, 21, 18, 13), "R": (30, 17, 17, 30, 20, 18, 17),
    "S": (15, 16, 16, 14, 1, 1, 30), "T": (31, 4, 4, 4, 4, 4, 4),
    "U": (17, 17, 17, 17, 17, 17, 14), "V": (17, 17, 17, 17, 17, 10, 4),
    "W": (17, 17, 17, 21, 21, 21, 10), "X": (17, 17, 10, 4, 10, 17, 17),
    "Y": (17, 17, 10, 4, 4, 4, 4), "Z": (31, 1, 2, 4, 8, 16, 31),
    "0": (14, 17, 19, 21, 25, 17, 14), "1": (4, 12, 4, 4, 4, 4, 14),
    "2": (14, 17, 1, 6, 8, 16, 31), "3": (31, 1, 2, 6, 1, 17, 14),
    "4": (2, 6, 10, 18, 31, 2, 2), "5": (31, 16, 30, 1, 1, 17, 14),
    "6": (6, 8, 16, 30, 17, 17, 14), "7": (31, 1, 2, 4, 8, 8, 8),
    "8": (14, 17, 17, 14, 17, 17, 14), "9": (14, 17, 17, 15, 1, 2, 12),
    " ": (0, 0, 0, 0, 0, 0, 0), ".": (0, 0, 0, 0, 0, 12, 12),
    ",": (0, 0, 0, 0, 12, 4, 8), ":": (0, 12, 12, 0, 12, 12, 0),
    ";": (0, 12, 12, 0, 12, 4, 8), "-": (0, 0, 0, 31, 0, 0, 0),
    "+": (0, 4, 4, 31, 4, 4, 0), "/": (1, 1, 2, 4, 8, 16, 16),
    "(": (2, 4, 8, 8, 8, 4, 2), ")": (8, 4, 2, 2, 2, 4, 8),
    "%": (25, 25, 2, 4, 8, 19, 19), "=": (0, 0, 31, 0, 31, 0, 0),
    "_": (0, 0, 0, 0, 0, 0, 31), "'": (4, 4, 8, 0, 0, 0, 0),
    "#": (10, 10, 31, 10, 31, 10, 10), "<": (2, 4, 8, 16, 8, 4, 2),
    ">": (8, 4, 2, 1, 2, 4, 8), "[": (14, 8, 8, 8, 8, 8, 14),
    "]": (14, 2, 2, 2, 2, 2, 14), "*": (0, 10, 4, 31, 4, 10, 0),
    "!": (4, 4, 4, 4, 4, 0, 4), "?": (14, 17, 1, 6, 4, 0, 4),
    "\u00b0": (6, 9, 9, 6, 0, 0, 0), "\"": (10, 10, 10, 0, 0, 0, 0),
}
UNKNOWN_GLYPH = (31, 17, 17, 17, 17, 17, 31)


def hex_color(text):
    text = text.lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))


class Canvas:
    def __init__(self, width, height, background=(255, 255, 255)):
        self.width = int(width)
        self.height = int(height)
        row = bytes(background) * self.width
        self.pixels = bytearray(row * self.height)

    def set(self, x, y, color):
        if 0 <= x < self.width and 0 <= y < self.height:
            offset = (y * self.width + x) * 3
            self.pixels[offset:offset + 3] = bytes(color)

    def fill_rect(self, x, y, w, h, color):
        x0, y0 = max(0, int(x)), max(0, int(y))
        x1, y1 = min(self.width, int(x + w)), min(self.height, int(y + h))
        if x1 <= x0 or y1 <= y0:
            return
        row = bytes(color) * (x1 - x0)
        for yy in range(y0, y1):
            offset = (yy * self.width + x0) * 3
            self.pixels[offset:offset + len(row)] = row

    def draw_line(self, x0, y0, x1, y1, color, width=1.0):
        steps = max(1, int(max(abs(x1 - x0), abs(y1 - y0)) * 2))
        half = max(0.5, width / 2.0)
        size = max(1, int(round(width)))
        for i in range(steps + 1):
            t = i / steps
            x = x0 + (x1 - x0) * t
            y = y0 + (y1 - y0) * t
            self.fill_rect(round(x - half), round(y - half), size, size, color)

    def draw_circle(self, cx, cy, r, color, fill=True):
        r = max(0.5, r)
        for y in range(int(cy - r) - 1, int(cy + r) + 2):
            for x in range(int(cx - r) - 1, int(cx + r) + 2):
                d2 = (x - cx) ** 2 + (y - cy) ** 2
                if fill and d2 <= r * r:
                    self.set(x, y, color)
                elif not fill and (r - 1.0) ** 2 <= d2 <= (r + 0.5) ** 2:
                    self.set(x, y, color)

    def text_width(self, text, size_px):
        scale = size_px / 7.0
        return len(text) * 6.0 * scale

    def draw_text(self, x, y, text, size_px, color, anchor="start"):
        """y is the baseline-ish top reference: glyphs occupy [y-size_px, y]."""
        scale = max(1.0, size_px / 7.0)
        block = max(1, int(round(scale)))
        width = self.text_width(text, size_px)
        if anchor == "middle":
            x -= width / 2.0
        elif anchor == "end":
            x -= width
        top = y - 7 * block
        for index, ch in enumerate(text):
            glyph = FONT.get(ch.upper(), UNKNOWN_GLYPH if ch not in FONT else FONT[ch])
            gx = x + index * 6 * block
            for row, bits in enumerate(glyph):
                for col in range(5):
                    if bits & (1 << (4 - col)):
                        self.fill_rect(round(gx + col * block), top + row * block, block, block, color)

    def blit(self, image_rgb, img_w, img_h, x, y, w, h):
        """Nearest-neighbour scale of an RGB byte buffer into the canvas."""
        if w <= 0 or h <= 0:
            return
        for dy in range(int(h)):
            sy = min(img_h - 1, dy * img_h // int(h))
            ty = int(y) + dy
            if not 0 <= ty < self.height:
                continue
            for dx in range(int(w)):
                sx = min(img_w - 1, dx * img_w // int(w))
                tx = int(x) + dx
                if 0 <= tx < self.width:
                    src = (sy * img_w + sx) * 3
                    offset = (ty * self.width + tx) * 3
                    self.pixels[offset:offset + 3] = image_rgb[src:src + 3]


def png_bytes(width, height, rgb, dpi=None):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = bytearray()
    stride = width * 3
    for y in range(height):
        raw.append(0)
        raw.extend(rgb[y * stride:(y + 1) * stride])
    out = bytearray(b"\x89PNG\r\n\x1a\n")
    out += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    if dpi:
        ppm = int(round(dpi / 0.0254))
        out += chunk(b"pHYs", struct.pack(">IIB", ppm, ppm, 1))
    out += chunk(b"IDAT", zlib.compress(bytes(raw), 6))
    out += chunk(b"IEND", b"")
    return bytes(out)


def save_png(path, canvas, dpi=None):
    with open(path, "wb") as handle:
        handle.write(png_bytes(canvas.width, canvas.height, bytes(canvas.pixels), dpi))
