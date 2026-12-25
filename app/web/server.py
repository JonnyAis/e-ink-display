"""The settings page: python -m app.web.server [--port 8080]

A small web app the Pi serves on your home network (Python standard library only, no extra packages). It reads
your config.toml, shows each screen as the display will draw it, checks your changes, and saves them.

On the Pi, saving goes through tools/pi_deploy.sh ("config" mode): the new settings are checked against the app,
the old ones are backed up, the display restarts, and if it doesn't come up cleanly the old settings come back.
Anywhere else (your PC) it simply writes config.toml and keeps the previous file as config.toml.bak.

Who can use it: only devices on your own network (private addresses), only through the page itself (every change
needs a header that other web sites can't send), and only under the Pi's own name or address. There is no password,
so anyone on your Wi-Fi can change the display's settings. Turn it off with [web] enabled = false.

When your settings live in a private config repo (docs/HOSTED_SETTINGS.md), saving commits to that repo instead and
the Pi applies it (tools/pi_config_sync.sh). The same page can then run hosted, away from your network:
EINK_HOSTED=1 swaps the home-network rule for "Sign in with GitHub" plus an allowlist of logins (auth.py).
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
import time
from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from PIL import Image

from app import config
from app.web import auth, settings, store

log = logging.getLogger(__name__)
HERE = Path(__file__).resolve().parent
APP_DIR = config.ROOT
DEPLOY = APP_DIR / "tools" / "pi_deploy.sh"
ADVENT_DIR = APP_DIR / "assets" / "advent"
HEADER = "X-Eink-Settings"            # sent by the page; a cross-site form or script can't add it without asking first
MAX_UPLOAD = 8 * 1024 * 1024
SYNC_DIR = APP_DIR / ".config-sync"                 # kept by tools/pi_config_sync.sh when a config repo is set up
SYNC_SCRIPT = APP_DIR / "tools" / "pi_config_sync.sh"
WAIT_SECS = 600                                     # how long a save waits to hear back from the display
HOSTED = os.environ.get("EINK_HOSTED") == "1"
STORE = None                                        # store.GitHubStore / store.GitStore when settings live in a repo
AUTH = None                                         # auth.Auth when HOSTED

_save = {"state": "idle", "log": "", "lock": threading.Lock(), "commit": None, "since": 0.0, "checked": 0.0}
_snap = {"snap": None}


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


def mirror_pictures(snap) -> None:
    """Copy the config repo's pictures into assets/advent/ so previews and checks can use them."""
    for name, blob in snap.pictures.items():
        if not re.fullmatch(r"[A-Za-z0-9._-]+\.png", name):
            continue
        path = ADVENT_DIR / name
        if path.is_file() and store.blob_id(path.read_bytes()) == blob:
            continue
        ADVENT_DIR.mkdir(parents=True, exist_ok=True)
        path.write_bytes(STORE.picture(blob))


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


def make_store(env=os.environ):
    """Where saves go: the config repo through GitHub (hosted), the Pi's config repo clone, or None (config.toml)."""
    if env.get("EINK_CONFIG_REPO"):
        if not env.get("EINK_GITHUB_TOKEN"):
            raise SystemExit("EINK_CONFIG_REPO is set but EINK_GITHUB_TOKEN is not (see docs/HOSTED_SETTINGS.md).")
        return store.GitHubStore(env["EINK_CONFIG_REPO"], env["EINK_GITHUB_TOKEN"], env.get("EINK_CONFIG_BRANCH", "main"))
    if (SYNC_DIR / "repo" / ".git").is_dir() and env.get("EINK_SETTINGS_DIRECT") != "1":
        return store.GitStore(SYNC_DIR, SYNC_SCRIPT)
    return None


def snapshot(refresh=False):
    if refresh or _snap["snap"] is None:
        snap = STORE.snapshot()
        mirror_pictures(snap)
        _snap["snap"] = snap
    return _snap["snap"]


def base() -> tuple[dict, str]:
    """Your settings as saved (a dict without defaults) and the file's text."""
    if STORE is None:
        return settings.load_personal(), current_text()
    snap = snapshot()
    return (settings.tomllib.loads(snap.config) if snap.config.strip() else {}), snap.config


SECTION_NAMES = {"bus": "bus stops", "team": "team", "rotation": "rotation", "greetings": "greetings",
                 "advent": "advent doors", "christmas": "Christmas mode"}


def commit_message(cfg: dict, form: dict, user: str | None = None) -> str:
    old = settings.form_from(cfg)
    changed = [name for key, name in SECTION_NAMES.items() if key in form and form.get(key) != old.get(key)]
    return f"Settings page: {', '.join(changed) or 'save'}" + (f" (by {user})" if user else "")


def _error(message: str) -> dict:
    return {"ok": False, "issues": [{"level": "error", "section": "", "message": message}]}


def save_to_store(form: dict, base_commit: str | None, user: str | None) -> dict:
    """Commit the new settings (and any new door pictures) to the config repo; the Pi applies them."""
    snap = snapshot()
    cfg, _ = base()
    text = settings.dumps(settings.apply(cfg, form))
    files = {store.CONFIG: text.encode("utf-8")}
    for d in ((form.get("advent") or {}).get("doors") or {}).values():
        img = str(d.get("image") or "")
        path = ADVENT_DIR / Path(img).name
        if img.startswith("assets/advent/") and path.is_file():
            data = path.read_bytes()
            if snap.pictures.get(path.name) != store.blob_id(data):
                files[store.PICTURES + path.name] = data
    try:
        new = STORE.commit(base_commit or snap.commit, files, commit_message(cfg, form, user))
    except store.Conflict:
        return _error("Your settings were changed somewhere else since this page loaded. Reload the page to see "
                      "them, then make your change again.")
    except store.StoreError as e:
        return _error(f"Not saved: {e}.")
    pics = {**snap.pictures, **{p[len(store.PICTURES):]: store.blob_id(b) for p, b in files.items()
                                if p.startswith(store.PICTURES)}}
    _snap["snap"] = store.Snapshot(new, text, pics)
    _save.update(state="running", commit=new, since=time.time(), checked=0.0,
                 log=f"Saved to {STORE.name} (commit {new[:7]}). Waiting for the display to pick it up "
                     "(usually within a minute, then about a minute to restart)…")
    return {"ok": True, "state": "running", "log": _save["log"], "commit": new}


def save_status() -> dict:
    """The last save's state; for a config repo save, whether the display has taken it yet."""
    if STORE is not None and _save["state"] == "running" and _save["commit"] and time.time() - _save["checked"] >= 4:
        _save["checked"] = time.time()
        try:
            st = STORE.status() or {}
        except store.StoreError:
            st = {}
        if st.get("commit") == _save["commit"]:
            ok = st.get("result") == "ok"
            _save.update(state="ok" if ok else "failed",
                         log=str(st.get("log") or ("Live on the display." if ok else "The display rejected these settings.")))
        elif time.time() - _save["since"] > WAIT_SECS:
            _save.update(state="saved", log="Saved to the config repo, but the display hasn't picked it up yet. "
                                            "It may be off or offline; it will use these settings when it's back.")
    return {"state": _save["state"], "log": _save["log"], "commit": _save["commit"]}


def display_status() -> dict | None:
    """What the Pi last reported on the config repo's status branch (None if nothing yet, or no config repo)."""
    if STORE is None:
        return None
    try:
        return STORE.status()
    except store.StoreError:
        return None


def save(form: dict, base_commit: str | None = None, user: str | None = None) -> dict:
    issues = settings.check(form)
    if any(i["level"] == "error" for i in issues):
        return {"ok": False, "issues": issues}
    if STORE is not None:
        if not _save["lock"].acquire(blocking=False):
            return _error("A save is already running.")
        try:
            return save_to_store(form, base_commit, user)
        finally:
            _save["lock"].release()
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
    user = None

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

    def _redirect(self, where: str, cookie: str | None = None):
        self.send_response(HTTPStatus.FOUND)
        self.send_header("Location", where)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _page(self, code, title: str, text: str, cookie: str | None = None):
        esc = lambda v: v.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        body = (f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                f'<title>{esc(title)}</title><body style="font:18px system-ui;max-width:32em;margin:12vh auto;padding:0 1em">'
                f'<h1 style="font-size:26px">{esc(title)}</h1><p>{esc(text)}</p><p><a href="/auth/login">Sign in with GitHub</a></p>')
        self._send(code, body.encode(), "text/html; charset=utf-8", {"Set-Cookie": cookie} if cookie else None)

    def _auth_routes(self, path: str, q: dict) -> bool:
        """/healthz and the sign-in pages of the hosted page. True if it answered."""
        if path == "/healthz":
            self._send(200, b'{"ok":true}')
            return True
        if not HOSTED:
            return False
        if path == "/auth/login":
            url, cookie = AUTH.start()
            self._redirect(url, cookie)
            return True
        if path == "/auth/callback":
            try:
                login = AUTH.finish(q.get("code", ""), q.get("state", ""), self.headers.get("Cookie"))
            except auth.AuthError as e:
                self._page(HTTPStatus.FORBIDDEN, "Not signed in", str(e))
                return True
            log.info("signed in: %s", login)
            self._redirect("/", AUTH.session_cookie(login))
            return True
        if path == "/auth/logout":
            self._page(200, "Signed out", "You're signed out of the display settings.", AUTH.logout_cookie())
            return True
        return False

    def _gate(self, write=False) -> bool:
        if HOSTED:
            self.user = AUTH.user(self.headers.get("Cookie"))
            if not self.user:
                if write or self.path.startswith("/api/"):
                    self._send(HTTPStatus.UNAUTHORIZED, b'{"error":"sign in first"}')
                else:
                    self._redirect("/auth/login")
                return False
        elif not allowed_client(self.client_address[0]) or not allowed_host(self.headers.get("Host", "")):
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
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if self._auth_routes(url.path, q) or not self._gate():
            return
        try:
            if url.path in ("/", "/index.html"):
                return self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
            if url.path == "/api/settings":
                adv = settings.advent_module()
                snap = snapshot(refresh=True) if STORE is not None else None
                cfg, _ = base()
                return self._json({
                    "form": settings.form_from(cfg),
                    "file": config_path().name if snap is None else f"config.toml in {STORE.name}",
                    "has_file": config.personal_path() is not None if snap is None else bool(snap.config.strip()),
                    "on_pi": on_pi(), "hosted": HOSTED, "user": self.user,
                    "store": STORE.kind if STORE is not None else None, "commit": snap.commit if snap else None,
                    "display": display_status(),
                    "leagues": settings.LEAGUES, "styles": settings.GREETING_STYLES,
                    "advent": None if not adv else {
                        "pictures": list(adv.PICTURES), "images": uploaded_images(),
                        "defaults": {str(k): {"caption": c, "picture": p} for k, (c, p) in adv.DOORS.items()},
                        "today": date.today().day if date.today().month == 12 else 1},
                    "save": save_status()})
            if url.path == "/api/save":
                return self._json(save_status())
            if url.path == "/api/picture.png":
                return self._send(200, picture_png(q.get("what", "")), "image/png")
        except LookupError as e:
            return self._json({"error": str(e)}, 404)
        except store.StoreError as e:
            log.warning("config repo: %s", e)
            return self._json({"error": f"Can't read your settings from the config repo: {e}."}, 503)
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
                cfg, old = base()
                new = settings.dumps(settings.apply(cfg, form))
                return self._json({"issues": settings.check(form), "toml": new, "diff": settings.diff(old, new)})
            if url.path == "/api/preview":
                out = preview(payload.get("page", ""), payload.get("state", "normal"), form, payload.get("extra") or {})
                body, frames = out if isinstance(out, tuple) else (out, 1)
                return self._send(200, body, "image/png", {"X-Frames": str(frames)})
            if url.path == "/api/save":
                res = save(form, payload.get("base"), self.user)
                return self._json(res, 200 if res["ok"] else 400)
        except LookupError as e:
            return self._json({"error": str(e)}, 404)
        except store.StoreError as e:
            log.warning("config repo: %s", e)
            return self._json({"error": f"Can't reach the config repo: {e}."}, 503)
        except (ValueError, TypeError, KeyError, OSError) as e:
            log.warning("bad request to %s: %s", url.path, e)
            return self._json({"error": f"could not do that: {e}"}, 400)
        self._json({"error": "not found"}, 404)


def main(argv=None):
    global STORE, AUTH
    ap = argparse.ArgumentParser(description="Serve the display's settings page on your home network.")
    ap.add_argument("--host", default=str(config.get("web.host", "0.0.0.0")))
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT") or config.get("web.port", 8080)))
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    STORE = make_store()
    if HOSTED:
        if not isinstance(STORE, store.GitHubStore):
            raise SystemExit("The hosted page needs EINK_CONFIG_REPO and EINK_GITHUB_TOKEN (see docs/HOSTED_SETTINGS.md).")
        try:
            AUTH = auth.Auth.from_env(os.environ)
        except ValueError as e:
            raise SystemExit(f"Hosted sign-in isn't set up: {e} (see docs/HOSTED_SETTINGS.md).")
        log.info("hosted settings page for %s; allowed: %s", STORE.name, ", ".join(sorted(AUTH.allowed)))
    elif config.get("web.enabled", True) is False:
        raise SystemExit("The settings page is off ([web] enabled = false in config.toml).")
    elif STORE is not None:
        log.info("saving to the config repo %s", STORE.name)
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    log.info("settings page on http://%s:%d/", os.uname().nodename, args.port)
    srv.serve_forever()


if __name__ == "__main__":
    main()
