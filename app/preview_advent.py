"""Preview the advent calendar (no hardware): python -m app.preview_advent

Writes preview/advent_<state>_<frame>.png for each state, plus preview/advent_strip.png (the door opening).
"""
from datetime import date
from pathlib import Path

from PIL import Image

from app.pages.advent import advent_frames

# The page has no live data, so its states are days: first door, a normal day, the eve, the finale.
# Out of season (Nov 30, Dec 26) it renders nothing and the rotation skips it.
STATES = {"first_day": date(2026, 12, 1), "normal": date(2026, 12, 4), "eve": date(2026, 12, 24),
          "christmas": date(2026, 12, 25)}


def variants():
    """{state: frames}."""
    return {state: advent_frames(day) for state, day in STATES.items()}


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
