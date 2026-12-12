"""Christmas style: a snowy night. The name builds letter by letter in round bubble letters (like slow_build) while
snow falls and a string of Christmas lights switches on bulb by bulb; when the name is done every bulb is lit, the
stars on the two little trees shine and the name holds.

White on a black night sky, pure black/white only, so every frame goes out with the fast A2 mode. Uses the BUBBLY
display role (Sniglet, SIL OFL), a documented exception to the type scale (docs/STYLE_GUIDE.md, "Display faces").
Give it show_secs around 10, like slow_build.
"""
import math
import random

from PIL import Image, ImageDraw

from app import style as s
from app.greetings import style
from app.greetings.slow_build import BUILD_SHARE, STEP_S, _steps

BULBS = 13             # bulbs on the light string across the top
SWAGS = 3              # the wire droops between this many hooks + 1
FLAKES = 34
FALL_PX = 46           # how far a snowflake drifts down per build frame
TREE_W, TREE_H = 250, 330


def _bw(img):
    return img.point(lambda v: s.PAPER if v >= 128 else s.INK)   # A2-safe: no gray anti-aliasing


def _wire(W, x):
    """y of the light string at x: shallow droops between hooks along the top edge."""
    seg = W / SWAGS
    t = (x % seg) / seg
    return 70 + 110 * math.sin(math.pi * t)


def _bulb(d, x, y, lit):
    """A socket hanging from the wire at (x, y), and a bulb under it; a lit bulb is solid with glow rays."""
    d.rectangle((x - 13, y, x + 13, y + 26), fill=s.PAPER)
    cx, cy, rx, ry = x, y + 66, 25, 40
    if lit:
        d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=s.PAPER)
        d.ellipse((cx - 13, cy - 24, cx - 3, cy - 4), fill=s.INK)        # a glint
        for k in range(8):
            a = 2 * math.pi * k / 8
            r0, r1 = 54, 76
            d.line((cx + r0 * math.cos(a), cy + r0 * 1.2 * math.sin(a),
                    cx + r1 * math.cos(a), cy + r1 * 1.2 * math.sin(a)), fill=s.PAPER, width=5)
    else:
        d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), outline=s.PAPER, width=5)


def _lights(d, W, lit):
    pts = [(x, _wire(W, x)) for x in range(0, W + 1, 12)]
    d.line(pts, fill=s.PAPER, width=5)
    for i in range(BULBS):
        x = W * (i + 0.5) / BULBS
        _bulb(d, x, _wire(W, x), i < lit)


def _flake(d, cx, cy, r):
    """A six-armed snowflake with a pair of little branches on each arm."""
    w = max(3, int(r // 6))
    for k in range(6):
        a = math.pi / 3 * k + math.pi / 2
        ex, ey = cx + r * math.cos(a), cy + r * math.sin(a)
        d.line((cx, cy, ex, ey), fill=s.PAPER, width=w)
        bx, by = cx + r * 0.6 * math.cos(a), cy + r * 0.6 * math.sin(a)
        for side in (-1, 1):
            b = a + side * math.pi / 4
            d.line((bx, by, bx + r * 0.35 * math.cos(b), by + r * 0.35 * math.sin(b)), fill=s.PAPER, width=w)


def _star(d, cx, cy, r, shine):
    pts = []
    for k in range(10):
        a = math.pi / 5 * k - math.pi / 2
        rr = r if k % 2 == 0 else r * 0.45
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, fill=s.PAPER)
    if shine:
        for k in range(8):
            a = 2 * math.pi * k / 8 + math.pi / 8
            d.line((cx + r * 1.25 * math.cos(a), cy + r * 1.25 * math.sin(a),
                    cx + r * 1.75 * math.cos(a), cy + r * 1.75 * math.sin(a)), fill=s.PAPER, width=5)


def _tree(d, cx, base, shine):
    """A three-tier pine with ornaments (holes in the white) on a little trunk, star on top."""
    d.rectangle((cx - 24, base - 40, cx + 24, base + 6), fill=s.PAPER)
    tiers = 3
    for t in range(tiers):
        bottom = base - 40 - t * TREE_H * 0.26
        half = TREE_W / 2 * (1 - t * 0.24)
        top = bottom - TREE_H * 0.42
        d.polygon([(cx - half, bottom), (cx + half, bottom), (cx, top)], fill=s.PAPER)
    for ox, oy in ((-60, -70), (45, -95), (-20, -150), (30, -205), (-30, -250), (70, -60)):
        d.ellipse((cx + ox - 13, base + oy - 13, cx + ox + 13, base + oy + 13), fill=s.INK)
    _star(d, cx, base - 40 - TREE_H * 0.26 * 2 - TREE_H * 0.42 + 4, 34, shine)


def _snow_ground(d, W, H):
    top = H - 150
    pts = [(x, top + 26 * math.sin(x / 210) + 14 * math.sin(x / 77)) for x in range(0, W + 1, 12)]
    d.polygon(pts + [(W, H), (0, H)], fill=s.PAPER)
    return top


@style("christmas")
def render(name, size, show_s):
    text = name or "hello"
    W, H = size
    edge = s.SAFE_EDGE + s.MARGIN
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    f = s.font("BUBBLY")
    text = s.fit_text(probe, text, "BUBBLY", W - 2 * edge)
    full_w = probe.textlength(text, font=f)
    asc, desc = f.getmetrics()
    x0 = (W - full_w) / 2
    base = (H + asc - desc) / 2 - 40     # a touch high, so the name clears the tree tops
    name_box = probe.textbbox((x0, base), text, font=f, anchor="ls")
    keep_out = (name_box[0] - 60, name_box[1] - 50, name_box[2] + 60, name_box[3] + 50)

    rng = random.Random(25)                     # same snowfall every time
    sky_top, sky_bottom = 270, H - 180
    flakes = []
    while len(flakes) < FLAKES:                 # spread out, so no two flakes start on top of each other
        fx, fy = rng.uniform(edge, W - edge), rng.uniform(sky_top, sky_bottom)
        if all(math.hypot(fx - x, fy - y) > 110 for x, y, _ in flakes):
            flakes.append((fx, fy, rng.choice((18, 24, 30, 38))))

    counts = _steps(len(text))
    n = len(counts)
    trees = (edge + TREE_W / 2 + 10, W - edge - TREE_W / 2 - 10)

    def frame(shown, k, finished):
        img = Image.new("L", size, s.INK)
        d = ImageDraw.Draw(img)
        ground = _snow_ground(d, W, H)
        span = sky_bottom - sky_top
        for fx, fy, r in flakes:
            y = sky_top + (fy - sky_top + FALL_PX * k * (r / 30)) % span
            x = fx + 18 * math.sin((y + fx) / 90)          # a little sideways drift as it falls
            if keep_out[0] - r < x < keep_out[2] + r and keep_out[1] - r < y < keep_out[3] + r:
                continue
            if y + r > ground - 10:
                continue
            if any(abs(x - tx) < TREE_W / 2 + r + 10 and y + r > ground - TREE_H - 30 for tx in trees):
                continue                                    # not in front of a tree
            _flake(d, x, y, r)
        lit = BULBS if finished else round(BULBS * (k + 1) / n)
        _lights(d, W, lit)
        for cx in trees:
            _tree(d, cx, ground + 30, finished)
        s.draw(d, (x0, base), text[:shown], "BUBBLY", fill=s.PAPER, anchor="ls")
        return _bw(img)

    step = min(STEP_S, BUILD_SHARE * show_s / n)
    frames = [(frame(c, k, False), step) for k, c in enumerate(counts[:-1])]
    frames.append((frame(len(text), n, True), max(show_s - step * (n - 1), step)))
    return frames
