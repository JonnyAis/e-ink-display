"""Sign-in for the hosted settings page: "Sign in with GitHub", and only the GitHub accounts you list get in.

The page never keeps your GitHub token: it uses it once to learn your login, then forgets it. What it keeps is a
signed cookie (login + expiry) that only this server can make, checked against the allowlist on every request, so
taking someone off the list locks them out at once. Writing to the config repo uses the server's own narrow token
(see store.py), never yours.

Set on the host (see docs/HOSTED_SETTINGS.md):
    EINK_GITHUB_CLIENT_ID, EINK_GITHUB_CLIENT_SECRET   from your GitHub OAuth app
    EINK_ALLOWED_LOGINS                               comma-separated GitHub logins
    EINK_SESSION_SECRET                               a long random string
    EINK_PUBLIC_URL                                   the page's address, e.g. https://settings.example.app
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from http.cookies import CookieError, SimpleCookie
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SESSION = "eink_session"
STATE = "eink_oauth_state"
MAX_AGE = 30 * 24 * 3600


class AuthError(Exception):
    pass


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


class Auth:
    def __init__(self, client_id: str, client_secret: str, allowed, secret: str, public_url: str,
                 opener=urlopen, max_age: int = MAX_AGE, clock=time.time):
        if not (client_id and client_secret and secret and public_url):
            raise ValueError("hosted sign-in needs a client id, client secret, session secret and public URL")
        if len(secret) < 32:
            raise ValueError("EINK_SESSION_SECRET must be at least 32 characters")
        self.allowed = {a.strip().lower() for a in allowed if a.strip()}
        if not self.allowed:
            raise ValueError("EINK_ALLOWED_LOGINS must name at least one GitHub login")
        self.client_id, self.client_secret = client_id, client_secret
        self.key, self.public_url = secret.encode(), public_url.rstrip("/")
        self._open, self.max_age, self.clock = opener, max_age, clock

    @classmethod
    def from_env(cls, env) -> "Auth":
        return cls(env.get("EINK_GITHUB_CLIENT_ID", ""), env.get("EINK_GITHUB_CLIENT_SECRET", ""),
                   env.get("EINK_ALLOWED_LOGINS", "").split(","), env.get("EINK_SESSION_SECRET", ""),
                   env.get("EINK_PUBLIC_URL", ""))

    @property
    def redirect_uri(self) -> str:
        return self.public_url + "/auth/callback"

    # ---- signing
    def sign(self, value: str) -> str:
        return value + "." + _b64(hmac.new(self.key, value.encode(), hashlib.sha256).digest())

    def unsign(self, token: str) -> str | None:
        value, _, sig = (token or "").rpartition(".")
        good = _b64(hmac.new(self.key, value.encode(), hashlib.sha256).digest())
        return value if value and hmac.compare_digest(sig, good) else None

    @staticmethod
    def _cookie(header: str | None, name: str) -> str | None:
        try:
            c = SimpleCookie(header or "")
        except CookieError:
            return None
        return c[name].value if name in c else None

    def _set(self, name: str, value: str, max_age: int) -> str:
        return f"{name}={value}; Path=/; Max-Age={max_age}; HttpOnly; Secure; SameSite=Lax"

    # ---- sessions
    def user(self, cookie_header: str | None) -> str | None:
        """The signed-in GitHub login, or None (no cookie, forged, expired, or no longer on the allowlist)."""
        value = self.unsign(self._cookie(cookie_header, SESSION) or "")
        if not value or "|" not in value:
            return None
        login, _, exp = value.rpartition("|")
        if not exp.isdigit() or int(exp) < self.clock() or login.lower() not in self.allowed:
            return None
        return login

    def session_cookie(self, login: str) -> str:
        return self._set(SESSION, self.sign(f"{login}|{int(self.clock()) + self.max_age}"), self.max_age)

    def logout_cookie(self) -> str:
        return self._set(SESSION, "", 0)

    # ---- the GitHub round trip
    def start(self) -> tuple[str, str]:
        """(URL to send the browser to, Set-Cookie header that remembers this attempt for 10 minutes)."""
        state = secrets.token_urlsafe(24)
        url = "https://github.com/login/oauth/authorize?" + urlencode(
            {"client_id": self.client_id, "redirect_uri": self.redirect_uri, "state": state, "scope": "",
             "allow_signup": "false"})
        return url, self._set(STATE, self.sign(state), 600)

    def finish(self, code: str, state: str, cookie_header: str | None) -> str:
        """Check GitHub's answer and return the login. Raises AuthError if anything is off."""
        expected = self.unsign(self._cookie(cookie_header, STATE) or "")
        if not code or not state or not expected or not hmac.compare_digest(expected, state):
            raise AuthError("That sign-in link expired or didn't start here. Try again.")
        token = self._post_json("https://github.com/login/oauth/access_token",
                                {"client_id": self.client_id, "client_secret": self.client_secret, "code": code,
                                 "redirect_uri": self.redirect_uri}).get("access_token")
        if not token:
            raise AuthError("GitHub didn't confirm the sign-in. Try again.")
        login = str(self._get_json("https://api.github.com/user", token).get("login") or "")
        if login.lower() not in self.allowed:
            raise AuthError(f"The GitHub account {login or '(unknown)'} isn't allowed to change this display.")
        return login

    def _post_json(self, url, body) -> dict:
        req = Request(url, data=urlencode(body).encode(), method="POST",
                      headers={"Accept": "application/json", "User-Agent": "eink-settings"})
        return self._fetch(req)

    def _get_json(self, url, token) -> dict:
        req = Request(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                    "User-Agent": "eink-settings"})
        return self._fetch(req)

    def _fetch(self, req) -> dict:
        try:
            with self._open(req, timeout=20) as r:
                return json.loads(r.read() or b"{}")
        except (HTTPError, URLError, TimeoutError, ValueError) as e:
            raise AuthError("Couldn't reach GitHub to sign you in. Try again.") from e
