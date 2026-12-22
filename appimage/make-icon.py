#!/usr/bin/env python3
"""Generate the AppImage icon: 256x256, dark background, 4 colored zone bars.

Pillow is used when available; otherwise a stdlib zlib PNG writer draws the
same picture. Run from anywhere:  python3 appimage/make-icon.py
Writes appimage/recipe/arena-7-lighting.png (the Icon= target of the .desktop).
"""
import os
import struct
import sys
import zlib

SIZE = 256
BG = (23, 26, 33, 255)          # dark card background
BAR_COLORS = [                    # one bar per lighting zone
    (255, 92, 92, 255),           # red
    (255, 176, 46, 255),          # amber
    (61, 220, 132, 255),          # green
    (91, 157, 255, 255),          # blue
]
BAR_W, BAR_GAP, BAR_H, RADIUS = 26, 18, 132, 13


def _bars():
    total = 4 * BAR_W + 3 * BAR_GAP
    x0 = (SIZE - total) // 2
    y0 = (SIZE - BAR_H) // 2
    return [(x0 + i * (BAR_W + BAR_GAP), y0, BAR_W, BAR_H, c)
            for i, c in enumerate(BAR_COLORS)]


def _in_rounded_rect(x, y, rx, ry, w, h, r):
    # Inside the axis-aligned box, with rounded corners of radius r.
    if not (rx <= x < rx + w and ry <= y < ry + h):
        return False
    cx = min(max(x, rx + r), rx + w - r)
    cy = min(max(y, ry + r), ry + h - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def draw_pixels():
    """RGBA pixel rows, 2x2 supersampled so the rounded bars stay smooth."""
    bars = _bars()
    rows = bytearray()
    for py in range(SIZE):
        rows.append(0)  # filter: none
        for px in range(SIZE):
            acc = [0, 0, 0, 0]
            for sy in (0.25, 0.75):
                for sx in (0.25, 0.75):
                    x, y = px + sx, py + sy
                    rgba = BG
                    for rx, ry, w, h, c in bars:
                        if _in_rounded_rect(x, y, rx, ry, w, h, RADIUS):
                            rgba = c
                            break
                    for i in range(3):
                        acc[i] += rgba[i]
                    acc[3] += rgba[3]
            rows.extend(bytes(v // 4 for v in acc))
    return bytes(rows)


def write_png_stdlib(path):
    raw = draw_pixels()

    def chunk(tag, data):
        return (struct.pack('>I', len(data)) + tag + data
                + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff))

    png = (b'\x89PNG\r\n\x1a\n'
           + chunk(b'IHDR', struct.pack('>IIBBBBB', SIZE, SIZE, 8, 6, 0, 0, 0))
           + chunk(b'IDAT', zlib.compress(raw, 9))
           + chunk(b'IEND', b''))
    with open(path, 'wb') as f:
        f.write(png)


def write_png_pillow(path):
    from PIL import Image, ImageDraw
    img = Image.new('RGBA', (SIZE, SIZE), BG)
    d = ImageDraw.Draw(img)
    for rx, ry, w, h, c in _bars():
        d.rounded_rectangle((rx, ry, rx + w, ry + h), radius=RADIUS, fill=c)
    img.save(path, 'PNG')


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        'recipe', 'arena-7-lighting.png')
    try:
        import PIL  # noqa: F401
    except ImportError:
        write_png_stdlib(out)
    else:
        write_png_pillow(out)
    print(f"Wrote {out}")


if __name__ == '__main__':
    main()
