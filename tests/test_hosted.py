"""Settings in a private config repo: the GitHub and Pi stores, hosted sign-in, the hosted server and the Pi's sync."""
import base64
import hashlib
import io
import json
import os
import shutil
import subprocess
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

import pytest

from app.web import auth, server, settings, store

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

ROOT = Path(__file__).resolve().parent.parent
GOOD = '[bus]\nstops = ["1_100", "1_200"]\ntitles = ["Left", "Right"]\n\n[privacy]\nextra_terms = ["keep me"]\n'
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


# ---------------------------------------------------------------- a fake GitHub ----

class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeGitHub:
    """Just enough of GitHub's git data API for GitHubStore: refs, trees, blobs, commits, contents."""

    def __init__(self, files: dict[str, bytes]):
        self.objects, self.refs, self.calls = {}, {}, []
        self.refs["main"] = self._commit(files, [], "first")

    def _put(self, obj):
        if "blob" in obj:                                   # blobs get git's own ids, like on GitHub
            key = store.blob_id(base64.b64decode(obj["blob"]))
        else:
            key = hashlib.sha1(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()
        self.objects[key] = obj
        return key

    def _commit(self, files, parents, message):
        tree = self._put({"tree": {p: self._put({"blob": base64.b64encode(b).decode()}) for p, b in files.items()}})
        return self._put({"commit": {"tree": tree, "parents": parents, "message": message}})

    def files(self, ref="main") -> dict[str, bytes]:
        tree = self.objects[self.objects[self.refs[ref]]["commit"]["tree"]]["tree"]
        return {p: base64.b64decode(self.objects[s]["blob"]) for p, s in tree.items()}

    def push(self, files, ref="main", message="elsewhere"):
        self.refs[ref] = self._commit({**self.files(ref), **files}, [self.refs[ref]], message)

    def __call__(self, req: Request, timeout=None):
        url = urlparse(req.full_url)
        path, method = url.path.split("/repos/me/settings/", 1)[1], req.get_method()
        body = json.loads(req.data) if req.data else None
        self.calls.append((method, path))
        assert req.headers["Authorization"] == "Bearer tok"
        if path.startswith("git/ref/heads/"):
            return self._ok({"object": {"sha": self.refs[path.rsplit("/", 1)[1]]}})
        if path.startswith("git/trees/") and method == "GET":
            tree = self.objects[self.objects[path.split("/")[2]]["commit"]["tree"]]["tree"]
            return self._ok({"tree": [{"path": p, "type": "blob", "sha": s} for p, s in tree.items()]})
        if path.startswith("git/blobs/"):
            return self._ok({"content": self.objects[path.split("/")[2]]["blob"]})
        if path == "git/blobs":
            return self._ok({"sha": self._put({"blob": body["content"]})})
        if path.startswith("git/commits/"):
            return self._ok({"tree": {"sha": self.objects[path.split("/")[2]]["commit"]["tree"]}})
        if path == "git/trees":
            tree = dict(self.objects[body["base_tree"]]["tree"])
            tree.update({e["path"]: e["sha"] for e in body["tree"]})
            return self._ok({"sha": self._put({"tree": tree})})
        if path == "git/commits":
            return self._ok({"sha": self._put({"commit": {"tree": body["tree"], "parents": body["parents"],
                                                          "message": body["message"]}})})
        if path.startswith("git/refs/heads/") and method == "PATCH":
            ref = path.rsplit("/", 1)[1]
            if self.refs[ref] not in self.objects[body["sha"]]["commit"]["parents"]:
                raise HTTPError(req.full_url, 422, "not a fast forward", {}, None)
            self.refs[ref] = body["sha"]
            return self._ok({})
        if path.startswith("contents/status.json"):
            ref = parse_qs(url.query)["ref"][0]
            if ref not in self.refs:
                raise HTTPError(req.full_url, 404, "missing", {}, None)
            return self._ok({"content": base64.b64encode(self.files(ref)["status.json"]).decode()})
        raise AssertionError(f"unexpected call {method} {path}")

    @staticmethod
    def _ok(obj):
        return _Resp(json.dumps(obj).encode())


def github(files=None):
    fake = FakeGitHub(files or {"config.toml": GOOD.encode(), "pictures/advent/logo.png": b"PNG1"})
    return fake, store.GitHubStore("me/settings", "tok", opener=fake)


def test_github_store_reads_and_commits():
    fake, gh = github()
    snap = gh.snapshot()
    assert snap.config == GOOD and snap.pictures == {"logo.png": store.blob_id(b"PNG1")}
    new = gh.commit(snap.commit, {"config.toml": b"x = 1\n", "pictures/advent/new.png": b"PNG2"}, "Settings page: bus")
    assert fake.refs["main"] == new
    assert fake.files() == {"config.toml": b"x = 1\n", "pictures/advent/logo.png": b"PNG1",
                            "pictures/advent/new.png": b"PNG2"}
    assert gh.status() is None


def test_github_store_refuses_to_overwrite_a_newer_save():
    fake, gh = github()
    snap = gh.snapshot()
    fake.push({"config.toml": b"# from the phone\n"})
    with pytest.raises(store.Conflict):
        gh.commit(snap.commit, {"config.toml": b"x = 1\n"}, "laptop")
    assert fake.files()["config.toml"] == b"# from the phone\n"


def test_github_store_reads_the_pi_status():
    fake, gh = github()
    fake.refs["status"] = fake._commit({"status.json": b'{"commit": "abc", "result": "ok"}'}, [], "status")
    assert gh.status() == {"commit": "abc", "result": "ok"}


def test_blob_id_matches_git():
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    out = subprocess.run(["git", "hash-object", "--stdin"], input=b"hello\n", capture_output=True).stdout
    assert store.blob_id(b"hello\n") == out.decode().strip()


# ---------------------------------------------------------------- sign-in ----

SECRET = "s" * 40


def make_auth(opener=None, clock=time.time):
    return auth.Auth("cid", "csecret", ["JonDoe", "pal"], SECRET, "https://settings.example.app/",
                     opener=opener, clock=clock)


def cookie_of(set_cookie: str) -> str:
    return set_cookie.split(";", 1)[0]


def test_session_cookie_round_trip_expiry_and_allowlist():
    now = [1_000_000.0]
    a = make_auth(clock=lambda: now[0])
    c = cookie_of(a.session_cookie("JonDoe"))
    assert a.user(c) == "JonDoe"
    assert a.user(c.replace("JonDoe", "Mallory")) is None                 # forged
    assert a.user(None) is None and a.user("eink_session=garbage") is None
    assert "HttpOnly" in a.session_cookie("x") and "Secure" in a.session_cookie("x")
    now[0] += auth.MAX_AGE + 1
    assert a.user(c) is None                                              # expired
    now[0] -= auth.MAX_AGE
    a.allowed.discard("jondoe")
    assert a.user(c) is None                                              # taken off the list


def fake_github_login(login):
    def opener(req, timeout=None):
        if "access_token" in req.full_url:
            assert b"code=the-code" in req.data
            return _Resp(b'{"access_token": "user-token"}')
        assert req.full_url == "https://api.github.com/user"
        return _Resp(json.dumps({"login": login}).encode())
    return opener


def test_sign_in_checks_state_and_allowlist():
    a = make_auth(fake_github_login("jondoe"))
    url, state_cookie = a.start()
    q = parse_qs(urlparse(url).query)
    assert q["redirect_uri"] == ["https://settings.example.app/auth/callback"]
    assert a.finish("the-code", q["state"][0], cookie_of(state_cookie)) == "jondoe"
    with pytest.raises(auth.AuthError):
        a.finish("the-code", "another-state", cookie_of(state_cookie))   # not started here
    b = make_auth(fake_github_login("stranger"))
    url, state_cookie = b.start()
    with pytest.raises(auth.AuthError, match="isn't allowed"):
        b.finish("the-code", parse_qs(urlparse(url).query)["state"][0], cookie_of(state_cookie))


def test_auth_refuses_weak_setup():
    with pytest.raises(ValueError):
        auth.Auth("cid", "cs", ["me"], "short", "https://x")
    with pytest.raises(ValueError):
        auth.Auth("cid", "cs", [" "], SECRET, "https://x")


# ---------------------------------------------------------------- the hosted server ----

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    fake, gh = github()
    a = make_auth()
    monkeypatch.setattr(server, "HOSTED", True)
    monkeypatch.setattr(server, "AUTH", a)
    monkeypatch.setattr(server, "STORE", gh)
    monkeypatch.setattr(server, "ADVENT_DIR", tmp_path / "advent")
    monkeypatch.setattr(server, "_snap", {"snap": None})
    monkeypatch.setattr(server, "_save", {"state": "idle", "log": "", "lock": threading.Lock(), "commit": None,
                                          "since": 0.0, "checked": 0.0})
    srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", fake, cookie_of(a.session_cookie("JonDoe"))
    srv.shutdown()


def call(url, cookie=None, body=None, header=True):
    h = {"Content-Type": "application/json"}
    if cookie:
        h["Cookie"] = cookie
    if header and body is not None:
        h[server.HEADER] = "1"
    return build_opener(NoRedirect).open(Request(url, None if body is None else json.dumps(body).encode(), h))


def test_hosted_page_needs_sign_in(hosted):
    url, _, _ = hosted
    assert json.load(urlopen(url + "/healthz")) == {"ok": True}
    with pytest.raises(HTTPError) as e:
        call(url + "/")
    assert e.value.code == 302 and e.value.headers["Location"] == "/auth/login"
    with pytest.raises(HTTPError) as e:
        call(url + "/api/settings")
    assert e.value.code == 401
    with pytest.raises(HTTPError) as e:
        call(url + "/auth/login")
    assert e.value.headers["Location"].startswith("https://github.com/login/oauth/authorize?")


def test_hosted_save_commits_to_the_repo_and_waits_for_the_display(hosted):
    url, fake, cookie = hosted
    info = json.load(call(url + "/api/settings", cookie))
    assert info["store"] == "github" and info["user"] == "JonDoe" and info["hosted"] is True
    assert info["form"]["bus"]["stops"] == ["1_100", "1_200"]
    assert (server.ADVENT_DIR / "logo.png").read_bytes() == b"PNG1"        # pictures mirrored for previews

    form = info["form"]
    form["greetings"] = [{"name": "Sam", "style": "spooky", "every_secs": 60, "show_secs": 2}]
    (server.ADVENT_DIR / "star.png").write_bytes(b"PNG-STAR")
    form["advent"]["doors"]["7"] = {"caption": "Star", "image": "assets/advent/star.png"}
    res = json.load(call(url + "/api/save", cookie, {"form": form, "base": info["commit"]}))
    assert res["ok"] and res["state"] == "running"

    saved = tomllib.loads(fake.files()["config.toml"].decode())
    assert saved["greetings"][0]["name"] == "Sam" and saved["privacy"]["extra_terms"] == ["keep me"]
    assert fake.files()["pictures/advent/star.png"] == b"PNG-STAR"
    assert "logo.png" in str(fake.files().keys())
    message = fake.objects[fake.refs["main"]]["commit"]["message"]
    assert "greetings" in message and "advent doors" in message and "JonDoe" in message

    fake.refs["status"] = fake._commit(
        {"status.json": json.dumps({"commit": res["commit"], "result": "ok", "log": "OK"}).encode()}, [], "s")
    server._save["checked"] = 0
    assert json.load(call(url + "/api/save", cookie))["state"] == "ok"


def test_hosted_save_refuses_when_the_repo_moved(hosted):
    url, fake, cookie = hosted
    info = json.load(call(url + "/api/settings", cookie))
    fake.push({"config.toml": b"# changed on the Pi page\n"})
    with pytest.raises(HTTPError) as e:
        call(url + "/api/save", cookie, {"form": info["form"], "base": info["commit"]})
    assert e.value.code == 400 and "Reload" in json.load(e.value)["issues"][0]["message"]
    assert fake.files()["config.toml"] == b"# changed on the Pi page\n"


def test_hosted_writes_still_need_the_page_header(hosted):
    url, _, cookie = hosted
    info = json.load(call(url + "/api/settings", cookie))
    with pytest.raises(HTTPError) as e:
        call(url + "/api/save", cookie, {"form": info["form"]}, header=False)
    assert e.value.code == 403


# ---------------------------------------------------------------- the Pi: clone store and sync script ----

def git(cwd, *args, **kw):
    env = {**os.environ, **store.AUTHOR}
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True, env=env, **kw).stdout


@pytest.fixture
def config_repo(tmp_path):
    """A bare 'GitHub' repo holding config.toml and a picture, plus a working copy to push 'other' changes from."""
    remote, work = tmp_path / "remote.git", tmp_path / "work"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    subprocess.run(["git", "clone", "-q", str(remote), str(work)], check=True, capture_output=True)
    git(work, "checkout", "-q", "-b", "main")
    (work / "pictures" / "advent").mkdir(parents=True)
    (work / "config.toml").write_text(GOOD)
    (work / "pictures" / "advent" / "logo.png").write_bytes(b"PNG1")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "first")
    git(work, "push", "-q", "origin", "main")
    return remote, work


def run_sync(app, remote, deploy_rc=0):
    deploy = app / "fake_deploy.sh"
    deploy.write_text(f'#!/usr/bin/env bash\ncp "$2" "$APP_DIR/config.toml"; echo "[deploy] OK"; exit {deploy_rc}\n')
    env = {**os.environ, "APP_DIR": str(app), "CONFIG_REPO": str(remote), "DEPLOY": str(deploy),
           "EINK_PI_ENV": str(app / "none.env"), "CONFIG_KEY": str(app / "no-key")}
    return subprocess.run(["bash", str(ROOT / "tools" / "pi_config_sync.sh")], env=env, capture_output=True, text=True)


@needs_git
def test_pi_sync_applies_reports_and_skips_a_rejected_commit(tmp_path, config_repo):
    remote, work = config_repo
    app = tmp_path / "app"
    app.mkdir()
    r = run_sync(app, remote)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (app / "config.toml").read_text() == GOOD
    assert (app / "assets" / "advent" / "logo.png").read_bytes() == b"PNG1"
    head = git(work, "rev-parse", "HEAD").strip()
    status = json.loads(git(remote, "show", "status:status.json"))
    assert status["commit"] == head and status["result"] == "ok"
    assert run_sync(app, remote).stdout == ""                       # nothing new: quiet

    (work / "config.toml").write_text(GOOD + "\n[future]\nx = 1\n")
    git(work, "commit", "-qam", "bad")
    git(work, "push", "-q", "origin", "main")
    r = run_sync(app, remote, deploy_rc=1)
    assert r.returncode == 1
    status = json.loads(git(remote, "show", "status:status.json"))
    assert status["result"] == "failed" and "[deploy] OK" in status["log"]
    assert run_sync(app, remote, deploy_rc=0).returncode == 0          # not retried until main moves
    assert json.loads(git(remote, "show", "status:status.json"))["result"] == "failed"


@needs_git
def test_pi_page_saves_through_the_clone_and_refuses_stale_saves(tmp_path, config_repo):
    remote, work = config_repo
    app = tmp_path / "app"
    app.mkdir()
    assert run_sync(app, remote).returncode == 0
    gs = store.GitStore(app / ".config-sync")
    snap = gs.snapshot()
    assert snap.config == GOOD and set(snap.pictures) == {"logo.png"}
    assert gs.picture(snap.pictures["logo.png"]) == b"PNG1"
    new = gs.commit(snap.commit, {"config.toml": b"# new\n"}, "Settings page: bus")
    git(work, "pull", "-q", "origin", "main")
    assert (work / "config.toml").read_text() == "# new\n" and git(work, "rev-parse", "HEAD").strip() == new
    assert gs.status()["result"] == "ok"

    (work / "config.toml").write_text("# from the phone\n")
    git(work, "commit", "-qam", "phone")
    git(work, "push", "-q", "origin", "main")
    with pytest.raises(store.Conflict):
        gs.commit(new, {"config.toml": b"# stale\n"}, "late")
