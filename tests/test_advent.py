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


# ---------- your own doors (config.toml [advent.doors]) ----------

def _with_config(monkeypatch, tmp_path, text):
    from app import config
    cfg = tmp_path / "config.toml"
    cfg.write_text(text)
    monkeypatch.setenv("EINK_CONFIG", str(cfg))
    config.reload()


@pytest.fixture
def reset_config():
    from app import config
    yield
    config.reload()


def test_config_replaces_doors(monkeypatch, tmp_path, reset_config):
    from PIL import Image
    logo = tmp_path / "logo.png"
    Image.new("RGB", (50, 30), (200, 30, 40)).save(logo)
    _with_config(monkeypatch, tmp_path, f"""
[advent.doors]
2 = {{ caption = "Our team", image = "{logo.as_posix()}" }}
3 = {{ caption = "Scotland", picture = "flag_scotland" }}
4 = {{ caption = "Missing", image = "nope/not-here.png" }}
5 = {{ caption = "Odd", picture = "unicorn" }}
30 = {{ caption = "Out of range", picture = "star" }}
6 = {{ caption = "Just a new caption" }}
""")
    doors = advent.doors_from_config()
    assert doors[2] == ("Our team", logo)
    assert doors[3] == ("Scotland", "flag_scotland")
    assert doors[4] == advent.DOORS[4] and doors[5] == advent.DOORS[5]   # bad entries fall back, never blank
    assert doors[6] == ("Just a new caption", advent.DOORS[6][1])
    assert sorted(doors) == list(range(1, 26))


def test_image_door_becomes_a_black_and_white_silhouette(tmp_path):
    from PIL import Image
    logo = tmp_path / "logo.png"
    im = Image.new("RGBA", (400, 200), (0, 0, 0, 0))
    im.paste((10, 60, 160, 255), (100, 50, 300, 150))
    im.save(logo)
    doors = dict(advent.DOORS)
    doors[4] = ("Logo", logo)
    for img, _ in advent.advent_frames(date(2026, 12, 4), doors=doors):
        assert {c for _, c in img.getcolors()} <= {0, 255}
    # the open hero door shows the logo: a solid block of ink in the middle of the door
    img = advent.advent_frames(date(2026, 12, 4), doors=doors)[-1][0]
    assert img.getpixel((1546, 670)) == 0


def test_unreadable_image_does_not_break_the_page(tmp_path):
    bad = tmp_path / "bad.png"
    bad.write_text("not an image")
    doors = dict(advent.DOORS)
    doors[4] = ("Broken", bad)
    assert advent.advent_frames(date(2026, 12, 4), doors=doors)


def test_long_captions_wrap_onto_two_lines():
    from PIL import Image, ImageDraw
    d = ImageDraw.Draw(Image.new("L", (10, 10)))
    assert advent._two_lines(d, "A place we went this year", "HEADING", 504) is not None


def test_flag_picture_brings_its_own_caption(monkeypatch, tmp_path, reset_config):
    _with_config(monkeypatch, tmp_path, '[advent.doors]\n9 = { picture = "flag_scotland" }\n')
    assert advent.doors_from_config()[9] == ("Scotland", "flag_scotland")


def test_built_in_names_are_not_personal_terms(monkeypatch):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("cp", Path(advent.__file__).parents[2] / "tools" / "check_personal.py")
    cp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cp)
    monkeypatch.setenv("EINK_PRIVATE_TERMS", "Scotland\nsnowman\nSnow day\nzz-private")
    values = cp.personal_values()
    assert "zz-private" in values and not {"Scotland", "snowman", "Snow day"} & set(values)
