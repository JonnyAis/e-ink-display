"""Where the settings page keeps your settings when they live in a private "config repo".

The config repo holds exactly two things:
    config.toml              your settings, the same file as today
    pictures/advent/*.png    your own advent door pictures (config.toml points at them as assets/advent/<name>.png)
and the Pi reports back on a separate `status` branch (status.json), written by tools/pi_config_sync.sh.

Two ways to reach it, same interface:
    GitHubStore  the hosted page: GitHub's REST API with a token that can write the config repo and nothing else
    GitStore     the Pi's own page: the clone tools/pi_config_sync.sh keeps, pushed with the Pi's deploy key

Every save names the commit it started from. If the repo moved since (a save from another device), the save is
refused with Conflict instead of overwriting it. Standard library only, like the rest of app/web.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

CONFIG = "config.toml"
PICTURES = "pictures/advent/"
STATUS = "status.json"
AUTHOR = {"GIT_AUTHOR_NAME": "E-ink settings page", "GIT_AUTHOR_EMAIL": "eink-settings@users.noreply.github.com",
          "GIT_COMMITTER_NAME": "E-ink settings page", "GIT_COMMITTER_EMAIL": "eink-settings@users.noreply.github.com"}


class StoreError(Exception):
    """The config repo can't be read or written right now (offline, bad token, empty repo...)."""


class Conflict(StoreError):
    """The config repo changed since this page loaded it."""


@dataclass
class Snapshot:
    commit: str                                     # the commit on main these settings came from
    config: str                                     # config.toml text ("" if the repo has none yet)
    pictures: dict[str, str] = field(default_factory=dict)   # file name -> git blob id, for pictures/advent/


def blob_id(data: bytes) -> str:
    """Git's id for a file's contents, so a picture that is already in the repo isn't uploaded again."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


# ------------------------------------------------------------- GitHub API ----

class GitHubStore:
    kind = "github"

    def __init__(self, repo: str, token: str, branch: str = "main", status_branch: str = "status",
                 api: str = "https://api.github.com", opener=urlopen):
        if repo.count("/") != 1:
            raise ValueError("config repo must look like owner/name")
        self.repo, self.token, self.branch, self.status_branch = repo, token, branch, status_branch
        self.api, self._open = api.rstrip("/"), opener

    @property
    def name(self) -> str:
        return self.repo

    def _call(self, method: str, path: str, body=None, missing_ok=False):
        req = Request(f"{self.api}/repos/{self.repo}/{path}", method=method,
                      data=None if body is None else json.dumps(body).encode(),
                      headers={"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "eink-settings",
                               **({"Content-Type": "application/json"} if body is not None else {})})
        try:
            with self._open(req, timeout=20) as r:
                return json.loads(r.read() or b"null")
        except HTTPError as e:
            if missing_ok and e.code == 404:
                return None
            if e.code == 422 and method == "PATCH":
                raise Conflict("the config repo moved on") from e
            if e.code in (401, 403):
                raise StoreError("GitHub refused the settings page's token (expired, or no access to the config repo)") from e
            if e.code in (404, 409):
                raise StoreError(f"GitHub can't find the config repo {self.repo} or its {self.branch} branch") from e
            raise StoreError(f"GitHub answered {e.code}") from e
        except (URLError, TimeoutError) as e:
            raise StoreError("can't reach GitHub right now") from e

    def head(self) -> str:
        return self._call("GET", f"git/ref/heads/{quote(self.branch)}")["object"]["sha"]

    def snapshot(self) -> Snapshot:
        commit = self.head()
        tree = self._call("GET", f"git/trees/{commit}?recursive=1")
        files = {t["path"]: t["sha"] for t in tree.get("tree", []) if t.get("type") == "blob"}
        text = ""
        if CONFIG in files:
            text = base64.b64decode(self._call("GET", f"git/blobs/{files[CONFIG]}")["content"]).decode("utf-8")
        pics = {p[len(PICTURES):]: sha for p, sha in files.items()
                if p.startswith(PICTURES) and "/" not in p[len(PICTURES):] and p.endswith(".png")}
        return Snapshot(commit, text, pics)

    def picture(self, blob: str) -> bytes:
        return base64.b64decode(self._call("GET", f"git/blobs/{blob}")["content"])

    def commit(self, base: str, files: dict[str, bytes], message: str) -> str:
        head = self.head()
        if head != base:
            raise Conflict("the config repo moved on")
        tree = self._call("GET", f"git/commits/{head}")["tree"]["sha"]
        entries = []
        for path, data in files.items():
            blob = self._call("POST", "git/blobs", {"content": base64.b64encode(data).decode(), "encoding": "base64"})
            entries.append({"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
        new_tree = self._call("POST", "git/trees", {"base_tree": tree, "tree": entries})["sha"]
        new = self._call("POST", "git/commits", {"message": message, "tree": new_tree, "parents": [head]})["sha"]
        self._call("PATCH", f"git/refs/heads/{quote(self.branch)}", {"sha": new, "force": False})
        return new

    def status(self) -> dict | None:
        got = self._call("GET", f"contents/{STATUS}?ref={quote(self.status_branch)}", missing_ok=True)
        if not got or "content" not in got:
            return None
        try:
            return json.loads(base64.b64decode(got["content"]))
        except ValueError:
            return None


# ------------------------------------------------------- the Pi's own clone ----

class GitStore:
    """The clone that tools/pi_config_sync.sh keeps in <app>/.config-sync/repo.

    Saves never touch its working tree (the sync script owns that): they build a commit with git's plumbing, push it,
    then start the sync so the display picks it up within seconds instead of at the next minute."""
    kind = "git"

    def __init__(self, sync_dir: Path, sync_script: Path | None = None, branch: str = "main"):
        self.dir, self.clone, self.branch = Path(sync_dir), Path(sync_dir) / "repo", branch
        self.script = sync_script

    @property
    def name(self) -> str:
        try:
            url = self._git("remote", "get-url", "origin").strip()
        except StoreError:
            return "config repo"
        return url.rsplit(":", 1)[-1].removesuffix(".git") if url.startswith("git@") else url

    def _env(self) -> dict:
        env = {**os.environ, **AUTHOR}
        key = Path(os.environ.get("CONFIG_KEY", Path.home() / ".ssh" / "eink_config")).expanduser()
        if key.is_file():
            env["GIT_SSH_COMMAND"] = f"ssh -i {key} -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
        return env

    def _git(self, *args, data: bytes | None = None, env: dict | None = None, timeout=30, raw=False):
        try:
            r = subprocess.run(["git", "-C", str(self.clone), *args], input=data, capture_output=True,
                               env=env or self._env(), timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise StoreError(f"git {args[0]} did not finish") from e
        if r.returncode:
            raise StoreError(r.stderr.decode(errors="replace").strip() or f"git {args[0]} failed")
        return r.stdout if raw else r.stdout.decode()

    def _remote(self) -> str:
        return f"refs/remotes/origin/{self.branch}"

    def _fetch(self):
        self._git("fetch", "--quiet", "origin", f"+refs/heads/{self.branch}:{self._remote()}", timeout=60)

    def snapshot(self) -> Snapshot:
        if not (self.clone / ".git").is_dir():
            raise StoreError("the config repo hasn't been fetched on this Pi yet (see docs/HOSTED_SETTINGS.md)")
        try:
            self._fetch()
        except StoreError:
            pass                                    # offline: show what the Pi has; saving will say so
        commit = self._git("rev-parse", self._remote()).strip()
        try:
            text = self._git("show", f"{commit}:{CONFIG}")
        except StoreError:
            text = ""
        pics = {}
        for line in self._git("ls-tree", commit, PICTURES).splitlines():
            meta, path = line.split("\t", 1)
            name = path[len(PICTURES):]
            if meta.split()[1] == "blob" and name.endswith(".png") and "/" not in name:
                pics[name] = meta.split()[2]
        return Snapshot(commit, text, pics)

    def picture(self, blob: str) -> bytes:
        return self._git("cat-file", "blob", blob, raw=True)

    def commit(self, base: str, files: dict[str, bytes], message: str) -> str:
        try:
            self._fetch()
        except StoreError as e:
            raise StoreError("can't reach GitHub, so nothing was saved. Your settings live in the config repo; "
                             "try again when the Pi is back online") from e
        head = self._git("rev-parse", self._remote()).strip()
        if head != base:
            raise Conflict("the config repo moved on")
        fd, index = tempfile.mkstemp(prefix="eink-index-")
        os.close(fd)
        env = {**self._env(), "GIT_INDEX_FILE": index}
        try:
            self._git("read-tree", head, env=env)
            for path, data in files.items():
                blob = self._git("hash-object", "-w", "--stdin", data=data, env=env).strip()
                self._git("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=env)
            tree = self._git("write-tree", env=env).strip()
            new = self._git("commit-tree", tree, "-p", head, "-m", message, env=env).strip()
        finally:
            os.unlink(index)
        try:
            self._git("push", "--quiet", "origin", f"{new}:refs/heads/{self.branch}", timeout=60)
        except StoreError as e:
            if "rejected" in str(e) or "non-fast-forward" in str(e) or "fetch first" in str(e):
                raise Conflict("the config repo moved on") from e
            raise
        self._git("update-ref", self._remote(), new)
        if self.script and Path(self.script).is_file():       # apply it now rather than at the next timer tick
            subprocess.Popen(["bash", str(self.script)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True, env={k: v for k, v in os.environ.items() if k != "EINK_CONFIG"})
        return new

    def status(self) -> dict | None:
        try:
            return json.loads((self.dir / STATUS).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
