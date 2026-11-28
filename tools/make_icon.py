#!/usr/bin/env python3
"""Generate assets/icon.ico and assets/icon.png with the standard library.

The artwork mirrors studio_ui/favicon.svg: a rounded dark tile, a light
speech-bubble outline and three coloured dots.  Run from the repo root:

    python tools/make_icon.py
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
SIZES = [16, 24, 32, 48, 64, 128, 256]

BG = (0x1F, 0x23, 0x29)
INK = (0xE8, 0xEA, 0xEE)
DOTS = [(24, 28, (0x79, 0xA8, 0xD8)),
        (32, 28, (0x8F, 0xBF, 0x9A)),
        (40, 28, (0xD3, 0xA0, 0x6A))]

STROKE = 3.4 / 2.0
TAIL = ((33.5, 42.0), (22.0, 51.0), (22.0, 42.0))


def _rounded_rect(x, y, x0, y0, x1, y1, radius):
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    hx, hy = (x1 - x0) / 2.0 - radius, (y1 - y0) / 2.0 - radius
    qx = abs(x - cx) - hx
    qy = abs(y - cy) - hy
    outside = math.hypot(max(qx, 0.0), max(qy, 0.0))
    return outside + min(max(qx, qy), 0.0) - radius


def _triangle(x, y):
    """Signed distance to the bubble tail (positive outside)."""
    best = float("inf")
    inside = True
    pts = TAIL
    for i in range(3):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % 3]
        ex, ey = bx - ax, by - ay
        wx, wy = x - ax, y - ay
        t = max(0.0, min(1.0, (wx * ex + wy * ey) / (ex * ex + ey * ey)))
        best = min(best, math.hypot(wx - ex * t, wy - ey * t))
        if ex * wy - ey * wx < 0:
            inside = False
    return -best if inside else best


def _shape(x, y):
    """Signed distance to the bubble outline (bubble + tail union)."""
    return min(_rounded_rect(x, y, 14.0, 14.0, 50.0, 42.0, 5.5),
               _triangle(x, y) - STROKE * 0.2)


def _sample(x, y):
    """Return RGBA for a point in the 64x64 design space."""
    if _rounded_rect(x, y, 4.75, 4.75, 59.25, 59.25, 9.25) > 0:
        return (0, 0, 0, 0)
    colour = BG + (255,)
    for cx, cy, dot in DOTS:
        if math.hypot(x - cx, y - cy) <= 2.9:
            return dot + (255,)
    if abs(_shape(x, y)) <= STROKE:
        colour = INK + (255,)
    return colour


def _render(size):
    scale = 64.0 / size
    rows = []
    for py in range(size):
        row = bytearray()
        for px in range(size):
            acc = [0.0, 0.0, 0.0, 0.0]
            for sy in range(3):
                for sx in range(3):
                    x = (px + (sx + 0.5) / 3.0) * scale
                    y = (py + (sy + 0.5) / 3.0) * scale
                    r, g, b, a = _sample(x, y)
                    acc[0] += r * a
                    acc[1] += g * a
                    acc[2] += b * a
                    acc[3] += a
            if acc[3]:
                row += bytes((int(acc[0] / acc[3] + 0.5),
                              int(acc[1] / acc[3] + 0.5),
                              int(acc[2] / acc[3] + 0.5),
                              int(acc[3] / 9.0 + 0.5)))
            else:
                row += b"\x00\x00\x00\x00"
        rows.append(bytes(row))
    return rows


def _png(size):
    raw = b"".join(b"\x00" + row for row in _render(size))

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main():
    ASSETS.mkdir(parents=True, exist_ok=True)
    frames = {size: _png(size) for size in SIZES}
    (ASSETS / "icon.png").write_bytes(frames[256])

    entries = struct.pack("<HHH", 0, 1, len(SIZES))
    offset = 6 + 16 * len(SIZES)
    blobs = b""
    for size in SIZES:
        data = frames[size]
        dim = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32,
                               len(data), offset)
        offset += len(data)
        blobs += data
    (ASSETS / "icon.ico").write_bytes(entries + blobs)
    print("wrote", ASSETS / "icon.ico", "and", ASSETS / "icon.png")


if __name__ == "__main__":
    main()
