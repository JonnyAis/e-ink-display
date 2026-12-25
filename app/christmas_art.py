"""Shared Christmas drawings: reindeer, sleigh, house, stocking, ornament, stars and snow.

White on a black night, in the two A2-safe inks only (style.INK and style.PAPER). Used by the Christmas greeting
styles (app/greetings/holiday.py) and the Christmas pages (app/pages/christmas.py). Plain Pillow shapes, no text.
"""
from __future__ import annotations

import math
import random

from PIL import Image

from app import style as s


def bw(img):
    """Snap anti-aliased edges to pure black/white, so the fast A2 mode shows exactly this frame."""
    return img.point(lambda v: s.PAPER if v >= 128 else s.INK)


def night(size):
    from PIL import ImageDraw
    img = Image.new("L", size, s.INK)
    return img, ImageDraw.Draw(img)


def flake(d, cx, cy, r, fill=s.PAPER):
    """A six-armed snowflake with a pair of little branches on each arm."""
    w = max(3, int(r // 6))
    for k in range(6):
        a = math.pi / 3 * k + math.pi / 2
        ex, ey = cx + r * math.cos(a), cy + r * math.sin(a)
        d.line((cx, cy, ex, ey), fill=fill, width=w)
        bx, by = cx + r * 0.6 * math.cos(a), cy + r * 0.6 * math.sin(a)
        for side in (-1, 1):
            b = a + side * math.pi / 4
            d.line((bx, by, bx + r * 0.35 * math.cos(b), by + r * 0.35 * math.sin(b)), fill=fill, width=w)


def dot_snow(d, box, n, seed, fall=0, r=(5, 7, 9)):
    """Little round snowflakes spread over box (x0, y0, x1, y1); `fall` moves them down (wrapping round)."""
    rng = random.Random(seed)
    x0, y0, x1, y1 = box
    for _ in range(n):
        x, y, rr = rng.uniform(x0, x1), rng.uniform(y0, y1), rng.choice(r)
        y = y0 + (y - y0 + fall * rr / 7) % max(1, (y1 - y0))
        x += 10 * math.sin((y + x) / 80)
        d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=s.PAPER)


def star(d, cx, cy, r, points=5, inner=0.45, fill=s.PAPER, rot=-math.pi / 2):
    pts = []
    for k in range(points * 2):
        a = math.pi / points * k + rot
        rr = r if k % 2 == 0 else r * inner
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, fill=fill)


def twinkle(d, cx, cy, r):
    """A four-point sparkle."""
    star(d, cx, cy, r, points=4, inner=0.28)


def sky_stars(d, box, n, seed, phase=0):
    """A starry sky: small dots, and every so often a sparkle that changes with `phase`."""
    rng = random.Random(seed)
    x0, y0, x1, y1 = box
    for i in range(n):
        x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
        if (i + phase) % 7 == 0:
            twinkle(d, x, y, 16)
        else:
            rr = rng.choice((3, 4, 5))
            d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=s.PAPER)


def hills(d, W, H, top, seed=0):
    """Snowy ground: a soft white hill line from top down to the bottom edge. Returns the polygon's points."""
    pts = [(x, top + 26 * math.sin(x / 210 + seed) + 14 * math.sin(x / 77 + seed)) for x in range(0, W + 1, 12)]
    d.polygon(pts + [(W, H), (0, H)], fill=s.PAPER)
    return pts


def tree(d, cx, base, w, h, shine=True, fill=s.PAPER, hole=s.INK):
    """A three-tier pine with ornaments (holes) on a little trunk, star on top."""
    d.rectangle((cx - w * 0.1, base - h * 0.12, cx + w * 0.1, base), fill=fill)
    for t in range(3):
        bottom = base - h * 0.12 - t * h * 0.26
        half = w / 2 * (1 - t * 0.24)
        top = bottom - h * 0.42
        d.polygon([(cx - half, bottom), (cx + half, bottom), (cx, top)], fill=fill)
    rr = max(5, w * 0.05)
    for ox, oy in ((-0.24, -0.22), (0.18, -0.3), (-0.08, -0.46), (0.12, -0.62), (-0.12, -0.76), (0.28, -0.18)):
        x, y = cx + ox * w, base + oy * h
        d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=hole)
    star(d, cx, base - h * 0.12 - h * 0.52 - h * 0.42 + 4, w * 0.13, fill=fill)
    if shine:
        sx, sy, r = cx, base - h * 1.06 + 4, w * 0.13
        for k in range(8):
            a = 2 * math.pi * k / 8 + math.pi / 8
            d.line((sx + r * 1.3 * math.cos(a), sy + r * 1.3 * math.sin(a),
                    sx + r * 1.8 * math.cos(a), sy + r * 1.8 * math.sin(a)), fill=fill, width=4)


def house(d, x, base, w, h, lit=True):
    """A cozy cottage: snowy roof, chimney with smoke puffs, glowing windows and a wreath on the door."""
    wall_top = base - h * 0.55
    d.rectangle((x, wall_top, x + w, base), fill=s.PAPER)
    # chimney, then the roof over it
    d.rectangle((x + w * 0.68, base - h * 1.02, x + w * 0.8, wall_top - h * 0.1), fill=s.PAPER)
    for i, r in enumerate((14, 20, 27)):
        cx, cy = x + w * 0.74 + i * 22, base - h * 1.1 - i * 46
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=s.PAPER, width=5)
    d.polygon([(x - w * 0.1, wall_top + 4), (x + w / 2, base - h), (x + w * 1.1, wall_top + 4)], fill=s.PAPER)
    d.line((x - w * 0.1, wall_top + 8, x + w * 1.1, wall_top + 8), fill=s.INK, width=6)   # the eave
    # windows: dark panes when off, bright with a cross when lit
    ww, wh = w * 0.2, h * 0.17
    for wx in (x + w * 0.12, x + w * 0.68):
        wy = wall_top + h * 0.1
        d.rectangle((wx, wy, wx + ww, wy + wh), fill=s.INK)
        if lit:
            d.rectangle((wx + 8, wy + 8, wx + ww - 8, wy + wh - 8), fill=s.PAPER)
            d.line((wx + ww / 2, wy, wx + ww / 2, wy + wh), fill=s.INK, width=6)
            d.line((wx, wy + wh / 2, wx + ww, wy + wh / 2), fill=s.INK, width=6)
    # door with a wreath
    dx0, dx1 = x + w * 0.4, x + w * 0.6
    d.rectangle((dx0, base - h * 0.34, dx1, base), fill=s.INK)
    cx, cy, r = (dx0 + dx1) / 2, base - h * 0.24, w * 0.055
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=s.PAPER, width=6)


def reindeer(d, x, y, scale=1.0, facing=-1, phase=0, nose=False, fill=s.PAPER):
    """A leaping reindeer, its body centred at (x, y). facing -1 = heading left. phase 0/1 swaps the legs.
    nose=True gives it a shining nose (with rays)."""
    f = facing
    S = scale

    def P(px, py):
        return (x + f * px * S, y + py * S)

    d.ellipse((x - 70 * S, y - 28 * S, x + 70 * S, y + 28 * S), fill=fill)              # body
    d.polygon([P(45, -12), P(78, -60), P(98, -52), P(72, 6)], fill=fill)                 # neck
    hx, hy = P(100, -62)
    d.ellipse((hx - 24 * S, hy - 17 * S, hx + 24 * S, hy + 17 * S), fill=fill)          # head
    d.polygon([P(112, -70), P(140, -60), P(138, -48), P(110, -50)], fill=fill)           # muzzle
    d.polygon([P(88, -76), P(80, -96), P(96, -80)], fill=fill)                           # ear
    w = max(3, int(6 * S))
    for side in (0, 1):                                                                   # antlers
        bx, by = P(96 - side * 14, -76)
        tx, ty = P(78 - side * 30, -140)
        d.line((bx, by, tx, ty), fill=fill, width=w)
        for k, (ox, oy) in enumerate(((10, -100), (-4, -118))):
            sx, sy = P(96 - side * 14 + (ox - 10) * 0.6 - side * 6 * k, oy)
            ex, ey = P(110 - side * 14 + ox * 0.8 - side * 16, oy - 24)
            d.line((sx, sy, ex, ey), fill=fill, width=w)
    d.polygon([P(-66, -10), P(-92, -30), P(-80, 4)], fill=fill)                          # tail
    lw = max(4, int(9 * S))
    if phase % 2 == 0:   # stretched out: front legs forward, back legs back
        legs = (((50, 16), (96, 44)), ((36, 18), (84, 58)), ((-50, 16), (-100, 40)), ((-38, 18), (-92, 56)))
    else:                # tucked under
        legs = (((50, 16), (70, 60)), ((36, 18), (40, 66)), ((-50, 16), (-40, 64)), ((-38, 18), (-64, 60)))
    for a, b in legs:
        d.line((*P(*a), *P(*b)), fill=fill, width=lw)
    if nose:
        nx, ny = P(142, -56)
        r = 12 * S
        d.ellipse((nx - r, ny - r, nx + r, ny + r), fill=fill)
        for k in range(8):
            a = 2 * math.pi * k / 8
            d.line((nx + r * 1.7 * math.cos(a), ny + r * 1.7 * math.sin(a),
                    nx + r * 2.8 * math.cos(a), ny + r * 2.8 * math.sin(a)), fill=fill, width=max(3, int(4 * S)))


def sleigh(d, x, y, scale=1.0, facing=-1, phase=0, reindeer_n=2, fill=s.PAPER):
    """Santa's sleigh with `reindeer_n` reindeer pulling it, the sleigh's middle at (x, y), heading `facing`."""
    f, S = facing, scale

    def P(px, py):
        return (x + f * px * S, y + py * S)

    d.polygon([P(-70, -40), P(60, -40), P(80, -10), P(60, 30), P(-60, 30), P(-90, -60), P(-70, -60)], fill=fill)
    d.line((*P(-80, 52), *P(80, 52)), fill=fill, width=max(4, int(8 * S)))               # runner
    d.arc((P(70, 22)[0] - 24 * S, y + 22 * S, P(70, 22)[0] + 24 * S, y + 70 * S),
          start=-90 if f < 0 else 90, end=90 if f < 0 else 270, fill=fill, width=max(4, int(8 * S)))
    for px in (-40, 40):
        d.line((*P(px, 30), *P(px, 52)), fill=fill, width=max(3, int(6 * S)))
    sx, sy = P(-10, -62)                                                                  # Santa
    d.ellipse((sx - 34 * S, sy - 30 * S, sx + 34 * S, sy + 30 * S), fill=fill)
    hx, hy = P(4, -112)
    d.ellipse((hx - 22 * S, hy - 22 * S, hx + 22 * S, hy + 22 * S), fill=fill)
    d.polygon([P(-14, -128), P(20, -132), P(-30, -170)], fill=fill)                       # hat
    bx, by = P(-34, -178)
    d.ellipse((bx - 9 * S, by - 9 * S, bx + 9 * S, by + 9 * S), fill=fill)
    d.polygon([P(-60, -40), P(-50, -96), P(-20, -90), P(-28, -40)], fill=fill)            # sack
    lead = None
    for i in range(reindeer_n):
        rx, ry = P(200 + i * 190, -20)
        reindeer(d, rx, ry, 0.7 * S, facing=f, phase=phase + i, nose=(i == reindeer_n - 1), fill=fill)
        lead = (rx, ry)
    if lead:
        d.line((*P(80, -20), *P(200 + (reindeer_n - 1) * 190 + 40, -24)), fill=fill, width=max(2, int(3 * S)))


def stocking(d, x, y, w, h, fill=s.PAPER):
    """A Christmas stocking hanging from (x, y) top-left: a fluffy cuff, the leg, a toe pointing right."""
    cuff_h = h * 0.2
    d.rounded_rectangle((x - w * 0.06, y, x + w * 0.66, y + cuff_h), radius=int(cuff_h / 2), fill=fill)
    leg_x0, leg_x1 = x, x + w * 0.6
    d.rectangle((leg_x0, y + cuff_h, leg_x1, y + h * 0.7), outline=fill, width=8)
    foot_top = y + h * 0.5
    d.rounded_rectangle((leg_x0, foot_top, x + w, y + h), radius=int(h * 0.25), outline=fill, width=8)
    d.rectangle((leg_x0 + 8, foot_top - 4, leg_x1 - 8, y + h * 0.72), fill=s.INK)        # open the leg into the foot
    for k in range(3):                                                                    # stripes
        yy = y + cuff_h + (k + 1) * (h * 0.5 - cuff_h) / 3.2
        d.line((leg_x0 + 8, yy, leg_x1 - 8, yy), fill=fill, width=12)
    d.ellipse((x + w * 0.74, y + h * 0.72, x + w * 0.9, y + h * 0.88), fill=fill)         # a star patch on the toe
    d.rectangle((x + w * 0.28, y - 40, x + w * 0.34, y), fill=fill)                       # the hanging loop/hook


def candy_cane(d, x, y, h, fill=s.PAPER):
    """A candy cane, hook at the top, standing at (x, y) bottom."""
    w = max(10, int(h * 0.12))
    d.line((x, y, x, y - h * 0.75), fill=fill, width=w)
    r = h * 0.16
    d.arc((x, y - h * 0.75 - r, x + 2 * r, y - h * 0.75 + r), start=180, end=360, fill=fill, width=w)
    d.line((x + 2 * r, y - h * 0.75, x + 2 * r, y - h * 0.62), fill=fill, width=w)
    for k in range(5):
        yy = y - h * 0.1 - k * h * 0.13
        d.line((x - w / 2, yy, x + w / 2, yy - w * 0.6), fill=s.INK, width=max(3, w // 4))


def present(d, x, y, w, h, fill=s.PAPER):
    """A wrapped present standing at (x, y) bottom-left, with ribbon and bow (cut out in black)."""
    d.rectangle((x, y - h, x + w, y), fill=fill)
    d.rectangle((x + w * 0.44, y - h, x + w * 0.56, y), fill=s.INK)
    d.rectangle((x, y - h * 0.62, x + w, y - h * 0.5), fill=s.INK)
    cx, cy = x + w / 2, y - h
    d.ellipse((cx - w * 0.32, cy - h * 0.3, cx - 2, cy + 4), outline=fill, width=8)
    d.ellipse((cx + 2, cy - h * 0.3, cx + w * 0.32, cy + 4), outline=fill, width=8)


def ornament(d, cx, cy, r, fill=s.PAPER, pattern=0):
    """A round bauble centred at (cx, cy), cap and hook on top, with a cut-out pattern (0 stars, 1 zig-zag)."""
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill)
    d.rectangle((cx - r * 0.22, cy - r - r * 0.2, cx + r * 0.22, cy - r + r * 0.08), fill=fill)
    d.ellipse((cx - r * 0.12, cy - r * 1.4, cx + r * 0.12, cy - r * 1.14), outline=fill, width=max(4, int(r * 0.05)))
    band = r * 0.12
    for k in (-1, 1):
        yy = cy + k * r * 0.45
        half = math.sqrt(max(0.0, r * r - (yy - cy) ** 2))
        d.rectangle((cx - half, yy - band / 2, cx + half, yy + band / 2), fill=s.INK)
    if pattern == 0:
        for k in range(-1, 2):
            star(d, cx + k * r * 0.5, cy, r * 0.16, fill=s.INK)
    else:
        pts = [(cx - r * 0.85 + i * r * 0.2125, cy + (r * 0.14 if i % 2 else -r * 0.14)) for i in range(9)]
        d.line(pts, fill=s.INK, width=max(5, int(r * 0.07)))
    d.ellipse((cx - r * 0.62, cy - r * 0.78, cx - r * 0.38, cy - r * 0.54), fill=s.INK)   # a glint


def garland(d, W, y, sag=60, fill=s.PAPER):
    """A swagged garland of little leaves along the top, from x=0 to x=W at height y."""
    for x in range(0, W + 1, 24):
        yy = y + sag * abs(math.sin(math.pi * x / (W / 3)))
        d.ellipse((x - 18, yy - 12, x + 18, yy + 12), fill=fill)
        d.ellipse((x - 6, yy + 6, x + 6, yy + 18), fill=s.INK)
