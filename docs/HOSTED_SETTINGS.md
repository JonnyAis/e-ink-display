# Settings from anywhere: the config repo and the hosted page

Optional. Without it nothing changes: settings stay in `config.toml` on your PC and the Pi, and the Pi's own settings
page works on your home network as described in [SETTINGS_PAGE.md](SETTINGS_PAGE.md).

With it, your settings live in **one private GitHub repo** (the "config repo"). Every way of changing them becomes a
commit to that repo, and only the Pi's sync script writes the Pi's `config.toml`:

```
hosted page (phone, anywhere) ─┐
Pi settings page (home Wi-Fi) ─┼─ commit ─▶ config repo (private) ─▶ Pi: sync every minute ─▶ check, restart, roll back
your PC / a Claude session ────┘                    ▲                                              │
                                                    └──────────── status branch (status.json) ◀────┘
```

- **One source of truth.** No more PC copy and Pi copy drifting apart.
- **History is your undo.** Every save is a commit with a plain message ("Settings page: greetings (by you)").
- **Nothing reaches into your home.** The Pi only pulls from GitHub, as it already does for code (`live` tag).
- **Bad settings can't brick the display.** Three gates: the page's checks, the config repo's own check
  (GitHub Actions), and `pi_deploy.sh config` on the Pi, which puts the old settings back if the display doesn't come
  up. A rejected commit isn't retried until the repo moves again.
- **Secrets never go there.** `.env` (API keys) stays on the Pi.

## What's in the config repo

| Path | What it is |
|---|---|
| `config.toml` | Your settings, the same file as today ([CONFIG.md](CONFIG.md)) |
| `pictures/advent/*.png` | Your own advent door pictures; `config.toml` points at them as `assets/advent/<name>.png` |
| `.github/workflows/check.yml` | Checks each change with the display's own code at the `live` tag |
| `status` branch, `status.json` | Written by the Pi: the commit it last tried, `ok` or `failed`, when, and the log |

A starter README and the check are in [`tools/config-repo/`](../tools/config-repo/). `tools/check_config.py` is the
check itself; you can run it on any `config.toml`.

## Setup

### 1. The config repo

Create a **private** repo (any name), add your current `config.toml`, your `assets/advent/*.png` as
`pictures/advent/`, and the files from `tools/config-repo/`. Push to `main`.

### 2. The Pi

Add the repo's SSH address to `pi.env` on your PC, then re-run the installer:

```
PI_CONFIG_REPO=git@github.com:<you>/<config repo>.git
```
```powershell
. .\tools\pi.ps1
Pi-InstallAutoDeploy
```

It prints a key. Add it to the config repo under **Settings > Deploy keys**, with **Allow write access** ticked (the Pi
writes its status, and the Pi's settings page saves through it). Within a minute the Pi clones the repo and applies it.
`Pi-ConfigStatus` shows what it last did.

From then on:
- **The Pi's settings page** commits to the config repo, then starts the sync at once. It needs the internet to save;
  if GitHub can't be reached it says so and changes nothing.
- **`Pi-PushConfig`** stops and points you at the config repo, because the next sync would undo a push. Edit
  `config.toml` in a clone of the config repo and `git push` instead, or use a settings page.
- **`Pi-PushAdvent`** is replaced by committing pictures to `pictures/advent/` (the settings pages do it for you).

### 3. The hosted page (optional)

The same page, run in a small container (the repo's `Dockerfile`; `railway.json` sets it up on Railway). It reads and
commits to the config repo through GitHub's API and only lets in the GitHub accounts you list.

1. **A token for the config repo only.** GitHub > Settings > Developer settings > Fine-grained tokens > Generate:
   *Only select repositories* = your config repo; *Repository permissions > Contents* = **Read and write**. Nothing else.
2. **A sign-in app.** GitHub > Settings > Developer settings > OAuth Apps > New OAuth App:
   *Homepage URL* = the page's address, *Authorization callback URL* = the address + `/auth/callback`.
   Copy the Client ID and generate a Client secret.
3. **Settings on the host** (environment variables):

| Variable | Value |
|---|---|
| `EINK_CONFIG_REPO` | `<you>/<config repo>` |
| `EINK_GITHUB_TOKEN` | the fine-grained token from step 1 |
| `EINK_GITHUB_CLIENT_ID`, `EINK_GITHUB_CLIENT_SECRET` | from step 2 |
| `EINK_ALLOWED_LOGINS` | GitHub logins allowed in, comma separated |
| `EINK_SESSION_SECRET` | a long random string (at least 32 characters) |
| `EINK_PUBLIC_URL` | the page's address, `https://…` (no trailing slash) |

`EINK_HOSTED=1` is set by the Dockerfile. The page refuses to start if any of these is missing. `/healthz` answers
without sign-in for the host's health check.

**How sign-in works.** "Sign in with GitHub" asks GitHub who you are (no permissions requested), checks the login
against `EINK_ALLOWED_LOGINS`, and sets a signed cookie for 30 days. Your GitHub token is used once and dropped.
Removing a login from the list locks it out on its next request. Every change still needs the page's own header, so
another website can't post to it.

**Previews** are drawn by the display's own code, as on the Pi. The Pi's licensed fonts never leave it, so hosted
previews use the repo's bundled fonts: same layout, slightly different letter shapes.

## Two saves at once

Each save names the commit it started from. If the repo moved since the page loaded (you saved on your phone, then on
the laptop), the second save is refused with "changed somewhere else, reload" instead of overwriting the first.

## Turning it off

Remove `CONFIG_REPO` from `~/.config/eink/pi.env` on the Pi (or run `pi_autodeploy_install.sh uninstall` and
re-install without `PI_CONFIG_REPO`) and delete `<app>/.config-sync`. The Pi keeps the last settings it applied, and
`Pi-PushConfig` and the Pi's page work as before.
