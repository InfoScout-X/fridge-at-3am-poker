#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M.

Writes a deterministic 1024x1024 PNG to /output/entry.png
(or to argv[1] when given). Pure Python standard library: a tiny
supersampled rasteriser plus a hand-rolled PNG encoder, so the
program needs no Pillow, no fonts, no network and no input files.
Two runs write byte-identical output.

The scene: poker night on the middle shelf. The milk carton deals
in a green visor, the cheese wedge grins over a mountain of pea
chips, a pickle plays it cool behind sunglasses, and the egg is
sweating through its hand. The little wall clock says 3:00.
"""

import math
import os
import struct
import sys
import zlib

SIZE = 1024
SS = 2                      # supersampling factor for anti-aliasing
W = SIZE * SS


class Canvas:
    """RGB canvas drawn in 1024-space, stored at SS resolution."""

    def __init__(self):
        self.px = bytearray(W * W * 3)

    def _span(self, x0, x1, y, color, alpha=255):
        """Fill one horizontal run in device pixels."""
        if y < 0 or y >= W:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        base = (y * W + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 255:
            self.px[base:base + n * 3] = bytes(color) * n
            return
        a = alpha / 255.0
        inv = 1.0 - a
        r, g, b = color
        px = self.px
        for i in range(base, base + n * 3, 3):
            px[i] = int(px[i] * inv + r * a)
            px[i + 1] = int(px[i + 1] * inv + g * a)
            px[i + 2] = int(px[i + 2] * inv + b * a)

    def rect(self, x0, y0, x1, y1, color, alpha=255):
        for y in range(int(y0 * SS), int(y1 * SS)):
            self._span(int(x0 * SS), int(x1 * SS) - 1, y, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=255):
        for dy in range(-int(ry * SS), int(ry * SS) + 1):
            t = dy / (ry * SS)
            if abs(t) > 1:
                continue
            half = rx * SS * math.sqrt(1 - t * t)
            self._span(int(cx * SS - half), int(cx * SS + half),
                       int(cy * SS) + dy, color, alpha)

    def circle(self, cx, cy, r, color, alpha=255):
        self.ellipse(cx, cy, r, r, color, alpha)

    def polygon(self, points, color, alpha=255):
        pts = [(x * SS, y * SS) for x, y in points]
        ys = [p[1] for p in pts]
        for y in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            for i in range(len(pts)):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % len(pts)]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    nodes.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._span(int(nodes[i]), int(nodes[i + 1]), y, color, alpha)

    def line(self, x0, y0, x1, y1, width, color, alpha=255):
        """Thick round-capped line, stamped with circles."""
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist * SS / max(1.0, width * SS * 0.4)))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                        width / 2, color, alpha)

    def rounded(self, x0, y0, x1, y1, r, color, alpha=255):
        self.rect(x0 + r, y0, x1 - r, y1, color, alpha)
        self.rect(x0, y0 + r, x1, y1 - r, color, alpha)
        for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                       (x0 + r, y1 - r), (x1 - r, y1 - r)):
            self.circle(cx, cy, r, color, alpha)

    def outline_ellipse(self, cx, cy, rx, ry, width, color, alpha=255):
        steps = 90
        prev = None
        for i in range(steps + 1):
            a = 2 * math.pi * i / steps
            p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev:
                self.line(prev[0], prev[1], p[0], p[1], width, color, alpha)
            prev = p

    def downsample(self):
        """Average SSxSS blocks down to SIZE x SIZE raw RGB rows."""
        rows = []
        px = self.px
        for y in range(SIZE):
            row = bytearray()
            for x in range(SIZE):
                r = g = b = 0
                for dy in range(SS):
                    base = ((y * SS + dy) * W + x * SS) * 3
                    for dx in range(SS):
                        i = base + dx * 3
                        r += px[i]
                        g += px[i + 1]
                        b += px[i + 2]
                n = SS * SS
                row += bytes((r // n, g // n, b // n))
            rows.append(bytes(row))
        return rows


def rot(points, cx, cy, deg):
    a = math.radians(deg)
    return [(cx + (x - cx) * math.cos(a) - (y - cy) * math.sin(a),
             cy + (x - cx) * math.sin(a) + (y - cy) * math.cos(a))
            for x, y in points]


# Palette -----------------------------------------------------------------
NAVY = (10, 16, 38)
WALL = (196, 226, 233)
WALL_DARK = (150, 193, 205)
SHELF = (232, 246, 248)
INK = (24, 30, 46)
CREAM = (255, 250, 238)
BLUE = (43, 108, 196)
GREEN_FELT = (24, 122, 74)
GREEN_DARK = (15, 84, 50)
WOOD = (122, 74, 40)
YELLOW = (250, 196, 52)
YELLOW_DARK = (222, 158, 30)
PICKLE = (74, 150, 62)
PICKLE_DARK = (48, 108, 44)
RED = (214, 54, 62)
PINK = (248, 168, 178)


def eye(c, x, y, r=11, look=(0, 0), lid=0.0, lid_color=None):
    c.circle(x, y, r + 3, CREAM)
    c.circle(x + look[0], y + look[1], r * 0.55, INK)
    c.circle(x + look[0] + 3, y + look[1] - 3, 3, CREAM)
    if lid:
        c.rect(x - r - 4, y - r - 4, x + r + 4, y - r + lid * 2 * r,
               lid_color or INK)


def card(c, cx, cy, deg, suit):
    pts = rot([(cx - 27, cy - 39), (cx + 27, cy - 39),
               (cx + 27, cy + 39), (cx - 27, cy + 39)], cx, cy, deg)
    c.polygon([(x + 4, y + 5) for x, y in pts], INK, alpha=70)
    c.polygon(pts, CREAM)
    for i in range(len(pts)):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % len(pts)]
        c.line(x0, y0, x1, y1, 4, (190, 198, 205))
    c.circle(cx, cy, 10, suit)
    c.circle(cx - 16, cy - 26, 5, suit)
    c.circle(cx + 16, cy + 26, 5, suit)


def chip_stack(c, cx, cy, color, n):
    for i in range(n):
        c.ellipse(cx, cy - i * 11, 30, 11, color)
        c.ellipse(cx, cy - i * 11 - 3, 30, 11, tuple(
            min(255, v + 34) for v in color))


def draw():
    c = Canvas()

    # Night kitchen around the open fridge.
    c.rect(0, 0, SIZE, SIZE, NAVY)
    for x, y, r in ((70, 120, 3), (950, 90, 3), (60, 700, 2),
                    (965, 620, 3), (90, 930, 2), (940, 940, 2)):
        c.circle(x, y, r, (210, 220, 245))

    # Fridge interior.
    c.rounded(96, 44, 928, 980, 36, (226, 240, 244))
    c.rounded(122, 70, 902, 954, 26, WALL)
    c.rect(122, 70, 176, 954, WALL_DARK)          # left inner wall shade
    c.rect(848, 70, 902, 954, WALL_DARK)          # right inner wall shade

    # Bulb and its glow.
    for r, a in ((210, 26), (150, 34), (96, 46)):
        c.circle(512, 128, r, (255, 224, 130), alpha=a)
    c.polygon([(512, 150), (210, 760), (814, 760)], (255, 232, 160), alpha=34)
    c.rect(488, 70, 536, 104, (120, 132, 140))
    c.circle(512, 132, 34, (255, 238, 170))
    c.circle(512, 132, 34, (255, 214, 92), alpha=120)
    c.circle(500, 120, 10, CREAM)

    # Clock on the back wall: 3:00 sharp.
    c.circle(782, 196, 74, INK)
    c.circle(782, 196, 64, CREAM)
    for i in range(12):
        a = math.pi * i / 6
        c.circle(782 + 50 * math.sin(a), 196 - 50 * math.cos(a),
                 6 if i % 3 == 0 else 3, INK)
    c.line(782, 196, 782, 152, 10, INK)           # minute hand up
    c.line(782, 196, 826, 196, 12, RED)           # hour hand on 3
    c.circle(782, 196, 8, INK)

    # Top shelf with sleepers.
    c.rect(176, 306, 848, 322, SHELF)
    c.rect(176, 322, 848, 330, WALL_DARK)
    # Jam jar asleep, Zzz drifting up.
    c.rounded(216, 222, 300, 306, 16, (176, 44, 74))
    c.rect(210, 204, 306, 226, (240, 200, 70))
    eye(c, 244, 262, 8, lid=0.85, lid_color=(176, 44, 74))
    eye(c, 274, 262, 8, lid=0.85, lid_color=(176, 44, 74))
    for zx, zy, s in ((322, 196, 15), (352, 162, 20), (390, 120, 26)):
        c.line(zx, zy, zx + s, zy, 6, BLUE)
        c.line(zx + s, zy, zx, zy + s, 6, BLUE)
        c.line(zx, zy + s, zx + s, zy + s, 6, BLUE)
    # Ketchup bottle standing guard, half asleep.
    c.rounded(636, 216, 696, 306, 18, RED)
    c.polygon([(648, 216), (684, 216), (674, 182), (658, 182)], RED)
    c.rect(654, 168, 678, 184, CREAM)
    eye(c, 656, 254, 7, lid=0.55, lid_color=RED)
    eye(c, 678, 254, 7, lid=0.55, lid_color=RED)

    # ---- The players (behind the table first) ----
    # Milk carton, the dealer, in a green visor.
    c.polygon([(330, 420), (392, 356), (454, 420)], BLUE)
    c.rect(330, 420, 454, 700, CREAM)
    c.rect(330, 420, 454, 452, BLUE)
    c.ellipse(360, 648, 30, 38, (52, 52, 60))     # cow spots, clear of face
    c.ellipse(442, 616, 20, 28, (52, 52, 60))
    c.ellipse(392, 436, 88, 18, GREEN_DARK)       # visor brim
    c.polygon([(336, 436), (448, 436), (434, 402), (350, 402)], GREEN_FELT)
    eye(c, 366, 490, 12, look=(5, 4))            # smug, watching cheese
    eye(c, 420, 490, 12, look=(5, 4))
    c.line(348, 466, 384, 460, 7, INK)
    c.line(402, 460, 438, 466, 7, INK)
    c.line(368, 532, 416, 524, 7, INK)            # flat dealer mouth
    c.circle(338, 522, 13, PINK, alpha=170)
    c.circle(448, 522, 13, PINK, alpha=170)
    c.rect(330, 556, 454, 600, BLUE)              # label band
    c.polygon([(392, 562), (378, 586), (406, 586)], CREAM)  # milk drop
    c.circle(392, 586, 14, CREAM)

    # Cheese wedge, grinning, all in.
    c.polygon([(540, 740), (840, 740), (840, 380)], YELLOW)
    c.polygon([(540, 740), (840, 740), (840, 686), (596, 686)], YELLOW_DARK)
    for hx, hy, hr in ((798, 468, 26), (682, 662, 22), (802, 648, 17),
                       (768, 586, 15)):
        c.circle(hx, hy, hr, YELLOW_DARK)
        c.circle(hx - 4, hy - 4, hr - 7, (238, 178, 42))
    eye(c, 742, 540, 12, look=(-5, 3))
    eye(c, 794, 540, 12, look=(-5, 3))
    c.polygon([(732, 580), (808, 580), (798, 614), (742, 614)], CREAM)
    for tx in (752, 770, 788):
        c.line(tx, 582, tx, 612, 4, INK)
    c.line(732, 580, 808, 580, 6, INK)

    # ---- Poker table ----
    c.ellipse(512, 766, 340, 118, WOOD)
    c.ellipse(512, 754, 322, 106, GREEN_FELT)
    c.ellipse(512, 754, 254, 78, GREEN_DARK, alpha=90)
    # The pot: pea chips and bottle-cap money in the middle.
    chip_stack(c, 452, 772, RED, 4)
    chip_stack(c, 512, 784, BLUE, 5)
    chip_stack(c, 572, 772, YELLOW, 3)
    for px, py in ((486, 744), (540, 746), (512, 734), (468, 790),
                   (556, 792)):
        c.circle(px, py, 11, (96, 196, 84))
        c.circle(px - 3, py - 3, 4, (170, 230, 150))

    # Arms reaching in with cards.
    c.line(452, 612, 528, 688, 20, CREAM)         # milk deals
    c.circle(532, 690, 15, CREAM)
    card(c, 566, 694, 22, RED)
    c.line(652, 668, 606, 724, 20, YELLOW)        # cheese pushes chips in
    c.circle(602, 728, 15, YELLOW)

    # Pickle, front left, sunglasses on, unbothered.
    c.ellipse(212, 724, 62, 168, PICKLE)
    c.ellipse(192, 724, 30, 150, PICKLE_DARK, alpha=110)
    for bx, by in ((228, 620), (244, 700), (220, 792), (196, 660)):
        c.circle(bx, by, 7, (140, 205, 110))
    c.rounded(146, 600, 278, 644, 20, INK)        # sunglasses
    c.rect(202, 612, 222, 626, INK)
    c.line(162, 610, 196, 634, 7, (120, 140, 160))
    c.line(232, 610, 264, 634, 7, (120, 140, 160))
    c.line(196, 682, 232, 682, 7, INK)            # poker face
    c.line(262, 740, 338, 712, 18, PICKLE)
    card(c, 350, 726, -18, INK)
    card(c, 386, 742, 6, RED)

    # Egg, front right, sweating through a terrible hand.
    c.ellipse(816, 742, 74, 108, CREAM)
    c.ellipse(816, 742, 74, 108, (240, 226, 196), alpha=70)
    eye(c, 788, 716, 12, look=(-4, -3))
    eye(c, 842, 716, 12, look=(-4, -3))
    c.line(772, 694, 800, 680, 7, INK)            # worried brows
    c.line(858, 694, 830, 680, 7, INK)
    c.ellipse(816, 776, 15, 19, INK)              # small o mouth
    c.circle(756, 748, 14, PINK, alpha=190)
    c.circle(876, 748, 14, PINK, alpha=190)
    for sx, sy in ((724, 664), (906, 640), (892, 700)):
        c.polygon([(sx, sy - 22), (sx - 12, sy + 8), (sx + 12, sy + 8)],
                  (110, 190, 240))
        c.circle(sx, sy + 8, 12, (110, 190, 240))
    c.line(762, 790, 688, 750, 16, CREAM)
    card(c, 656, 756, 18, BLUE)
    card(c, 692, 774, -8, INK)

    # Shelf the game sits on, crumbs and a dropped pea.
    c.rect(176, 884, 848, 902, SHELF)
    c.rect(176, 902, 848, 910, WALL_DARK)
    for px, py in ((300, 872), (716, 876), (512, 884)):
        c.circle(px, py, 6, (214, 178, 110))

    # Cold dark vignette at the corners: it is 3 a.m. after all.
    for i in range(46):
        a = int(120 * (1 - i / 46))
        c.rect(122 + i, 70, 124 + i, 954, NAVY, alpha=a // 3)
        c.rect(900 - i, 70, 902 - i, 954, NAVY, alpha=a // 3)
    return c


def png_bytes(rows):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + row for row in rows)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "/output/entry.png"
    data = png_bytes(draw().downsample())
    parent = os.path.dirname(out)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(out, "wb") as fh:
        fh.write(data)
    print(f"wrote {out} ({len(data)} bytes, {SIZE}x{SIZE})")


if __name__ == "__main__":
    main()
