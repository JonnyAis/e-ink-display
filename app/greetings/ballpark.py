"""Ballpark style: a home run. A baseball is hit up out of the corner, bursts into fireworks at the top of its
arc, and "hello, <name>" lands in collegiate block letters under a sky of fireworks, with baseballs at the bottom.

White on a black night sky, pure black/white only, so every frame goes out with the fast A2 mode. Uses the
VARSITY display role (Graduate, SIL OFL), a documented exception to the type scale (docs/STYLE_GUIDE.md,
"Display faces"). Looks best with show_secs around 6-8.
"""
import math

from PIL import Image, ImageDraw

from app import style as s
from app.greetings import style

BALL_R = 70
FLIGHT_SHARE = 0.45    # share of show_s spent on the hit and the bursts; the rest holds the finished frame


def _baseball(d, cx, cy, r):
    """A white ball with the two curved seams and their stitches, in black."""
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=s.PAPER, outline=s.PAPER)
    w = max(3, r // 14)
    for side in (-1, 1):
        # each seam is an arc of a circle sitting mostly outside the ball, so it bows inward
        ox = cx + side * r * 1.25
        rr = r * 0.95
        pts = []
        for k in range(-9, 10):
            a = math.pi + (0 if side > 0 else math.pi) + k * 0.075
            x, y = ox + rr * math.cos(a), cy + rr * math.sin(a)
            pts.append((x, y))
        d.line(pts, fill=s.INK, width=w)
        for (x0, y0), (x1, y1) in zip(pts[1:-1:2], pts[2::2]):   # stitches across the seam
            nx, ny = (x0 - ox), (y0 - cy)
            n = math.hypot(nx, ny) or 1
            tx, ty = -ny / n * r * 0.09, nx / n * r * 0.09
            d.line((x0 - nx / n * r * 0.06 + tx, y0 - ny / n * r * 0.06 + ty,
                    x0 + nx / n * r * 0.06 - tx, y0 + ny / n * r * 0.06 - ty), fill=s.INK, width=max(2, w - 1))


def _firework(d, cx, cy, r, rays=16, ink=s.PAPER):
    """A burst: alternating long and short rays, each ending in a spark."""
    for k in range(rays):
        a = 2 * math.pi * k / rays
        rr = r if k % 2 == 0 else r * 0.68
        inner = r * 0.22
        x0, y0 = cx + inner * math.cos(a), cy + inner * math.sin(a)
        x1, y1 = cx + rr * math.cos(a), cy + rr * math.sin(a)
        d.line((x0, y0, x1, y1), fill=ink, width=max(3, int(r // 30)))
        dot = max(5, int(r // 16))
        d.ellipse((x1 - dot, y1 - dot, x1 + dot, y1 + dot), fill=ink)
    c = max(6, int(r // 12))
    d.ellipse((cx - c, cy - c, cx + c, cy + c), fill=ink)


def _trail(d, pts, ink=s.PAPER):
    for i, (x, y) in enumerate(pts):
        rr = 4 + i * 0.6
        d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=ink)


def _arc(W, H, t):
    """Where the ball is at time t (0..1): hit from the bottom left, peaking near the top centre."""
    x = W * (0.08 + 0.44 * t)
    peak, start = H * 0.22, H * 0.92
    y = start - (start - peak) * (1 - (1 - t) ** 2)
    return x, y


def _bw(img):
    return img.point(lambda v: s.PAPER if v >= 128 else s.INK)   # A2-safe: no gray anti-aliasing


@style("ballpark")
def render(name, size, show_s):
    W, H = size
    text = f"hello, {name}" if name else "hello"

    def sky():
        img = Image.new("L", size, s.INK)
        return img, ImageDraw.Draw(img)

    frames = []
    # 1-3: the hit. The ball climbs along its arc with a dotted trail behind it.
    for t in (0.25, 0.6, 1.0):
        img, d = sky()
        _trail(d, [_arc(W, H, t * k / 14) for k in range(1, 13)])
        bx, by = _arc(W, H, t)
        _baseball(d, bx, by, BALL_R)
        frames.append(img)
    # 4: it bursts at the top
    img, d = sky()
    px, py = _arc(W, H, 1.0)
    _firework(d, px, py, 210, rays=20)
    frames.append(img)
    # 5: the sky fills
    img, d = sky()
    for cx, cy, r in ((px, py, 280), (W * 0.18, H * 0.30, 170), (W * 0.82, H * 0.26, 200)):
        _firework(d, cx, cy, r, rays=18)
    frames.append(img)

    # finished frame: fireworks above, the name in the middle, baseballs along the bottom
    img, d = sky()
    for cx, cy, r in ((W * 0.15, H * 0.20, 150), (W * 0.50, H * 0.15, 135), (W * 0.85, H * 0.20, 150),
                      (W * 0.33, H * 0.13, 80), (W * 0.67, H * 0.13, 80)):
        _firework(d, cx, cy, r, rays=16)
    for i in range(5):
        _baseball(d, W * (0.14 + 0.18 * i), H * 0.82 + (16 if i % 2 else -16), 78)
    edge = s.SAFE_EDGE + s.MARGIN
    text = s.fit_text(d, text, "VARSITY", W - 2 * edge)
    s.draw(d, (W // 2, H // 2 + 40), text, "VARSITY", fill=s.PAPER, anchor="mm")
    frames.append(img)

    step = FLIGHT_SHARE * show_s / (len(frames) - 1)
    out = [(_bw(f), step) for f in frames[:-1]]
    out.append((_bw(frames[-1]), max(show_s - step * (len(frames) - 1), step)))
    return out
