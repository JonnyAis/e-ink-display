"""Advent calendar: only December 1-25, the door opens in a few frames, and the rotation plays them."""
from datetime import date

import pytest

from app import rotation as rot
from app.pages import advent
from app.rotation import Page, Rotation


@pytest.mark.parametrize("day,shown", [(date(2026, 11, 30), False), (date(2026, 12, 1), True),
                                       (date(2026, 12, 25), True), (date(2026, 12, 26), False),
                                       (date(2027, 1, 1), False), (date(2027, 12, 4), True)])
def test_only_december_first_to_christmas(day, shown):
    assert (advent.advent_frames(day) is not None) == shown


def test_every_day_has_a_picture_that_draws():
    assert sorted(advent.DOORS) == list(range(1, 26))
    for n in advent.DOORS:   # renders each day once, so every picture is exercised
        frames = advent.advent_frames(date(2026, 12, n), show_s=15)
        assert len(frames) == len(advent.OPENING) + 1


def test_holds_add_up_to_show_time():
    frames = advent.advent_frames(date(2026, 12, 4), show_s=15)
    assert sum(h for _, h in frames) == pytest.approx(15)
    assert frames[-1][1] > 10            # most of the time is spent on the open door


def test_unknown_picture_is_an_error():
    from PIL import Image, ImageDraw
    with pytest.raises(KeyError):
        advent.icon(ImageDraw.Draw(Image.new("L", (10, 10))), "reindeer", 5, 5, 10)


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


def test_rotation_skips_it_out_of_season():
    clock = Clock()
    p = rot.advent_page(today=lambda: date(2026, 11, 30))
    r = Rotation([p], clock=clock)
    r.refresh_all((1872, 1404))
    clock.t += 10_000
    assert not r.due()


def test_rotation_plays_the_door_opening():
    clock = Clock()
    p = rot.advent_page(show_s=15, today=lambda: date(2026, 12, 4))
    r = Rotation([p], clock=clock)
    r.refresh_all((1872, 1404))
    clock.t += 120
    log = []

    def sleep(s):
        clock.t += s
    start = clock.t
    assert r.run(show=lambda img: log.append("full"), restore=lambda: log.append("restore"), sleep=sleep,
                 show_fast=lambda img: log.append("fast")) == "advent"
    assert log == ["full", "fast", "fast", "fast", "restore"]   # one clean refresh, then fast A2 frames
    assert clock.t - start == pytest.approx(15)


def test_animated_page_without_fast_mode_uses_show():
    frames = [(object(), 1.0), (object(), 2.0)]
    p = Page("anim", lambda size: (frames, False), show_s=3)
    p.refresh((10, 10))
    assert p.img is frames[-1][0]
    log = []
    Rotation([p], clock=Clock()).run(show=log.append, restore=lambda: None, sleep=lambda s: None)
    assert log == [f for f, _ in frames]


def test_on_by_default_and_can_be_turned_off(monkeypatch, tmp_path):
    from app import config
    assert [p.name for p in rot.from_config().pages][-1] == "advent"
    cfg = tmp_path / "config.toml"
    cfg.write_text("[advent]\nenabled = false\n")
    monkeypatch.setenv("EINK_CONFIG", str(cfg))
    config.reload()
    try:
        names = [p.name for p in rot.from_config().pages]
    finally:
        monkeypatch.undo()
        config.reload()
    assert "advent" not in names


def test_captions_fit_without_an_ellipsis():
    from PIL import Image, ImageDraw
    from app import style
    d = ImageDraw.Draw(Image.new("L", (10, 10)))
    inner = advent.HERO_W - 2 * (style.MARGIN + style.SAFE_EDGE)
    for n, (caption, _) in advent.DOORS.items():
        if n == advent.LAST:
            continue   # the finale is drawn on two lines
        assert style.fit_text(d, caption, "DISPLAY", inner) == caption, f"door {n}: '{caption}' is too long"
