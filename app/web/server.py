"""The settings page: python -m app.web.server [--port 8080]

A small web app the Pi serves on your home network (Python standard library only, no extra packages). It reads
your config.toml, shows each screen as the display will draw it, checks your changes, and saves them.

On the Pi, saving goes through tools/pi_deploy.sh ("config" mode): the new settings are checked against the app,
the old ones are backed up, the display restarts, and if it doesn't come up cleanly the old settings come back.
Anywhere else (your PC) it simply writes config.toml and keeps the previous file as config.toml.bak.

Who can use it: only devices on your own network (private addresses), only through the page itself (every change
needs a header that other web sites can't send), and only under the Pi's own name or address. There is no password,
so anyone on your Wi-Fi can change the display's settings. Turn it off with [web] enabled = false.
"""
from __future__ import annotations

import argparse
import copy
import io
import ipaddress
import json
import logging
import os
import re
import subprocess
import tempfile
import threading
from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from PIL import Image

from app import config
from app.web import settings

log = logging.getLogger(__name__)
HERE = Path(__file__).resolve().parent
APP_DIR = config.ROOT
DEPLOY = APP_DIR / "tools" / "pi_deploy.sh"
ADVENT_DIR = APP_DIR / "assets" / "advent"
HEADER = "X-Eink-Settings"            # sent by the page; a cross-site form or script can't add it without asking first
MAX_UPLOAD = 8 * 1024 * 1024

_save = {"state": "idle", "log": "", "lock": threading.Lock()}


# ------------------------------------------------------------- previews ----

def png(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def preview(page: str, state: str, form: dict, extra: dict):
    """One screen as the display will draw it, from demo data plus the (unsaved) settings in `form`.

    Returns PNG bytes, or (PNG bytes, number of frames) for the animated screens (greetings, advent)."""
    if page == "team":
        from app.pages.team import render_team
        from app.preview_team import NOW, variants
        data = copy.deepcopy(variants().get(state, variants()["normal"]))
        team = {k: v for k, v in form.get("team", {}).items() if v}
        demo_abbr = data["team"]["abbr"]
        data["team"] = {**data["team"], **team}
        mine = data["team"]["abbr"]
        for row in data.get("standings") or []:          # your team takes the demo team's row (and vice versa)
            row["abbr"] = {demo_abbr: mine, mine: demo_abbr}.get(row["abbr"], row["abbr"])
        return png(render_team(data, now=NOW))
    if page == "scores":
        from app.pages.sports import render_sports_page
        from app.preview_sports import GAMES
        fav = set(form.get("rotation", {}).get("favorites", []))
        games = sorted(GAMES, key=lambda g: not ({g["away"], g["home"]} & fav))
        if state == "empty":
            games = []
        return png(render_sports_page(games, "8:14 PM", stale=state == "stale", stale_minutes=7 if state == "stale" else 0))
    if page == "greeting":
        from app import greetings
        gr = (form.get("greetings") or [{}])[int(extra.get("index", 0) or 0)]
        frames = greetings.render(gr.get("style", "spooky"), gr.get("name", ""), show_s=float(gr.get("show_secs") or 2))
        return png(frames[min(int(extra.get("frame", 99) or 0), len(frames) - 1)][0]), len(frames)
    if page == "advent":
        adv = settings.advent_module()
        if not adv:
            raise LookupError("this version has no advent calendar")
        day = max(1, min(25, int(extra.get("day") or 1)))
        shut = adv.OPENING[int(extra["frame"])] if str(extra.get("frame", "")).isdigit() and int(extra["frame"]) < len(adv.OPENING) else adv.OPEN
        return png(adv.render_advent(date(2026, 12, day), shut, doors=advent_doors(form))), len(adv.OPENING) + 1
    raise LookupError(f"no preview for {page!r}")


def advent_doors(form: dict) -> dict:
    """The door list the advent page would use with these (unsaved) settings."""
    adv = settings.advent_module()
    doors = dict(adv.DOORS)
    for key, d in ((form.get("advent") or {}).get("doors") or {}).items():
        day = int(key)
        caption = (d.get("caption") or "").strip()
        if d.get("image") and (APP_DIR / d["image"]).is_file():
            doors[day] = (caption or doors[day][0], APP_DIR / d["image"])
        elif d.get("picture") in adv.PICTURES:
            doors[day] = (caption or adv.PICTURE_CAPTIONS.get(d["picture"], doors[day][0]), d["picture"])
        elif caption:
            doors[day] = (caption, doors[day][1])
    return doors


def picture_png(what: str, size=120) -> bytes:
    """A small black-on-white tile of one advent picture (built-in name or an uploaded image path)."""
    from app import style
    adv = settings.advent_module()
    img, d = style.new_canvas((size, size))
    target = ADVENT_DIR / Path(what).name if what.startswith("assets/advent/") else what
    if isinstance(target, Path) and (not target.is_file() or ADVENT_DIR.resolve() not in target.resolve().parents):
        raise LookupError("no such picture")
    if not isinstance(target, Path) and target not in adv.PICTURES:
        raise LookupError("no such picture")
    adv.picture(img, d, target, size // 2, size // 2, int(size * 0.84))
    return png(img)


def save_upload(name: str, data: bytes) -> str:
    """Store an uploaded logo/photo as a PNG in assets/advent/ (git-ignored, never touched by deploys)."""
    slug = re.sub(r"[^a-z0-9]+", "-", Path(name).stem.lower()).strip("-")[:40] or "picture"
    with Image.open(io.BytesIO(data)) as im:
        im.load()
        im = im.convert("RGBA")
        im.thumbnail((800, 800))
    ADVENT_DIR.mkdir(parents=True, exist_ok=True)
    path, n = ADVENT_DIR / f"{slug}.png", 2
    while path.exists():
        path, n = ADVENT_DIR / f"{slug}-{n}.png", n + 1
    im.save(path, "PNG")
    return f"assets/advent/{path.name}"


def uploaded_images() -> list[str]:
    if not ADVENT_DIR.is_dir():
        return []
    return sorted(f"assets/advent/{p.name}" for p in ADVENT_DIR.glob("*.png"))


# ---------------------------------------------------------------- saving ----

def config_path() -> Path:
    return config.personal_path() or (APP_DIR / "config.toml")


def current_text() -> str:
    p = config.personal_path()
    return p.read_text(encoding="utf-8") if p else ""


def on_pi() -> bool:
    return DEPLOY.is_file() and os.environ.get("EINK_SETTINGS_DIRECT") != "1"


def save(form: dict) -> dict:
    issues = settings.check(form)
    if any(i["level"] == "error" for i in issues):
        return {"ok": False, "issues": issues}
    text = settings.dumps(settings.apply(settings.load_personal(), form))
    if not _save["lock"].acquire(blocking=False):
        return {"ok": False, "issues": [{"level": "error", "section": "", "message": "A save is already running."}]}
    if not on_pi():
        try:
            path = config_path()
            if path.is_file():
                path.with_name(path.name + ".bak").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
            path.write_text(text, encoding="utf-8")
            config.reload()
            _save.update(state="ok", log=f"Saved {path.name}. Restart the display to use the new settings.")
        finally:
            _save["lock"].release()
        return {"ok": True, "state": _save["state"], "log": _save["log"]}

    fd, tmp = tempfile.mkstemp(prefix="eink-settings-", suffix=".toml")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    _save.update(state="running", log="Checking the new settings and restarting the display (about a minute)…")

    def run():
        try:
            r = subprocess.run(["bash", str(DEPLOY), "config", tmp], capture_output=True, text=True, timeout=600,
                               env={**os.environ, "APP_DIR": str(APP_DIR)})
            out = (r.stdout + r.stderr).strip()
            _save.update(state="ok" if r.returncode == 0 else "failed", log=out[-3000:])
            config.reload()
        except Exception as e:      # report it on the page rather than dying in a thread
            _save.update(state="failed", log=str(e))
        finally:
            os.unlink(tmp)
            _save["lock"].release()
    threading.Thread(target=run, name="settings-save", daemon=True).start()
    return {"ok": True, "state": "running", "log": _save["log"]}


# ----------------------------------------------------------------- HTTP ----

def allowed_client(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_loopback or ip.is_link_local


def allowed_host(host: str) -> bool:
    """Only answer to the Pi's own name or an address (blocks DNS-rebinding tricks from other sites)."""
    host = (host or "").strip().lower()
    if host.startswith("["):
        name = host[1:host.find("]")]
    else:
        name = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    if not name:
        return False
    if name in ("localhost", os.uname().nodename.lower()) or name.endswith(".local") or "." not in name:
        return True
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


class Handler(BaseHTTPRequestHandler):
    server_version = "eink-settings"

    def log_message(self, fmt, *args):
        log.info("%s %s", self.address_string(), fmt % args)

    def _send(self, code, body: bytes, ctype="application/json", headers=None):
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' blob: data:; "
                         "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj).encode())

    def _gate(self, write=False) -> bool:
        if not allowed_client(self.client_address[0]) or not allowed_host(self.headers.get("Host", "")):
            self._send(HTTPStatus.FORBIDDEN, b'{"error":"only from your home network"}')
            return False
        if write and self.headers.get(HEADER) != "1":
            self._send(HTTPStatus.FORBIDDEN, b'{"error":"use the settings page"}')
            return False
        return True

    def _body(self, limit=1024 * 1024) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise ValueError("too large")
        return self.rfile.read(n)

    def do_GET(self):
        if not self._gate():
            return
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path in ("/", "/index.html"):
                return self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
            if url.path == "/api/settings":
                adv = settings.advent_module()
                return self._json({
                    "form": settings.form_from(settings.load_personal()),
                    "file": config_path().name, "has_file": config.personal_path() is not None, "on_pi": on_pi(),
                    "leagues": settings.LEAGUES, "styles": settings.GREETING_STYLES,
                    "advent": None if not adv else {
                        "pictures": list(adv.PICTURES), "images": uploaded_images(),
                        "defaults": {str(k): {"caption": c, "picture": p} for k, (c, p) in adv.DOORS.items()},
                        "today": date.today().day if date.today().month == 12 else 1},
                    "save": {"state": _save["state"], "log": _save["log"]}})
            if url.path == "/api/save":
                return self._json({"state": _save["state"], "log": _save["log"]})
            if url.path == "/api/picture.png":
                return self._send(200, picture_png(q.get("what", "")), "image/png")
        except LookupError as e:
            return self._json({"error": str(e)}, 404)
        self._json({"error": "not found"}, 404)

    def do_POST(self):
        if not self._gate(write=True):
            return
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path == "/api/advent/upload":
                return self._json({"image": save_upload(q.get("name", "picture"), self._body(MAX_UPLOAD))})
            payload = json.loads(self._body() or b"{}")
            form = payload.get("form") or {}
            if url.path == "/api/check":
                new = settings.dumps(settings.apply(settings.load_personal(), form))
                return self._json({"issues": settings.check(form), "toml": new,
                                   "diff": settings.diff(current_text(), new)})
            if url.path == "/api/preview":
                out = preview(payload.get("page", ""), payload.get("state", "normal"), form, payload.get("extra") or {})
                body, frames = out if isinstance(out, tuple) else (out, 1)
                return self._send(200, body, "image/png", {"X-Frames": str(frames)})
            if url.path == "/api/save":
                res = save(form)
                return self._json(res, 200 if res["ok"] else 400)
        except LookupError as e:
            return self._json({"error": str(e)}, 404)
        except (ValueError, TypeError, KeyError, OSError) as e:
            log.warning("bad request to %s: %s", url.path, e)
            return self._json({"error": f"could not do that: {e}"}, 400)
        self._json({"error": "not found"}, 404)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Serve the display's settings page on your home network.")
    ap.add_argument("--host", default=str(config.get("web.host", "0.0.0.0")))
    ap.add_argument("--port", type=int, default=int(config.get("web.port", 8080)))
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if config.get("web.enabled", True) is False:
        raise SystemExit("The settings page is off ([web] enabled = false in config.toml).")
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    log.info("settings page on http://%s:%d/", os.uname().nodename, args.port)
    srv.serve_forever()


if __name__ == "__main__":
    main()
