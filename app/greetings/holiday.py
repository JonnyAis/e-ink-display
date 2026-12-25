"""Four Christmas greeting styles that go with the `christmas` one, so every child gets their own:

- `reindeer`  a reindeer leaps across the night sky; at the end its nose shines.
- `snowflake` big snowflakes drift down and gather around the name.
- `stocking`  stockings hang from a garland; a candy cane and a present pop out of the middle one.
- `ornament`  three baubles swing on the garland, then settle and sparkle.

Each builds the name letter by letter (like slow_build) under "Merry Christmas", white on a black night with a
snowy hill, pure black/white only, so every frame goes out with the fast A2 mode. The name uses the BUBBLY display
role (Sniglet, SIL OFL), a documented exception to the type scale (docs/STYLE_GUIDE.md, "Display faces").
Give them show_secs around 10, like christmas and slow_build.
"""
import math

from PIL import Image, ImageDraw

from app import christmas_art as art
from app import style as s
from app.greetings import style
from app.greetings.slow_build import BUILD_SHARE, STEP_S, _steps

HEADLINE = "Merry Christmas"
MOTIF_BOTTOM = 600          # the animation lives above this line; the words below it


def _layout(name, size):
    W, H = size
    edge = s.SAFE_EDGE + s.MARGIN
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    text = s.fit_text(probe, name or "hello", "BUBBLY", W - 2 * edge)
    f = s.font("BUBBLY")
    x0 = (W - probe.textlength(text, font=f)) / 2
    base = H - 200
    return text, x0, base


def _build(name, size, show_s, motif):
    """Frames that build the name while motif(d, k, n, finished) animates above it."""
    W, H = size
    text, x0, base = _layout(name, size)
    counts = _steps(len(text))
    n = len(counts)

    def frame(shown, k, finished):
        img, d = art.night(size)
        art.hills(d, W, H, H - 110)
        motif(d, k, n, finished)
        s.draw(d, (W // 2, MOTIF_BOTTOM + 20), HEADLINE, "TITLE", fill=s.PAPER, anchor="ma")
        s.draw(d, (x0, base), text[:shown], "BUBBLY", fill=s.PAPER, anchor="ls")
        return art.bw(img)

    step = min(STEP_S, BUILD_SHARE * show_s / n)
    frames = [(frame(c, k, False), step) for k, c in enumerate(counts[:-1])]
    frames.append((frame(len(text), n, True), max(show_s - step * (n - 1), step)))
    return frames


@style("reindeer")
def render_reindeer(name, size, show_s):
    W, _ = size

    def motif(d, k, n, finished):
        art.sky_stars(d, (60, 50, W - 60, MOTIF_BOTTOM - 40), 40, seed=7, phase=k)
        if finished:
            art.reindeer(d, W / 2 + 60, 360, 2.1, facing=-1, phase=0, nose=True)
            for x, y in ((W / 2 - 480, 160), (W / 2 + 520, 120), (W / 2 + 470, 470)):
                art.twinkle(d, x, y, 30)
            return
        t = k / max(1, n - 1)
        x = W - 340 - t * (W - 680)
        y = 420 - 160 * math.sin(math.pi * t)                     # a leaping arc
        art.reindeer(d, x, y, 1.8, facing=-1, phase=k)
        for j in range(1, 4):                                     # a trail of sparkles behind it
            art.twinkle(d, x + 240 + j * 110, y + 10 + 24 * math.sin(j + k), 30 - j * 6)

    return _build(name, size, show_s, motif)


@style("snowflake")
def render_snowflake(name, size, show_s):
    W, _ = size
    spots = [(0.10, 0.35, 100), (0.27, 0.70, 74), (0.42, 0.28, 86), (0.58, 0.66, 110), (0.73, 0.30, 78),
             (0.90, 0.62, 96), (0.19, 0.08, 52), (0.81, 0.06, 56), (0.50, 0.04, 48)]

    def motif(d, k, n, finished):
        visible = len(spots) if finished else max(2, round(len(spots) * (k + 1) / n))
        for i, (fx, fy, r) in enumerate(spots[:visible]):
            drop = 0 if finished else (n - k) * 22                # they settle into place as the name builds
            y = 40 + r + (MOTIF_BOTTOM - 80 - 2 * r) * fy - drop * (i % 3) / 2
            art.flake(d, W * fx, max(40 + r, y), r)
        art.dot_snow(d, (60, 40, W - 60, MOTIF_BOTTOM - 30), 50, seed=3, fall=k * 40)
        if finished:
            for x, y in ((W * 0.34, 120), (W * 0.66, 160), (W * 0.05, 120), (W * 0.96, 300)):
                art.twinkle(d, x, y, 26)

    return _build(name, size, show_s, motif)


@style("stocking")
def render_stocking(name, size, show_s):
    W, _ = size
    sw, sh = 250, 330
    xs = (W * 0.2 - sw / 2, W * 0.5 - sw / 2, W * 0.8 - sw / 2)

    def motif(d, k, n, finished):
        art.garland(d, W, 50, sag=0)
        for x in xs:
            d.line((x + sw * 0.31, 60, x + sw * 0.31, 200), fill=s.PAPER, width=5)
            art.stocking(d, x, 230, sw, sh)
        # out of the middle stocking: a candy cane rises, then a present appears beside it
        rise = 1.0 if finished else (k + 1) / n
        mx = xs[1]
        if rise > 0.2:
            art.candy_cane(d, mx + sw * 0.1, 290, 90 + 140 * rise)
        if rise > 0.55 or finished:
            art.present(d, mx + sw * 0.34, 270, 100, int(50 + 70 * min(1.0, rise)))
        if finished:
            for x, y in ((mx - 90, 220), (mx + sw + 90, 200), (mx + sw * 0.75, 110)):
                art.twinkle(d, x, y, 24)

    return _build(name, size, show_s, motif)


@style("ornament")
def render_ornament(name, size, show_s):
    W, _ = size
    hangs = ((0.22, 300, 130, 0), (0.5, 390, 150, 1), (0.78, 280, 125, 0))   # (x, string length, radius, pattern)

    def motif(d, k, n, finished):
        art.garland(d, W, 40, sag=0)
        for i, (fx, length, r, pat) in enumerate(hangs):
            angle = 0.0 if finished else 0.32 * math.cos(math.pi * k * 0.8 + i * 1.7) * (1 - k / (n + 1))
            ax, ay = W * fx, 60
            cx, cy = ax + length * math.sin(angle), ay + length * math.cos(angle)
            d.line((ax, ay, cx, cy - r * 1.3), fill=s.PAPER, width=5)
            art.ornament(d, cx, cy, r, pattern=pat)
        if finished:
            for x, y in ((W * 0.36, 160), (W * 0.64, 170), (W * 0.06, 330), (W * 0.94, 320), (W * 0.36, 470)):
                art.twinkle(d, x, y, 26)

    return _build(name, size, show_s, motif)
