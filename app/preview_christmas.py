"""Preview Christmas mode (no hardware): python -m app.preview_christmas

Writes preview/christmas_<state>.png: the snow globe home screen and the Santa tracker through Christmas Eve, in a
demo time zone (UTC-8), plus the four Christmas greeting styles' finished frames with a demo name.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import greetings
from app.pages.christmas import santa_frames, snow_globe

TZ = timezone(timedelta(hours=-8))
SANTA_STATES = {                     # name -> local time
    "before": datetime(2026, 12, 24, 1, 0, tzinfo=TZ),
    "flying": datetime(2026, 12, 24, 16, 10, tzinfo=TZ),
    "long_place": datetime(2026, 12, 24, 19, 30, tzinfo=TZ),
    "been_here": datetime(2026, 12, 25, 1, 30, tzinfo=TZ),
    "done": datetime(2026, 12, 25, 9, 0, tzinfo=TZ),
}
GLOBE_STATES = {
    "eve_morning": datetime(2026, 12, 24, 1, 0, tzinfo=TZ),
    "eve": datetime(2026, 12, 24, 16, 10, tzinfo=TZ),
    "eve_late": datetime(2026, 12, 24, 23, 59, tzinfo=TZ),
    "after_midnight": datetime(2026, 12, 25, 0, 30, tzinfo=TZ),
    "day": datetime(2026, 12, 25, 11, 5, tzinfo=TZ),
    "no_timezone": datetime(2026, 12, 24, 16, 10),
}
HOLIDAY_STYLES = ("reindeer", "snowflake", "stocking", "ornament")

if __name__ == "__main__":
    out = Path("preview")
    out.mkdir(exist_ok=True)
    for name, t in SANTA_STATES.items():
        for i, (img, _) in enumerate(santa_frames(t)):
            img.save(out / f"christmas_santa_{name}_{i}.png")
    for name, t in GLOBE_STATES.items():
        snow_globe(t).save(out / f"christmas_globe_{name}.png")
    for st in HOLIDAY_STYLES:
        greetings.render(st, "Sam", show_s=10.0)[-1][0].save(out / f"christmas_greeting_{st}.png")
    print("wrote", out)
