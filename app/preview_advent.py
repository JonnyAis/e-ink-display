"""Preview the advent calendar (no hardware): python -m app.preview_advent

Writes preview/advent_<state>_<frame>.png for each state, plus preview/advent_strip.png (the door opening).
"""
import tempfile
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw

from app import style
from app.pages.advent import DOORS, advent_frames

# The page has no live data, so its states are days: first door, a normal day, the eve, the finale.
# Out of season (Nov 30, Dec 26) it renders nothing and the rotation skips it.
STATES = {"first_day": date(2026, 12, 1), "normal": date(2026, 12, 4), "eve": date(2026, 12, 24),
          "christmas": date(2026, 12, 25)}


def demo_logo(path, kind):
    """A made-up colour logo, so the preview shows how your own images come out. Not a real brand."""
    im = Image.new("RGBA", (600, 600), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if kind == "badge":
        d.ellipse((20, 20, 580, 580), fill=(0, 110, 60, 255))
        d.ellipse((90, 90, 510, 510), fill=(255, 255, 255, 255))
        d.polygon([(300, 130), (470, 440), (130, 440)], fill=(200, 30, 40, 255))
    else:
        d.rounded_rectangle((40, 140, 560, 460), radius=60, fill=(20, 40, 120, 255))
        d.rectangle((120, 220, 480, 380), fill=(255, 255, 255, 255))
        d.ellipse((240, 240, 360, 360), fill=(230, 180, 30, 255))
    im.save(path)
    return Path(path)


def custom_doors(folder):
    """The built-in doors with a few replaced, the way config.toml [advent.doors] does it."""
    doors = dict(DOORS)
    doors[2] = ("Our team", demo_logo(Path(folder) / "badge.png", "badge"))
    doors[3] = ("A place we went this year", demo_logo(Path(folder) / "sign.png", "sign"))
    doors[4] = ("England", "flag_england")
    doors[5] = ("Scotland", "flag_scotland")
    return doors


def variants():
    """{state: frames}."""
    out = {state: advent_frames(day) for state, day in STATES.items()}
    with tempfile.TemporaryDirectory() as folder:
        doors = custom_doors(folder)
        out["custom"] = advent_frames(date(2026, 12, 3), doors=doors)
        out["custom_flag"] = advent_frames(date(2026, 12, 5), doors=doors)
    return out


def strip(frames, scale=0.25):
    """The frames side by side, small, for a quick look."""
    thumbs = [img.resize((int(img.width * scale), int(img.height * scale))) for img, _ in frames]
    out = Image.new("L", (sum(t.width for t in thumbs) + 20 * (len(thumbs) - 1), thumbs[0].height), 255)
    x = 0
    for t in thumbs:
        out.paste(t, (x, 0))
        x += t.width + 20
    return out


if __name__ == "__main__":
    out = Path("preview")
    out.mkdir(exist_ok=True)
    for state, frames in variants().items():
        for i, (img, _hold) in enumerate(frames):
            path = out / f"advent_{state}_{i}.png"
            img.save(path)
            print("wrote", path)
    strip(variants()["normal"]).save(out / "advent_strip.png")
    print("wrote", out / "advent_strip.png")
