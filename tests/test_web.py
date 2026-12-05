"""The settings page (app/web): config round trips, checks, and the server's safety rules."""
import io
import json
import threading
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from PIL import Image

from app.web import server, settings

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib


def good_form():
    form = settings.form_from({})
    form["bus"] = {"stops": ["1_100", "1_200"], "titles": ["Left", "Right"]}
    form["greetings"] = [{"name": "Sam", "style": "slow_build", "every_secs": 600, "show_secs": 10}]
    return form


def test_good_form_has_no_errors():
    assert [i for i in settings.check(good_form()) if i["level"] == "error"] == []


@pytest.mark.parametrize("change, section", [
    (lambda f: f["bus"].update(stops=["1_100"]), "bus"),
    (lambda f: f["bus"].update(stops=["1_100", "not a stop"]), "bus"),
    (lambda f: f["rotation"].update(bus_secs=10), "rotation"),
    (lambda f: f["rotation"].update(team_secs=3), "rotation"),
    (lambda f: f["greetings"][0].update(show_secs=900), "greetings"),
    (lambda f: f["greetings"][0].update(style="disco"), "greetings"),
    (lambda f: f["rotation"].update(pages=["scores"], leagues=[]), "sports"),
])
def test_problems_are_errors(change, section):
    form = good_form()
    change(form)
    assert any(i["level"] == "error" and i["section"] == section for i in settings.check(form))


def test_apply_keeps_keys_the_page_does_not_edit_and_round_trips():
    base = {"privacy": {"extra_terms": ["a word"]}, "greeting": {"name": "old"}, "future": {"x": 1}}
    cfg = settings.apply(base, good_form())
    text = settings.dumps(cfg)
    back = tomllib.loads(text)
    assert back["privacy"] == {"extra_terms": ["a word"]} and back["future"] == {"x": 1}
    assert "greeting" not in back                         # replaced by [[greetings]]
    assert back["greetings"][0]["name"] == "Sam"
    assert back["bus"]["stops"] == ["1_100", "1_200"]
    assert settings.form_from(back)["rotation"] == good_form()["rotation"]


def test_dumps_escapes_strings():
    text = settings.dumps({"bus": {"titles": ['say "hi"\\', "line\nbreak"]}})
    assert tomllib.loads(text)["bus"]["titles"] == ['say "hi"\\', "line\nbreak"]


def test_advent_doors_round_trip():
    if not settings.advent_module():
        pytest.skip("no advent page in this version")
    form = good_form()
    form["advent"]["doors"] = {"4": {"picture": "snowman", "caption": "Frosty"}, "10": {"picture": "nope"}}
    assert any(i["section"] == "advent" for i in settings.check(form))
    form["advent"]["doors"]["10"] = {"picture": "snowflake"}
    back = tomllib.loads(settings.dumps(settings.apply({}, form)))
    assert back["advent"]["doors"]["4"] == {"picture": "snowman", "caption": "Frosty"}


@pytest.mark.parametrize("addr, ok", [("192.168.1.5", True), ("10.0.0.2", True), ("127.0.0.1", True),
                                      ("::ffff:192.168.1.5", True), ("8.8.8.8", False), ("2001:4860::1", False)])
def test_only_home_network_clients(addr, ok):
    assert server.allowed_client(addr) is ok


@pytest.mark.parametrize("host, ok", [("eink.local:8080", True), ("192.168.1.5:8080", True), ("localhost", True),
                                      ("[::1]:8080", True), ("evil.example.com", False), ("", False)])
def test_only_own_host_names(host, ok):
    assert server.allowed_host(host) is ok


@pytest.mark.parametrize("page, state", [("team", "normal"), ("team", "live"), ("scores", "stale"),
                                         ("scores", "empty"), ("greeting", "normal")])
def test_previews_are_full_panel_images(page, state):
    out = server.preview(page, state, good_form(), {"index": 0, "frame": 0})
    body = out[0] if isinstance(out, tuple) else out
    assert Image.open(io.BytesIO(body)).size == (1872, 1404)


@pytest.fixture
def live_server(tmp_path, monkeypatch):
    cfg = tmp_path / "config.toml"
    cfg.write_text('[privacy]\nextra_terms = ["keep me"]\n')
    monkeypatch.setenv("EINK_CONFIG", str(cfg))
    monkeypatch.setenv("EINK_SETTINGS_DIRECT", "1")
    monkeypatch.setattr(server, "ADVENT_DIR", tmp_path / "advent")
    server.config.reload()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", cfg
    srv.shutdown()
    monkeypatch.setenv("EINK_CONFIG", str(server.config.EXAMPLE))
    server.config.reload()


def post(url, body, header=True):
    h = {"Content-Type": "application/json", **({server.HEADER: "1"} if header else {})}
    return urlopen(Request(url, json.dumps(body).encode(), h))


def test_server_saves_valid_settings_and_keeps_a_backup(live_server):
    url, cfg = live_server
    assert b"Display settings" in urlopen(url + "/").read()
    assert json.load(urlopen(url + "/api/settings"))["has_file"] is True
    assert json.load(post(url + "/api/save", {"form": good_form()}))["ok"] is True
    saved = tomllib.loads(cfg.read_text())
    assert saved["bus"]["stops"] == ["1_100", "1_200"] and saved["privacy"]["extra_terms"] == ["keep me"]
    assert "keep me" in (cfg.parent / "config.toml.bak").read_text()


def test_server_refuses_bad_settings_and_foreign_posts(live_server):
    url, cfg = live_server
    bad = good_form()
    bad["bus"]["stops"] = []
    with pytest.raises(HTTPError) as e:
        post(url + "/api/save", {"form": bad})
    assert e.value.code == 400
    with pytest.raises(HTTPError) as e:
        post(url + "/api/save", {"form": good_form()}, header=False)   # what a cross-site form looks like
    assert e.value.code == 403
    assert "stops" not in cfg.read_text()


def test_upload_stores_a_png_in_the_private_folder(live_server):
    url, _ = live_server
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(buf, "JPEG")
    req = Request(url + "/api/advent/upload?name=../../Our%20Team.jpg", buf.getvalue(),
                  {"Content-Type": "application/octet-stream", server.HEADER: "1"})
    path = json.load(urlopen(req))["image"]
    assert path == "assets/advent/our-team.png"
    assert (server.ADVENT_DIR / "our-team.png").is_file()
