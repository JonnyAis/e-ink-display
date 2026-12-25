"""Christmas mode: a snow globe home screen and a Santa tracker, for Christmas Eve and Christmas Day only.

Opt in with `[christmas] enabled = true` in config.toml. On December 24 and 25 (the Pi's local date):
- the snow globe replaces the bus screen as the home screen (a cozy house in a globe, the time, and on Christmas
  Eve how long until Santa reaches you); app/main.py runs it,
- the Santa tracker joins the rotation,
- the other rotating pages (team, scores) step aside; the advent calendar and greetings keep going.
On the 26th everything goes back to normal by itself, without touching config.toml.

The tracker follows the "midnight wave" that NORAD's Santa tracker and its YouTube videos follow: Santa leaves the
North Pole when it is midnight at the date line (10:00 UTC on Christmas Eve, the first places at UTC+14) and visits
each time zone around its own midnight, heading west, until the last places at UTC-11. So when the screen says he is
over Paris, the NORAD map shows him in the same part of the world, and he reaches your house at your midnight.
The gift counter is an estimate from how many people live in the time zones he has passed.

Every frame is pure black/white (A2-safe), white on a night sky, full-bleed like the greetings.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timezone

from PIL import Image, ImageDraw

from app import christmas_art as art
from app import style as s

DAYS = (24, 25)
LAUNCH_OFFSET, LAST_OFFSET = 14.0, -11.0

# (UTC offset in hours, place, country, people there in billions - a rough share for the gift counter)
STOPS = (
    (14.0, "Kiritimati", "Kiribati", 0.0001),
    (13.0, "Nuku'alofa", "Tonga", 0.001),
    (12.0, "Auckland", "New Zealand", 0.006),
    (11.0, "Noumea", "New Caledonia", 0.003),
    (10.0, "Sydney", "Australia", 0.03),
    (9.0, "Tokyo", "Japan", 0.2),
    (8.0, "Beijing", "China", 1.7),
    (7.0, "Bangkok", "Thailand", 0.45),
    (6.0, "Dhaka", "Bangladesh", 0.25),
    (5.5, "New Delhi", "India", 1.45),
    (5.0, "Male", "Maldives", 0.35),
    (4.0, "Dubai", "United Arab Emirates", 0.12),
    (3.0, "Moscow", "Russia", 0.35),
    (2.0, "Cairo", "Egypt", 0.35),
    (1.0, "Paris", "France", 0.6),
    (0.0, "London", "England", 0.15),
    (-1.0, "Ponta Delgada", "Azores", 0.01),
    (-3.0, "Rio de Janeiro", "Brazil", 0.25),
    (-3.5, "St. John's", "Newfoundland", 0.001),
    (-4.0, "Halifax", "Canada", 0.1),
    (-5.0, "New York", "USA", 0.25),
    (-6.0, "Chicago", "USA", 0.2),
    (-7.0, "Denver", "USA", 0.03),
    (-8.0, "Los Angeles", "USA", 0.06),
    (-9.0, "Anchorage", "Alaska", 0.001),
    (-10.0, "Honolulu", "Hawaii", 0.002),
    (-11.0, "Pago Pago", "American Samoa", 0.001),
)
GIFTS_PER_PERSON = 1.1


def active(day: date) -> bool:
    """Christmas Eve or Christmas Day."""
    return day.month == 12 and day.day in DAYS


def enabled() -> bool:
    from app import config
    return config.get("christmas.enabled", False) is True


def on(day: date) -> bool:
    """Christmas mode is switched on in config.toml and today is the 24th or 25th."""
    return active(day) and enabled()


def _hours_in(now_utc: datetime) -> float:
    """Hours since 00:00 UTC on December 24 of this Christmas."""
    eve = datetime(now_utc.year, 12, 24, tzinfo=timezone.utc)
    return (now_utc - eve).total_seconds() / 3600


def _fmt_span(hours: float) -> str:
    mins = max(0, int(round(hours * 60)))
    h, m = divmod(mins, 60)
    return f"{h} h {m:02d} m" if h else f"{m} min"


def santa_status(now: datetime) -> dict:
    """Where Santa is at `now` (an aware datetime; its offset is "home").

    phase: "before" (still at the North Pole), "flying", "done" (back home). Also: place/country (where he is),
    next_place, gifts, progress (0..1 along the route), home_progress, home_in (hours until he reaches home, <=0
    once he has been), launch_in (hours until take-off).
    """
    home = now.utcoffset().total_seconds() / 3600
    t = _hours_in(now.astimezone(timezone.utc))
    zone = 24.0 - t                                   # the UTC offset where it is midnight right now
    span = LAUNCH_OFFSET - LAST_OFFSET
    out = {"home_in": (24.0 - home) - t, "launch_in": (24.0 - LAUNCH_OFFSET) - t,
           "home_progress": min(1.0, max(0.0, (LAUNCH_OFFSET - home) / span))}
    if zone > LAUNCH_OFFSET:
        return dict(out, phase="before", place="North Pole", country="getting ready", next_place=STOPS[0][1],
                    gifts=0, progress=0.0)
    if zone < LAST_OFFSET:
        return dict(out, phase="done", place="North Pole", country="home again", next_place=None,
                    gifts=round(sum(p for *_, p in STOPS) * GIFTS_PER_PERSON * 1e9), progress=1.0)
    reached = [st for st in STOPS if st[0] >= zone]
    ahead = [st for st in STOPS if st[0] < zone]
    cur = reached[-1]
    gifts = sum(p for *_, p in reached)
    if ahead:
        nxt = ahead[0]
        gifts += nxt[3] * (cur[0] - zone) / (cur[0] - nxt[0])    # part way through the next zone's people
    return dict(out, phase="flying", place=cur[1], country=cur[2], next_place=ahead[0][1] if ahead else None,
                gifts=round(gifts * GIFTS_PER_PERSON * 1e9), progress=(LAUNCH_OFFSET - zone) / span)


def tracker_window(now: datetime) -> bool:
    """The tracker shows from local midnight on Christmas Eve until noon on Christmas Day."""
    return now.month == 12 and (now.day == 24 or (now.day == 25 and now.hour < 12))


# ------------------------------------------------------------------ Santa tracker ---

def _route_point(W, u):
    """A point on the route arc: u=0 at the date line (right), u=1 at the far west (left)."""
    left, right = s.MARGIN + 160, W - s.MARGIN - 160
    return right - u * (right - left), 500 - 150 * math.sin(math.pi * u)


def _tracker(now, st, size, k):
    W, H = size
    edge = s.SAFE_EDGE + s.MARGIN
    img, d = art.night(size)
    art.sky_stars(d, (edge, 200, W - edge, 560), 46, seed=12, phase=k)
    s.draw(d, (edge, s.SAFE_EDGE + 30), "Santa Tracker", "TITLE", fill=s.PAPER)
    s.draw(d, (W - edge, s.SAFE_EDGE + 46), s.fmt_time(now), "DISPLAY", fill=s.PAPER, anchor="ra")

    # the route: done part solid, the rest dotted, with a dot for every stop and a house for home
    pts = [_route_point(W, i / 100) for i in range(101)]
    done = st["progress"]
    for i in range(100):
        u = i / 100
        if u < done:
            d.line((*pts[i], *pts[i + 1]), fill=s.PAPER, width=6)
        elif i % 3 == 0:
            d.line((*pts[i], *pts[i + 1]), fill=s.PAPER, width=4)
    for off, *_ in STOPS:
        x, y = _route_point(W, (LAUNCH_OFFSET - off) / (LAUNCH_OFFSET - LAST_OFFSET))
        d.ellipse((x - 9, y - 9, x + 9, y + 9), fill=s.PAPER)
    hx, hy = _route_point(W, st["home_progress"])
    art.house(d, hx - 45, hy - 20, 90, 110, lit=True)
    s.draw(d, (hx, hy + 6), "Home", "LABEL", fill=s.PAPER, anchor="ma")

    sc = 0.55
    u = max(0.0, done - (2 - k) * 0.006) if st["phase"] == "flying" else 0.0   # before/after: at the Pole
    sx, sy = _route_point(W, u)
    sx = min(max(sx, edge + 520 * sc), W - edge - 110 * sc)       # keep the whole team on screen
    art.sleigh(d, sx, sy - 75, sc, facing=-1, phase=k)

    # the words
    x = edge
    if st["phase"] == "before":
        lead, place, sub = "Santa is at the", "North Pole", f"Takes off in {_fmt_span(st['launch_in'])}"
    elif st["phase"] == "done":
        lead, place, sub = "Santa is back at the", "North Pole", "Merry Christmas!"
    else:
        lead, place, sub = "Santa is over", st["place"], st["country"]
    s.draw(d, (x, 600), lead, "HEADING", fill=s.PAPER)
    s.draw(d, (x, 680), s.fit_text(d, place, "HERO", W - 2 * edge), "HERO", fill=s.PAPER)
    s.draw(d, (x, 950), sub, "DISPLAY", fill=s.PAPER)

    stats = []
    if st["phase"] == "flying":
        stats.append(("Next stop", st["next_place"] or "North Pole"))
    stats.append(("Gifts delivered", f"{st['gifts']:,}"))
    if st["phase"] != "done":
        stats.append(("Reaches our house in", _fmt_span(st["home_in"])) if st["home_in"] > 0
                     else ("Our house", "Santa came!"))
    col = (W - 2 * edge) / 3
    for i, (label, value) in enumerate(stats):
        cx = edge + i * col
        d.line((cx, 1100, cx + col - 40, 1100), fill=s.PAPER, width=s.RULE)
        s.draw(d, (cx, 1122), label, "LABEL", fill=s.PAPER)
        s.draw(d, (cx, 1186), s.fit_text(d, value, "DISPLAY", col - 50), "DISPLAY", fill=s.PAPER)
    return art.bw(img)


def santa_frames(now: datetime, size=s.PANEL, show_s: float = 15.0):
    """The tracker as a short animation (the sleigh glides a little), or None outside the tracker window."""
    if not tracker_window(now):
        return None
    st = santa_status(now)
    step = 1.2
    return [(_tracker(now, st, size, k), step) for k in range(2)] + \
           [(_tracker(now, st, size, 2), max(step, show_s - 2 * step))]


# --------------------------------------------------------------------- snow globe ---

GLOBE_C, GLOBE_R = (540, 600), 440


def _globe_scene(size, k):
    """What is inside the globe: a snowy hill, a cottage, two pines, falling snow."""
    D = 2 * GLOBE_R
    img = Image.new("L", (D, D), s.INK)
    d = ImageDraw.Draw(img)
    art.sky_stars(d, (60, 60, D - 60, D * 0.45), 18, seed=5, phase=k)
    art.hills(d, D, D, D * 0.7, seed=1)
    art.house(d, D * 0.33, D * 0.74, 300, 300, lit=True)
    art.tree(d, D * 0.2, D * 0.76, 150, 250, shine=False)
    art.tree(d, D * 0.8, D * 0.75, 180, 300, shine=True)
    art.dot_snow(d, (0, 0, D, D * 0.72), 70, seed=8 + k, fall=0, r=(6, 8, 10))
    return img


def snow_globe(now: datetime, size=s.PANEL, k: int = 0, santa: dict | None = None):
    """The Christmas home screen at `now`. k varies the snowfall, so each refresh looks a little different."""
    W, H = size
    edge = s.SAFE_EDGE + s.MARGIN
    img, d = art.night(size)
    cx, cy = GLOBE_C
    R = GLOBE_R
    # the base, then the glass with the scene inside it
    d.polygon([(cx - 380, cy + R - 60), (cx + 380, cy + R - 60), (cx + 450, H - edge - 30),
               (cx - 450, H - edge - 30)], fill=s.PAPER)
    mask = Image.new("L", (2 * R, 2 * R), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, 2 * R - 1, 2 * R - 1), fill=255)
    img.paste(_globe_scene(size, k), (cx - R, cy - R), mask)
    d.ellipse((cx - R, cy - R, cx + R, cy + R), outline=s.PAPER, width=12)
    d.arc((cx - R + 60, cy - R + 60, cx + R - 60, cy + R - 60), start=200, end=245, fill=s.PAPER, width=14)
    s.draw(d, (cx, cy + R + 60), "Merry Christmas", "HEADING", fill=s.INK, anchor="ma")

    # the right column: which day, the time, the date, and Santa
    col_l, col_r = cx + R + 50, W - edge
    mid, colw = (col_l + col_r) // 2, col_r - col_l
    day = "Christmas Eve" if now.day == 24 else ("Christmas Day" if now.day == 25 else "Happy Holidays")
    s.draw(d, (mid, 120), s.fit_text(d, day, "TITLE", colw), "TITLE", fill=s.PAPER, anchor="ma")
    hm = f"{now.hour % 12 or 12}:{now.minute:02d}"
    s.draw(d, (mid, 290), hm, "HERO", fill=s.PAPER, anchor="ma")
    s.draw(d, (mid, 600), f"{'AM' if now.hour < 12 else 'PM'} · {s.fmt_date(now)}", "DISPLAY", fill=s.PAPER,
           anchor="ma")
    d.line((col_l + 40, 760, col_r - 40, 760), fill=s.PAPER, width=s.RULE)
    st = santa if santa is not None else (santa_status(now) if now.tzinfo else None)
    if now.day == 24 and st and st["home_in"] > 0:
        if st["phase"] == "before":
            lines = ("Santa takes off in", _fmt_span(st["launch_in"]))
        else:
            lines = (f"Santa is over {st['place']}", f"Here in {_fmt_span(st['home_in'])}")
    elif now.day == 24 and st:
        lines = ("Santa has been!", "Off to bed")
    elif now.day == 24:
        lines = ("Santa comes tonight", "Sleep tight")
    else:
        lines = ("Santa came!", "Merry Christmas")
    s.draw(d, (mid, 810), s.fit_text(d, lines[0], "HEADING", colw), "HEADING", fill=s.PAPER, anchor="ma")
    s.draw(d, (mid, 900), s.fit_text(d, lines[1], "DISPLAY", colw), "DISPLAY", fill=s.PAPER, anchor="ma")
    for i, (x, y) in enumerate(((col_l + 60, 1120), (mid, 1200), (col_r - 60, 1110), (mid - 180, 1060),
                                (mid + 200, 1290))):
        art.flake(d, x, y, 46 if i % 2 == 0 else 34)
    return art.bw(img)


def snow_globe_frames(now: datetime, size=s.PANEL):
    """A short snowfall when the home screen comes back: three quick frames, then it holds."""
    return [(snow_globe(now, size, k), 0.6) for k in range(3)]
