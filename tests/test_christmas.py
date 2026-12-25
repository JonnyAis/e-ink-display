"""Christmas mode: the Santa tracker's timing, the dates it runs, and the other pages stepping aside."""
from datetime import date, datetime, timedelta, timezone

import pytest

from app import greetings, rotation
from app.pages import christmas

PST = timezone(timedelta(hours=-8))


def test_only_on_christmas_eve_and_day():
    assert [christmas.active(date(2026, 12, d)) for d in (23, 24, 25, 26)] == [False, True, True, False]


def test_off_unless_switched_on():
    assert christmas.enabled() is False      # tests use config.example.toml
    assert christmas.on(date(2026, 12, 24)) is False


@pytest.mark.parametrize("utc_hour, phase, place", [
    (9, "before", "North Pole"),
    (10.5, "flying", "Kiritimati"),
    (23.5, "flying", "Paris"),           # midnight wave: 00:30 in UTC+1
    (24.2, "flying", "London"),
    (32.1, "flying", "Los Angeles"),
    (36, "done", "North Pole"),
])
def test_santa_follows_the_midnight_wave(utc_hour, phase, place):
    now = (datetime(2026, 12, 24, tzinfo=timezone.utc) + timedelta(hours=utc_hour)).astimezone(PST)
    st = christmas.santa_status(now)
    assert (st["phase"], st["place"]) == (phase, place)


def test_reaches_home_at_local_midnight_and_gifts_only_go_up():
    t = datetime(2026, 12, 24, 23, 0, tzinfo=PST)
    assert christmas.santa_status(t)["home_in"] == pytest.approx(1.0)
    gifts = [christmas.santa_status(t + timedelta(minutes=30 * i))["gifts"] for i in range(-30, 30)]
    assert gifts == sorted(gifts) and gifts[-1] > 7e9


def test_tracker_shows_christmas_eve_to_christmas_noon_only():
    assert christmas.santa_frames(datetime(2026, 12, 23, 20, tzinfo=PST)) is None
    assert christmas.santa_frames(datetime(2026, 12, 25, 12, 5, tzinfo=PST)) is None
    frames = christmas.santa_frames(datetime(2026, 12, 24, 20, tzinfo=PST), show_s=15)
    assert len(frames) == 3 and sum(h for _, h in frames) == pytest.approx(15)


def test_other_pages_step_aside_on_christmas_only():
    page = rotation.Page("team", lambda size: ("img", False))
    day = [date(2026, 12, 24)]
    rotation.step_aside_for_christmas(page, today=lambda: day[0])
    assert page.build((1, 1)) == (None, False)
    day[0] = date(2026, 12, 26)
    assert page.build((1, 1)) == ("img", False)


def test_rotation_adds_the_santa_tracker_when_switched_on(monkeypatch):
    from app import config
    real = config.get
    monkeypatch.setattr(config, "get", lambda k, d=None: True if k == "christmas.enabled" else real(k, d))
    names = [p.name for p in rotation.from_config().pages]
    assert names[-1] == "santa" and "advent" in names


@pytest.mark.parametrize("st", ["reindeer", "snowflake", "stocking", "ornament"])
def test_holiday_greetings_build_the_name(st):
    from helpers import record_drawing
    with record_drawing() as rec:
        frames = greetings.render(st, "Sam", show_s=10.0)
    assert len(frames) == 3
    texts = [t for _, t in rec.texts if t not in ("Merry Christmas",)]
    assert texts[-1] == "Sam" and texts[0] != "Sam"
    assert sum(h for _, h in frames) == pytest.approx(10.0)
