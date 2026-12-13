#!/usr/bin/env python3
"""Never Been in the Kitchen -- one-image entry.

A prim orange tabby sits bolt upright, chin high, pupils slid far away
from the evidence, whistling innocently. Both front paws are dusted
solid white with flour, one cheek carries a white flour pawprint, and
a trail of big white pawprints leads in a straight diagonal from a
tipped-over FLOUR sack straight to the cat. Case closed.

Pure Python 3.13 standard library: a tiny span-fill rasterizer draws
the scene at 2x supersampling, box-downsamples to 1024x1024, and
encodes the PNG by hand with zlib + struct. Deterministic output.
"""

import math
import os
import random
import struct
import zlib

SIZE = 1024          # final image is SIZE x SIZE
SS = 2               # supersampling factor for anti-aliasing
W = SIZE * SS
H = SIZE * SS

# ---------------------------------------------------------------- palette
WALL = (11, 76, 88)          # deep teal, dark enough for flour to pop
BASEBOARD = (232, 220, 196)
FLOOR = (178, 102, 63)       # warm terracotta
FLOOR_LIGHT = (192, 114, 71)
PLANK = (150, 80, 46)
SHADOW = (140, 74, 42)

ORANGE = (240, 138, 36)
STRIPE = (198, 100, 20)
CREAM = (255, 243, 220)
PINK = (242, 160, 168)
NOSE = (232, 106, 122)
DARK = (74, 44, 24)          # warm outline brown
PUPIL = (32, 25, 20)
EYE_WHITE = (255, 252, 244)

FLOUR = (255, 255, 255)
FLOUR_SHADE = (233, 224, 205)
PRINT_SHADE = (146, 78, 44)
SACK = (199, 154, 99)        # burlap
SACK_DARK = (166, 124, 72)
SACK_INNER = (70, 48, 30)
LABEL = (245, 235, 210)
LABEL_TEXT = (90, 58, 30)


class Canvas:
    """RGB bytearray canvas; all drawing coords are in 1024-space."""

    def __init__(self, color):
        self.px = bytearray(bytes(color) * (W * H))

    def _span(self, y, x0, x1, cb):
        """Fill one row span (device pixels, x1 exclusive)."""
        if y < 0 or y >= H:
            return
        x0 = max(0, x0)
        x1 = min(W, x1)
        if x1 <= x0:
            return
        i = (y * W + x0) * 3
        self.px[i:i + (x1 - x0) * 3] = cb * (x1 - x0)

    def rect(self, x0, y0, x1, y1, color):
        cb = bytes(color)
        for y in range(int(y0 * SS), int(y1 * SS)):
            self._span(y, int(x0 * SS), int(x1 * SS), cb)

    def ellipse(self, cx, cy, rx, ry, color):
        cb = bytes(color)
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        for y in range(int(cy - ry), int(cy + ry) + 1):
            t = (y + 0.5 - cy) / ry
            if abs(t) >= 1.0:
                continue
            half = rx * math.sqrt(1.0 - t * t)
            self._span(y, int(cx - half), int(cx + half), cb)

    def rot_ellipse(self, cx, cy, rx, ry, deg, color):
        """Ellipse rotated by deg degrees (screen coords, y down)."""
        cb = bytes(color)
        a = math.radians(deg)
        ca, sa = math.cos(a), math.sin(a)
        reach = math.hypot(rx, ry)
        x_lo, x_hi = int((cx - reach) * SS), int((cx + reach) * SS)
        y_lo, y_hi = int((cy - reach) * SS), int((cy + reach) * SS)
        for y in range(max(0, y_lo), min(H, y_hi) + 1):
            dy = (y + 0.5) / SS - cy
            row = y * W * 3
            for x in range(max(0, x_lo), min(W, x_hi) + 1):
                dx = (x + 0.5) / SS - cx
                u = (dx * ca + dy * sa) / rx
                v = (-dx * sa + dy * ca) / ry
                if u * u + v * v <= 1.0:
                    i = row + x * 3
                    self.px[i:i + 3] = cb

    def polygon(self, points, color):
        cb = bytes(color)
        pts = [(x * SS, y * SS) for x, y in points]
        ys = [p[1] for p in pts]
        n = len(pts)
        for y in range(int(min(ys)), int(max(ys)) + 1):
            yc = y + 0.5
            hits = []
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= yc < y1) or (y1 <= yc < y0):
                    hits.append(x0 + (yc - y0) * (x1 - x0) / (y1 - y0))
            hits.sort()
            for i in range(0, len(hits) - 1, 2):
                self._span(y, int(hits[i]), int(hits[i + 1]), cb)

    def line(self, x0, y0, x1, y1, width, color):
        """Thick round-capped line via circle stamps."""
        r = width / 2.0
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist / max(1.0, r * 0.55)))
        for i in range(steps + 1):
            t = i / steps
            self.ellipse(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                         r, r, color)

    def arc(self, cx, cy, rx, ry, deg0, deg1, width, color,
            taper_to=None):
        """Thick elliptical arc; angles in degrees, y down."""
        span = abs(deg1 - deg0)
        steps = max(2, int(span * max(rx, ry) / 220.0))
        for i in range(steps + 1):
            t = i / steps
            a = math.radians(deg0 + (deg1 - deg0) * t)
            r = width / 2.0
            if taper_to is not None:
                r = r + (taper_to / 2.0 - r) * t
            self.ellipse(cx + rx * math.cos(a), cy + ry * math.sin(a),
                         r, r, color)

    def rounded_rect(self, x0, y0, x1, y1, rad, color):
        self.rect(x0 + rad, y0, x1 - rad, y1, color)
        self.rect(x0, y0 + rad, x1, y1 - rad, color)
        for cx, cy in ((x0 + rad, y0 + rad), (x1 - rad, y0 + rad),
                       (x0 + rad, y1 - rad), (x1 - rad, y1 - rad)):
            self.ellipse(cx, cy, rad, rad, color)

    def pawprint(self, cx, cy, scale, deg, color):
        """One print: big pad + four toes, toes pointing along deg."""
        a = math.radians(deg)
        ca, sa = math.cos(a), math.sin(a)

        def place(ox, oy, rx, ry):
            # local frame: +y toward the toes' front (direction of travel)
            wx = cx + (ox * ca - oy * sa) * scale
            wy = cy + (ox * sa + oy * ca) * scale
            self.rot_ellipse(wx, wy, rx * scale, ry * scale,
                             deg - 90.0, color)

        place(0, 9, 27, 21)                      # main pad
        for ox, oy in ((-24, -20), (-8, -30), (8, -30), (24, -20)):
            place(ox, oy, 10.5, 13)              # toes, just clear of pad


# ------------------------------------------------------------- 5x7 font
FONT = {
    "F": ("11111", "10000", "10000", "11110",
          "10000", "10000", "10000"),
    "L": ("10000", "10000", "10000", "10000",
          "10000", "10000", "11111"),
    "O": ("01110", "10001", "10001", "10001",
          "10001", "10001", "01110"),
    "U": ("10001", "10001", "10001", "10001",
          "10001", "10001", "01110"),
    "R": ("11110", "10001", "10001", "11110",
          "10100", "10010", "10001"),
}


def draw_text(cv, text, cx, cy, cell, color):
    width = (len(text) * 6 - 1) * cell
    x = cx - width / 2.0
    y = cy - 3.5 * cell
    for ch in text:
        glyph = FONT[ch]
        for row_i, row in enumerate(glyph):
            for col_i, bit in enumerate(row):
                if bit == "1":
                    cv.rect(x + col_i * cell, y + row_i * cell,
                            x + (col_i + 1) * cell + 1.2,
                            y + (row_i + 1) * cell + 1.2, color)
        x += 6 * cell


# ----------------------------------------------------------------- scene
def draw_room(cv):
    cv.rect(0, 0, SIZE, 652, WALL)
    cv.rect(0, 616, SIZE, 652, BASEBOARD)
    cv.rect(0, 616, SIZE, 622, (205, 190, 160))
    cv.rect(0, 652, SIZE, SIZE, FLOOR)
    cv.rect(0, 652, SIZE, 672, FLOOR_LIGHT)
    for y in (706, 758, 818, 886, 962):
        cv.rect(0, y, SIZE, y + 5, PLANK)
    for x, y in ((180, 672), (560, 706), (900, 672), (320, 758),
                 (760, 758), (120, 818), (520, 818), (880, 886),
                 (260, 886), (640, 962)):
        cv.rect(x, y, x + 5, y + 34, PLANK)


def draw_sack_and_flour(cv, rng):
    # ground shadow
    cv.ellipse(252, 846, 212, 30, SHADOW)

    # tipped sack body (dark outline pass, then burlap)
    cv.rot_ellipse(218, 706, 186, 130, -8, DARK)
    cv.rot_ellipse(218, 706, 178, 122, -8, SACK)
    # bottom shading band + fold creases
    cv.arc(218, 706, 158, 104, 18, 150, 15, SACK_DARK)
    cv.arc(196, 690, 128, 84, 200, 320, 7, SACK_DARK)
    cv.line(120, 640, 150, 782, 7, SACK_DARK)     # seam near sack bottom

    # label with FLOUR in bold block letters
    cv.rounded_rect(94, 638, 336, 730, 16, DARK)
    cv.rounded_rect(100, 644, 330, 724, 12, LABEL)
    draw_text(cv, "FLOUR", 215, 684, 7.4, LABEL_TEXT)

    # open mouth of the sack, spilling right
    cv.rot_ellipse(372, 730, 46, 80, -8, SACK_DARK)
    cv.rot_ellipse(376, 730, 36, 68, -8, SACK_INNER)
    cv.rot_ellipse(384, 742, 26, 52, -8, FLOUR)

    # spill stream down to the mound
    cv.polygon([(356, 776), (404, 792), (496, 852), (392, 860)], FLOUR)
    # spilled mound
    cv.ellipse(440, 856, 130, 44, FLOUR_SHADE)
    cv.ellipse(430, 846, 124, 44, FLOUR)
    cv.ellipse(398, 830, 64, 27, FLOUR)
    # dust specks scattered around the spill
    for _ in range(46):
        x = rng.gauss(430, 130)
        y = rng.gauss(852, 26)
        r = rng.uniform(2.0, 5.5)
        if 300 < x < 640 and 790 < y < 920:
            cv.ellipse(x, y, r, r * 0.7, FLOUR)


def draw_trail(cv):
    # one clear diagonal across the open foreground floor:
    # spilled mound -> cat's white paws, alternating feet, toes
    # pointing toward the cat. Drawn after the ground shadows and
    # before the cat, so the last print slips behind the tail.
    base = [(345, 905), (428, 924), (512, 938), (594, 946), (668, 950)]
    offsets = (-12, 12, -12, 12, -9)
    for (x, y), off in zip(base, offsets):
        px, py = x - 0.3 * off, y + 0.95 * off
        cv.pawprint(px, py + 5, 0.95, 74, PRINT_SHADE)    # soft shadow
        cv.pawprint(px, py, 0.95, 74, FLOUR)


def draw_cat(cv, rng):
    cx = 702

    # sitting body: haunches + chest, dark silhouette outline first
    cv.ellipse(cx, 796, 199, 155, DARK)
    cv.ellipse(cx, 628, 155, 203, DARK)
    cv.ellipse(cx, 796, 192, 148, ORANGE)
    cv.ellipse(cx, 628, 148, 196, ORANGE)
    # haunch stripes
    for sx, flip in ((548, 1), (856, -1)):
        for dy in (-46, 6, 58):
            cv.line(sx, 790 + dy, sx + 44 * flip, 806 + dy, 15, STRIPE)
    # cream belly
    cv.ellipse(cx, 712, 92, 128, CREAM)

    # tail curled tidily around the feet (outline, body, stripe bands)
    cv.arc(cx, 800, 198, 118, -28, 172, 74, DARK)
    cv.arc(cx, 800, 198, 118, -28, 172, 60, ORANGE, taper_to=50)
    for a0 in (6, 38, 70, 102, 134):
        a = math.radians(a0)
        cv.line(cx + 172 * math.cos(a), 800 + 92 * math.sin(a),
                cx + 224 * math.cos(a), 800 + 144 * math.sin(a),
                17, STRIPE)                       # ring band across tail

    # front legs, neatly together
    for lx in (672, 732):
        cv.ellipse(lx, 758, 30, 122, DARK)
        cv.ellipse(lx, 758, 26, 118, ORANGE)
        cv.line(lx - 16, 700, lx + 16, 700, 11, STRIPE)
    cv.line(cx, 716, cx, 852, 6, DARK)            # gap between legs

    # both paws dusted solid white with flour, ragged dust line
    for lx in (672, 732):
        cv.ellipse(lx, 842, 27, 54, FLOUR)
        for _ in range(16):
            x = lx + rng.uniform(-24, 24)
            y = rng.uniform(772, 812)
            r = rng.uniform(2.5, 6.0)
            cv.ellipse(x, y, r, r, FLOUR)
        cv.ellipse(lx, 892, 43, 32, DARK)
        cv.ellipse(lx, 892, 39, 28, FLOUR)
        cv.line(lx - 14, 878, lx - 14, 902, 5, (196, 178, 158))
        cv.line(lx + 14, 878, lx + 14, 902, 5, (196, 178, 158))
    cv.line(cx, 856, cx, 908, 6, (196, 178, 158))

    # ears with pink inners
    for sgn in (-1, 1):
        tip = (cx + 112 * sgn, 164)
        base_out = (cx + 140 * sgn, 312)
        base_in = (cx + 8 * sgn, 246)
        cv.polygon([tip, base_out, base_in], ORANGE)
        cv.line(tip[0], tip[1], base_out[0], base_out[1], 9, DARK)
        cv.line(tip[0], tip[1], base_in[0], base_in[1], 9, DARK)
        cv.polygon([(cx + 104 * sgn, 210), (cx + 122 * sgn, 296),
                    (cx + 44 * sgn, 262)], PINK)

    # head, chin up
    cv.ellipse(cx, 368, 165, 149, DARK)
    cv.ellipse(cx, 368, 158, 142, ORANGE)
    # forehead tabby stripes
    for dx, top in ((-58, 252), (-20, 240), (20, 240), (58, 252)):
        cv.line(cx + dx, top, cx + dx, top + 42, 14, STRIPE)
    # cheek stripes
    for sgn in (-1, 1):
        cv.line(cx + 128 * sgn, 392, cx + 152 * sgn, 402, 12, STRIPE)
        cv.line(cx + 124 * sgn, 428, cx + 148 * sgn, 442, 12, STRIPE)

    # cream muzzle
    cv.ellipse(cx, 440, 88, 58, CREAM)

    # eyes: pupils slid FAR right, away from the evidence
    for ex in (638, 766):
        cv.ellipse(ex, 362, 41, 47, DARK)
        cv.ellipse(ex, 362, 36, 42, EYE_WHITE)
        cv.ellipse(ex + 19, 360, 13, 20, PUPIL)
        cv.ellipse(ex + 14, 352, 5, 5, EYE_WHITE)
    # brows raised high in wounded innocence
    for ex in (638, 766):
        cv.arc(ex, 316, 46, 28, 198, 342, 13, DARK)

    # pink nose, dusted white on top
    cv.polygon([(676, 412), (728, 412), (702, 442)], NOSE)
    cv.line(676, 412, 728, 412, 7, DARK)
    cv.line(676, 412, 702, 442, 7, DARK)
    cv.line(728, 412, 702, 442, 7, DARK)
    cv.ellipse(cx, 415, 17, 6.5, FLOUR)          # flour dusted on nose
    cv.ellipse(cx - 9, 421, 4.5, 3.5, FLOUR)
    cv.ellipse(cx + 10, 422, 4, 3, FLOUR)

    # tiny innocent whistle-O mouth
    cv.line(cx, 442, cx, 456, 6, DARK)
    cv.ellipse(cx, 472, 14, 14, DARK)
    cv.ellipse(cx, 472, 8.5, 8.5, (122, 62, 52))

    # whiskers
    for sgn in (-1, 1):
        for y0, y1 in ((430, 408), (446, 446), (462, 484)):
            cv.line(cx + 62 * sgn, y0, cx + 186 * sgn, y1, 6, CREAM)

    # incriminating flour pawprint stamped on the left cheek,
    # over the whiskers so it reads at thumbnail size
    cv.pawprint(592, 414, 0.6, 60, FLOUR)


def render():
    cv = Canvas(WALL)
    rng = random.Random(20261213)
    draw_room(cv)
    draw_sack_and_flour(cv, rng)
    cv.ellipse(702, 956, 238, 36, SHADOW)         # cat ground shadow
    draw_trail(cv)
    draw_cat(cv, rng)
    return cv.px


def downsample(px):
    """Box-downsample the 2x canvas to SIZE x SIZE RGB bytes."""
    out = bytearray(SIZE * SIZE * 3)
    stride = W * 3
    for y in range(SIZE):
        r0 = (2 * y) * stride
        r1 = r0 + stride
        o = y * SIZE * 3
        for x in range(SIZE):
            i = r0 + 6 * x
            j = r1 + 6 * x
            out[o] = (px[i] + px[i + 3] + px[j] + px[j + 3] + 2) >> 2
            out[o + 1] = (px[i + 1] + px[i + 4] + px[j + 1]
                          + px[j + 4] + 2) >> 2
            out[o + 2] = (px[i + 2] + px[i + 5] + px[j + 2]
                          + px[j + 5] + 2) >> 2
            o += 3
    return bytes(out)


def encode_png(rgb):
    raw = bytearray()
    row = SIZE * 3
    for y in range(SIZE):
        raw.append(0)                       # filter: none
        raw += rgb[y * row:(y + 1) * row]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def main():
    png = encode_png(downsample(render()))
    if os.path.isdir("/output"):
        path = "/output/entry.png"
    else:
        path = os.path.join(os.getcwd(), "entry.png")
    with open(path, "wb") as fh:
        fh.write(png)
    print("wrote %s (%d bytes, %dx%d)" % (path, len(png), SIZE, SIZE))


if __name__ == "__main__":
    main()
