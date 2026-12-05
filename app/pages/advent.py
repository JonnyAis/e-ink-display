"""Advent calendar: a 5x5 grid of numbered doors, December 1 to 25 only.

Past doors stand open and show their little picture, future doors are closed with their number, and today's door
opens in a short animation on the big card at the right (the hero). On the 25th the card turns black and says
Merry Christmas. Outside December 1-25 there is nothing to show, so the page skips itself; nobody has to switch it
on or off.

Every frame is pure black/white, so after the first full refresh the door can open with the fast A2 mode, like the
slow-build greeting. All pictures are drawn with Pillow shapes; there are no image assets.

    frames = advent_frames(date(2026, 12, 4))   # [(image, hold_seconds), ...] or None out of season
"""
from __future__ import annotations

import logging
import math
from datetime import date
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from app import style as s

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]

FIRST, LAST = 1, 25            # December days the calendar runs
COLS = 5
CELL_GAP = 20
HERO_W = 632                   # the right-hand card (today's door)
DOOR_W, DOOR_H = 440, 520      # the big door on the card
OPENING = (1.0, 0.62, 0.3)     # how far the big door is shut in each frame before it stands open
OPEN = 0.12
FRAME_S = 0.8                  # hold per opening frame; the open door gets the rest of show_s

# What is behind each door: (caption, picture). Day 25 is the finale.
DOORS = {
    1: ("Snowflake", "snowflake"), 2: ("Mitten", "mitten"), 3: ("Candle", "candle"), 4: ("Hanukkah", "menorah"),
    5: ("Bell", "bell"), 6: ("Gingerbread", "gingerbread"), 7: ("Ornament", "ornament"), 8: ("Cocoa", "mug"),
    9: ("Holly", "holly"), 10: ("Star", "star"), 11: ("Jingle bells", "bell"), 12: ("Candy cane", "cane"),
    13: ("Present", "gift"), 14: ("Moon", "moon"), 15: ("Santa hat", "hat"), 16: ("Sled", "sled"),
    17: ("Warm wishes", "heart"), 18: ("Lights", "bulb"), 19: ("Cookie", "cookie"), 20: ("Snow globe", "globe"),
    21: ("Wreath", "wreath"), 22: ("Snowman", "snowman"), 23: ("Wish", "star"), 24: ("Stockings", "stocking"),
    25: ("Merry Christmas!", "tree"),
}


# Every built-in picture `icon()` can draw. Doors in config.toml may name one of these.
PICTURES = ("star", "tree", "snowflake", "bell", "gift", "snowman", "cane", "ornament", "candle", "mitten", "heart",
            "moon", "stocking", "gingerbread", "mug", "hat", "sled", "bulb", "cookie", "globe", "wreath", "holly", "menorah",
            "flag_england", "flag_scotland")
# Default captions for pictures that name something (used when a door picks the picture without a caption).
PICTURE_CAPTIONS = {"flag_england": "England", "flag_scotland": "Scotland"}


def in_season(day: date) -> bool:
    return day.month == 12 and FIRST <= day.day <= LAST


# ------------------------------------------------------------------ pictures ----
# Each picture is drawn in a box of `size` around (cx, cy), in `fg` on a `bg` background, so it also works
# white-on-black. Coordinates are in half-sizes (u), -1..1 across the box.

def _star_pts(cx, cy, r, inner=0.42, n=5):
    return [(cx + (r if k % 2 == 0 else r * inner) * math.cos(math.pi * k / n - math.pi / 2),
             cy + (r if k % 2 == 0 else r * inner) * math.sin(math.pi * k / n - math.pi / 2)) for k in range(2 * n)]


def icon(d, kind, cx, cy, size, fg=s.INK, bg=s.PAPER):
    u = size / 2
    lw = max(3, round(size / 16))

    def P(x, y):
        return (cx + x * u, cy + y * u)

    def box(x0, y0, x1, y1):
        return (*P(x0, y0), *P(x1, y1))

    def dot(x, y, r, fill=fg, **kw):
        d.ellipse(box(x - r, y - r, x + r, y + r), fill=fill, **kw)

    def poly(pts, **kw):
        d.polygon([P(x, y) for x, y in pts], **kw)

    def line(pts, fill=fg, width=lw, **kw):
        d.line([P(x, y) for x, y in pts], fill=fill, width=width, **kw)

    if kind == "star":
        d.polygon(_star_pts(cx, cy + 0.08 * u, 0.95 * u), fill=fg)
    elif kind == "tree":
        poly([(0, -0.62), (0.38, -0.12), (-0.38, -0.12)], fill=fg)
        poly([(0, -0.38), (0.6, 0.2), (-0.6, 0.2)], fill=fg)
        poly([(0, -0.08), (0.82, 0.58), (-0.82, 0.58)], fill=fg)
        d.rectangle(box(-0.13, 0.58, 0.13, 0.9), fill=fg)
        d.polygon(_star_pts(*P(0, -0.74), 0.24 * u), fill=fg)
        for x, y in ((-0.15, 0.0), (0.2, 0.3), (-0.35, 0.4)):
            dot(x, y, 0.07, fill=bg)
    elif kind == "snowflake":
        for k in range(6):
            a = math.pi / 3 * k + math.pi / 2
            c, sn = math.cos(a), math.sin(a)
            line([(0, 0), (0.9 * c, 0.9 * sn)])
            for side in (1, -1):
                b = a + side * math.pi / 4
                line([(0.55 * c, 0.55 * sn), (0.55 * c + 0.3 * math.cos(b), 0.55 * sn + 0.3 * math.sin(b))])
        dot(0, 0, 0.12)
    elif kind == "bell":
        d.ellipse(box(-0.12, -0.98, 0.12, -0.74), outline=fg, width=lw)
        d.ellipse(box(-0.45, -0.8, 0.45, 0.05), fill=fg)
        poly([(-0.45, -0.38), (0.45, -0.38), (0.72, 0.5), (-0.72, 0.5)], fill=fg)
        d.rounded_rectangle(box(-0.85, 0.44, 0.85, 0.62), radius=0.09 * u, fill=fg)
        dot(0, 0.76, 0.16)
    elif kind == "gift":
        d.rectangle(box(-0.7, -0.22, 0.7, 0.85), fill=fg)
        d.rectangle(box(-0.82, -0.46, 0.82, -0.2), fill=fg)
        d.rectangle(box(-0.1, -0.46, 0.1, 0.85), fill=bg)
        line([(-0.82, -0.2), (0.82, -0.2)], fill=bg, width=max(2, lw // 2))
        d.ellipse(box(-0.5, -0.88, -0.04, -0.46), outline=fg, width=lw)
        d.ellipse(box(0.04, -0.88, 0.5, -0.46), outline=fg, width=lw)
    elif kind == "snowman":
        d.ellipse(box(-0.5, -0.1, 0.5, 0.9), fill=bg, outline=fg, width=lw)
        line([(-0.45, 0.25), (-0.9, -0.05)])
        line([(0.45, 0.25), (0.9, -0.05)])
        d.ellipse(box(-0.33, -0.71, 0.33, -0.05), fill=bg, outline=fg, width=max(2, lw * 2 // 3))
        d.rectangle(box(-0.24, -0.98, 0.24, -0.68), fill=fg)
        line([(-0.4, -0.68), (0.4, -0.68)])
        dot(-0.12, -0.45, 0.06)
        dot(0.12, -0.45, 0.06)
        poly([(0, -0.36), (0.25, -0.3), (0, -0.26)], fill=fg)
        for y in (0.2, 0.42, 0.64):
            dot(0, y, 0.06)
    elif kind == "cane":
        d.arc(box(-0.6, -0.9, 0.2, -0.1), 180, 360, fill=fg, width=round(0.24 * u))
        d.rectangle(box(-0.04, -0.5, 0.2, 0.88), fill=fg)
        for y in (-0.25, 0.1, 0.45, 0.8):
            line([(-0.04, y + 0.06), (0.2, y - 0.08)], fill=bg, width=max(2, lw // 2))
    elif kind == "ornament":
        d.ellipse(box(-0.12, -0.95, 0.12, -0.7), outline=fg, width=max(2, lw // 2))
        d.rectangle(box(-0.2, -0.72, 0.2, -0.5), fill=fg)
        dot(0, 0.18, 0.7)
        line([(-0.7 + 0.2 * k, 0.18 + (0.1 if k % 2 else -0.1)) for k in range(8)], fill=bg)
    elif kind == "menorah":
        # Nine candles: four each side and a taller shamash in the middle, on curved arms and a stand.
        base = 0.18
        for k in range(-4, 5):
            x = k * 0.2
            top = -0.42 if k == 0 else -0.28
            d.rectangle(box(x - 0.055, top, x + 0.055, base - (0 if k == 0 else 0.02)), fill=fg)
            poly([(x - 0.05, top - 0.04), (x + 0.05, top - 0.04), (x, top - 0.24)], fill=fg)
        for k in range(1, 5):
            r = k * 0.2
            d.arc(box(-r, base - r, r, base + r), 0, 180, fill=fg, width=max(3, lw * 2 // 3))
        line([(0, base), (0, 0.8)], width=round(0.12 * u))
        d.rounded_rectangle(box(-0.5, 0.74, 0.5, 0.88), radius=0.06 * u, fill=fg)
    elif kind == "candle":
        d.ellipse(box(-0.17, -0.68, 0.17, -0.34), fill=fg)
        poly([(-0.16, -0.54), (0.16, -0.54), (0, -0.95)], fill=fg)
        line([(0, -0.34), (0, -0.2)], width=max(2, lw // 2))
        d.rectangle(box(-0.26, -0.2, 0.26, 0.8), fill=fg)
        d.rounded_rectangle(box(-0.55, 0.78, 0.55, 0.92), radius=0.07 * u, fill=fg)
    elif kind == "mitten":
        d.ellipse(box(-0.8, -0.3, -0.3, 0.12), fill=fg)
        d.rounded_rectangle(box(-0.45, -0.85, 0.45, 0.42), radius=0.42 * u, fill=fg)
        d.rectangle(box(-0.5, 0.42, 0.5, 0.85), fill=bg, outline=fg, width=lw)
    elif kind == "heart":
        dot(-0.36, -0.25, 0.42)
        dot(0.36, -0.25, 0.42)
        poly([(-0.76, -0.12), (0.76, -0.12), (0, 0.82)], fill=fg)
    elif kind == "moon":
        dot(-0.08, 0, 0.82)
        dot(0.32, -0.25, 0.68, fill=bg)
        d.polygon(_star_pts(*P(0.42, -0.32), 0.2 * u), fill=fg)
    elif kind == "stocking":
        d.rectangle(box(-0.35, -0.62, 0.15, 0.45), fill=fg)
        d.rounded_rectangle(box(-0.35, 0.1, 0.72, 0.78), radius=0.32 * u, fill=fg)
        d.rectangle(box(-0.48, -0.92, 0.28, -0.6), fill=bg, outline=fg, width=lw)
    elif kind == "gingerbread":
        dot(0, -0.6, 0.3)
        line([(-0.68, -0.18), (0.68, -0.18)], width=round(0.3 * u))
        for x in (-0.68, 0.68):
            dot(x, -0.18, 0.15)
        d.rounded_rectangle(box(-0.36, -0.36, 0.36, 0.4), radius=0.16 * u, fill=fg)
        for sx in (-1, 1):
            line([(0.18 * sx, 0.3), (0.45 * sx, 0.8)], width=round(0.3 * u))
            dot(0.45 * sx, 0.8, 0.15)
        for x in (-0.11, 0.11):
            dot(x, -0.65, 0.06, fill=bg)
        for y in (-0.12, 0.12):
            dot(0, y, 0.07, fill=bg)
    elif kind == "mug":
        d.ellipse(box(0.12, -0.05, 0.78, 0.55), outline=fg, width=round(0.14 * u))
        d.rounded_rectangle(box(-0.6, -0.25, 0.35, 0.85), radius=0.14 * u, fill=fg)
        for x in (-0.38, -0.12, 0.14):
            line([(x, -0.36), (x + 0.1, -0.52), (x, -0.68), (x + 0.1, -0.86)], width=max(3, lw * 2 // 3))
    elif kind == "hat":
        poly([(-0.62, 0.45), (0.6, 0.45), (0.36, -0.2), (0.72, 0.1), (0.18, -0.62), (-0.18, -0.6)], fill=fg)
        dot(0.72, 0.12, 0.18, fill=bg, outline=fg, width=lw)
        d.rounded_rectangle(box(-0.8, 0.4, 0.8, 0.8), radius=0.18 * u, fill=bg, outline=fg, width=lw)
    elif kind == "sled":
        line([(-0.9, 0.55), (0.62, 0.55)])
        d.arc(box(0.42, 0.15, 0.82, 0.55), 270, 90, fill=fg, width=lw)
        for x in (-0.55, 0.2):
            line([(x, 0.1), (x, 0.55)])
        d.rounded_rectangle(box(-0.82, -0.18, 0.45, 0.14), radius=0.1 * u, fill=fg)
    elif kind == "bulb":
        line([(-0.95, -0.82), (-0.45, -0.66), (0, -0.62), (0.45, -0.66), (0.95, -0.82)], width=max(2, lw // 2))
        d.rectangle(box(-0.2, -0.64, 0.2, -0.3), fill=fg)
        d.ellipse(box(-0.38, -0.38, 0.38, 0.82), fill=fg)
        for y in (-0.52, -0.41):
            line([(-0.2, y), (0.2, y)], fill=bg, width=max(2, lw // 3))
    elif kind == "cookie":
        dot(0, 0, 0.82)
        for x, y, r in ((-0.35, -0.3, 0.1), (0.25, -0.4, 0.08), (0.1, 0.05, 0.11), (-0.4, 0.3, 0.08),
                        (0.42, 0.28, 0.1), (-0.05, 0.5, 0.08)):
            dot(x, y, r, fill=bg)
    elif kind == "globe":
        poly([(-0.55, 0.45), (0.55, 0.45), (0.72, 0.88), (-0.72, 0.88)], fill=fg)
        d.ellipse(box(-0.68, -0.85, 0.68, 0.5), fill=bg, outline=fg, width=lw)
        poly([(0, -0.45), (0.28, 0.2), (-0.28, 0.2)], fill=fg)
        for x, y in ((-0.35, -0.45), (0.3, -0.55), (0.4, -0.15), (-0.42, -0.05), (0.02, -0.68)):
            dot(x, y, 0.05)
    elif kind == "wreath":
        dot(0, -0.1, 0.8)
        dot(0, -0.1, 0.42, fill=bg)
        for k in range(10):
            a = 2 * math.pi * k / 10
            dot(0.61 * math.cos(a), -0.1 + 0.61 * math.sin(a), 0.06, fill=bg)
        for sx in (-1, 1):
            poly([(0, 0.66), (0.42 * sx, 0.45), (0.42 * sx, 0.9)], fill=fg, outline=bg, width=max(2, lw // 2))
        dot(0, 0.66, 0.1, fill=fg, outline=bg, width=max(2, lw // 2))
    elif kind == "holly":
        for a in (math.radians(165), math.radians(15)):
            c, sn = math.cos(a), math.sin(a)

            def at(t, w):
                return (t * c - w * sn, t * sn + w * c)
            poly([at(0, 0), at(0.25, 0.28), at(0.5, 0.17), at(0.72, 0.28), at(0.95, 0),
                  at(0.72, -0.28), at(0.5, -0.17), at(0.25, -0.28)], fill=fg)
            line([at(0.08, 0), at(0.85, 0)], fill=bg, width=max(2, lw // 3))
        for x, y in ((-0.18, -0.2), (0.18, -0.2), (0, -0.48)):
            dot(x, y, 0.19, fill=fg, outline=bg, width=max(2, lw // 2))
    elif kind in ("flag_england", "flag_scotland"):
        # Public-domain national flags, in black and white: England's red cross is black on white; Scotland's
        # blue field is black with the white saltire.
        x0, y0, x1, y1 = box(-0.95, -0.62, 0.95, 0.62)
        pole = max(3, lw // 2)
        if kind == "flag_england":
            d.rectangle((x0, y0, x1, y1), fill=bg, outline=fg, width=pole)
            bar = 0.2 * u
            d.rectangle((x0, cy - bar / 2, x1, cy + bar / 2), fill=fg)
            d.rectangle((cx - bar / 2, y0, cx + bar / 2, y1), fill=fg)
        else:
            d.rectangle((x0, y0, x1, y1), fill=fg)
            w = round(0.2 * u)
            d.line((x0, y0, x1, y1), fill=bg, width=w)
            d.line((x0, y1, x1, y0), fill=bg, width=w)
    else:
        raise KeyError(f"no picture called {kind!r}")


# -------------------------------------------------------------- your doors ----
# config.toml can replace any door (see docs/CONFIG.md):
#
#     [advent.doors]
#     4 = { caption = "Our team", image = "assets/advent/team.png" }   # your own picture (kept out of git)
#     5 = { caption = "Snow day", picture = "snowflake" }             # or one of PICTURES
#
# Image paths are relative to the app folder; assets/ is git-ignored and never touched by a deploy. Logos and
# photos are turned into a black-and-white silhouette. A missing or broken image falls back to the built-in door.

def doors_from_config():
    """{day: (caption, picture name or image Path)} for every door, with config.toml's overrides applied."""
    from app import config
    doors = dict(DOORS)
    custom = config.get("advent.doors", {}) or {}
    for key, entry in custom.items():
        try:
            day = int(key)
            if not FIRST <= day <= LAST or not isinstance(entry, dict):
                raise ValueError("needs a day from 1 to 25 and { caption = ..., image/picture = ... }")
            caption = str(entry.get("caption", doors[day][0])).strip() or doors[day][0]
            if entry.get("image"):
                path = Path(str(entry["image"])).expanduser()
                path = path if path.is_absolute() else ROOT / path
                if not path.is_file():
                    raise ValueError(f"image not found: {path}")
                doors[day] = (caption, path)
            elif entry.get("picture"):
                if entry["picture"] not in PICTURES:
                    raise ValueError(f"unknown picture {entry['picture']!r}; built-in: {', '.join(PICTURES)}")
                if "caption" not in entry:
                    caption = PICTURE_CAPTIONS.get(entry["picture"], caption)
                doors[day] = (caption, entry["picture"])
            else:
                doors[day] = (caption, doors[day][1])
        except (ValueError, TypeError) as e:
            log.warning("advent door %s skipped: %s", key, e)
    return doors


@lru_cache(maxsize=128)
def _silhouette(path, size, mtime):
    """A logo or photo as a black-on-white silhouette that fits a size x size box (cached per file version)."""
    with Image.open(path) as im:
        im = im.convert("RGBA")
        flat = Image.new("RGBA", im.size, (255, 255, 255, 255))
        flat.alpha_composite(im)
        gray = ImageOps.autocontrast(flat.convert("L"))
    bbox = ImageOps.invert(gray).getbbox()          # trim white margins so the logo fills its box
    if bbox:
        gray = gray.crop(bbox)
    gray.thumbnail((size, size), Image.LANCZOS)
    return gray.point(lambda v: s.PAPER if v >= 200 else s.INK)   # anything not near-white becomes ink


def picture(img, d, what, cx, cy, size, fg=s.INK, bg=s.PAPER):
    """Draw a door's picture: a built-in name, or an image file as a silhouette in fg."""
    if not isinstance(what, Path):
        icon(d, what, cx, cy, size, fg, bg)
        return
    try:
        sil = _silhouette(str(what), int(size), what.stat().st_mtime)
    except OSError as e:
        log.warning("advent picture %s could not be read: %s", what, e)
        icon(d, "star", cx, cy, size, fg, bg)
        return
    mask = ImageOps.invert(sil)                      # ink where the logo is
    img.paste(fg, (int(cx - sil.width / 2), int(cy - sil.height / 2)), mask)


# --------------------------------------------------------------------- page ----

def _grid(img, d, doors, day, opened_today, top):
    """The 5x5 door grid; returns its right edge."""
    avail = s.PANEL[1] - s.MARGIN - top
    cell = (avail - (COLS - 1) * CELL_GAP) // COLS
    for n in range(FIRST, LAST + 1):
        r, c = divmod(n - 1, COLS)
        x0, y0 = s.MARGIN + c * (cell + CELL_GAP), top + r * (cell + CELL_GAP)
        x1, y1 = x0 + cell, y0 + cell
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        open_ = n < day or (n == day and opened_today)
        if open_:
            fg, bg = (s.PAPER, s.INK) if n == day else (s.INK, s.PAPER)
            if n == day:
                d.rounded_rectangle((x0, y0, x1, y1), radius=24, fill=s.INK)
            else:
                d.rounded_rectangle((x0, y0, x1, y1), radius=24, outline=s.INK, width=s.RULE)
            s.draw(d, (x0 + 18, y0 + 10), str(n), "LABEL", fill=fg, bold=True)
            picture(img, d, doors[n][1], cx + 12, cy + 20, int(cell * 0.56), fg, bg)
        else:
            d.rounded_rectangle((x0, y0, x1, y1), radius=24, outline=s.INK, width=s.RULE_HEAVY)
            if n == day:   # today's door, still shut: a second frame marks it
                d.rounded_rectangle((x0 + 14, y0 + 14, x1 - 14, y1 - 14), radius=14, outline=s.INK, width=s.RULE)
            s.draw(d, (cx, cy), str(n), "DISPLAY", anchor="mm")
            d.ellipse((x1 - 40, cy - 9, x1 - 22, cy + 9), fill=s.INK)
    return s.MARGIN + COLS * cell + (COLS - 1) * CELL_GAP


def _sparkle(d, cx, cy, r, fill):
    pts = [(cx + (r if k % 2 == 0 else r * 0.28) * math.cos(math.pi / 4 * k - math.pi / 2),
            cy + (r if k % 2 == 0 else r * 0.28) * math.sin(math.pi / 4 * k - math.pi / 2)) for k in range(8)]
    d.polygon(pts, fill=fill)


def _door(d, box, shut, number, fg, bg):
    """The big door in its frame. shut = 1.0 closed .. ~0.1 wide open (hinged on the left, swinging toward you)."""
    x0, y0, x1, y1 = box
    w = (x1 - x0) * shut
    lean = (1 - shut) * 70                     # the free edge comes toward you, so it looks taller
    pts = [(x0, y0), (x0 + w, y0 - lean), (x0 + w, y1 + lean), (x0, y1)]
    d.polygon(pts, fill=bg, outline=fg, width=s.RULE_HEAVY)
    if shut >= 0.99:
        d.rectangle((x0 + 40, y0 + 40, x1 - 40, y1 - 40), outline=fg, width=s.RULE)
        s.draw(d, ((x0 + x1) // 2, (y0 + y1) // 2), str(number), "HERO", fill=fg, anchor="mm")
    knob_x = x0 + w - max(18, 34 * shut)
    d.ellipse((knob_x - 12, (y0 + y1) // 2 - 12, knob_x + 12, (y0 + y1) // 2 + 12), fill=fg)


def _hero(img, d, doors, day, shut, left, top):
    x0, y0, x1, y1 = left, top, s.PANEL[0] - s.MARGIN, s.PANEL[1] - s.MARGIN
    finale = day == LAST
    fg, _ = s.card(d, (x0, y0, x1, y1), urgent=finale)
    bg = s.INK if finale else s.PAPER
    cx = (x0 + x1) // 2
    inner = x1 - x0 - 2 * (s.MARGIN + s.SAFE_EDGE)
    s.draw(d, (cx, y0 + 48), f"Door {day}", "HEADING", fill=fg, anchor="ma")

    door = (cx - DOOR_W // 2, y0 + 170, cx + DOOR_W // 2, y0 + 170 + DOOR_H)
    d.rectangle((door[0] - 14, door[1] - 14, door[2] + 14, door[3] + 14), outline=fg, width=s.RULE_HEAVY)
    caption, what = doors[day]
    if shut < 0.99:
        picture(img, d, what, (door[0] + door[2]) // 2 + 30, (door[1] + door[3]) // 2, 340, fg, bg)
    _door(d, door, shut, day, fg, bg)
    if shut == OPEN:
        for sx, sy, r in ((door[2] + 2, door[1] - 50, 40), (door[2] - 20, door[3] + 54, 30), (x0 + 60, y0 + 150, 26)):
            _sparkle(d, sx, sy, r, fg)

    y = door[3] + 70
    if finale:
        if shut == OPEN:
            for line in _two_lines(d, caption, "DISPLAY", inner) or ("Merry", "Christmas!"):
                s.draw(d, (cx, y), line, "DISPLAY", fill=fg, anchor="ma")
                y += 110
        return
    if shut == OPEN:
        if s.text_width(d, caption, "DISPLAY") <= inner:
            s.draw(d, (cx, y), caption, "DISPLAY", fill=fg, anchor="ma")
        else:   # a longer caption gets two smaller lines
            lines = _two_lines(d, caption, "HEADING", inner) or (s.fit_text(d, caption, "HEADING", inner),)
            for i, line in enumerate(lines):
                s.draw(d, (cx, y - 22 + 70 * i), line, "HEADING", fill=fg, anchor="ma")
    y += 140
    d.line((x0 + s.MARGIN + s.SAFE_EDGE, y, x1 - s.MARGIN - s.SAFE_EDGE, y), fill=fg, width=s.RULE)
    left_days = LAST - day
    big, small = (("Tomorrow", "is Christmas") if left_days == 1 else (f"{left_days} days", "until Christmas"))
    s.draw(d, (cx, y + 28), big, "DISPLAY", fill=fg, anchor="ma")
    s.draw(d, (cx, y + 128), small, "BODY", fill=fg, anchor="ma")


def _two_lines(d, text, role, max_w):
    """Split text at the space that best balances two lines that each fit; None if there is no such split."""
    words = text.split()
    best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        wa, wb = s.text_width(d, a, role), s.text_width(d, b, role)
        if wa <= max_w and wb <= max_w and (best is None or max(wa, wb) < best[0]):
            best = (max(wa, wb), (a, b))
    return best[1] if best else None


def render_advent(day: date, shut: float = OPEN, size=s.PANEL, doors=None):
    """One frame: the grid plus today's door, `shut` from 1.0 (closed) to OPEN. Pure black/white.

    doors: {day: (caption, picture)}; defaults to the built-in DOORS (pass doors_from_config() for yours).
    """
    doors = doors or DOORS
    if size != s.PANEL:
        raise ValueError("the advent page is laid out for the full panel")
    img, d = s.new_canvas(size)
    s.header(img, "Advent calendar", clock_text=s.fmt_date(day))
    top = s.HEADER_H + s.MARGIN
    right = _grid(img, d, doors, day.day, shut == OPEN, top)
    _hero(img, d, doors, day.day, shut, right + s.MARGIN, top)
    return img.point(lambda v: s.PAPER if v >= 128 else s.INK)   # A2-safe: no gray anti-aliasing


def advent_frames(day: date, size=s.PANEL, show_s: float = 15.0, doors=None):
    """Today's door opening, as [(image, hold_seconds), ...]; None outside December 1-25."""
    if not in_season(day):
        return None
    step = min(FRAME_S, 0.4 * show_s / len(OPENING))
    frames = [(render_advent(day, shut, size, doors), step) for shut in OPENING]
    frames.append((render_advent(day, OPEN, size, doors), max(show_s - step * len(OPENING), step)))
    return frames
