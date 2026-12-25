# The settings page

A small web page the Pi serves on your home network, so you can change the display from a phone or laptop instead of
editing `config.toml` over SSH. Open `http://<your Pi's name>.local:8080/` (or its address, port 8080).

| Tab | What you change | `config.toml` keys |
|---|---|---|
| Rotation | Which pages rotate with the bus screen, their order and seconds, the bus time while a favorite plays live | `[rotation]` |
| Bus | The two stop IDs and the column titles | `[bus] stops`, `titles` |
| Sports | The team page's team, the scores page's leagues and favorites | `[team]`, `[rotation] leagues`, `favorites` |
| Greetings | Names, style (spooky, slow build), how often, how long | `[[greetings]]` |
| Advent | On/off, seconds, and what is behind each of the 25 doors: a built-in picture or your own uploaded logo/photo | `[advent]`, `[advent.doors]` (only when the app has the advent page) |

Every change is drawn right away by the display's own page code (team, scores, greetings, advent) with sample data,
so what you see is what the panel will show. The bus screen is shown as an outline: it is drawn by `app/main.py` on
the Pi, which needs the display hardware.

## Saving
**Review** shows the exact lines that change in `config.toml`. **Save to display** first checks the settings (two stop
IDs, the bus screen staying up longer than any page, greetings shorter than their interval, ...). Problems that would
stop the display block the save and link to the tab to fix.

On the Pi the save runs `tools/pi_deploy.sh config`: it checks the app loads with the new settings, backs up the old
ones, restarts the display and watches it for 45 seconds. If the display doesn't come up cleanly, the old settings are
put back and the page says so. The page edits only the keys above; anything else in your file (for example
`[privacy] extra_terms`) is kept. Comments in the file are not kept.

Settings saved here are on the Pi only. If you also keep a copy on your PC (for `Pi-PushConfig`), copy it back, or the
next push overwrites what you saved on the page. A config repo ([HOSTED_SETTINGS.md](HOSTED_SETTINGS.md)) removes
that problem: the page saves to the repo, and the repo is the only copy that counts.

## Your pictures (advent doors)
Uploaded logos and photos are stored as PNGs in `assets/advent/` on the Pi. That folder is git-ignored and deploys
never touch it, so your pictures never go into the shared repo. The display turns them into black-and-white
silhouettes; the picker shows them exactly that way.

## Running it
- **On the Pi:** every deploy installs and restarts `eink-settings.service` (see `settings_page` in
  `tools/pi_deploy.sh`). Nothing to set up. Logs: `journalctl -u eink-settings`.
- **On your PC:** `python -m app.web.server`, then open `http://localhost:8080/`. Saving writes your `config.toml`
  directly (the previous one is kept as `config.toml.bak`).
- **Off:** `[web] enabled = false` in `config.toml`; the next deploy stops the service. `[web] port` changes the port.

## Who can use it
There is no password: anyone on your home Wi-Fi can open it. To keep everyone else out, the server only answers
private-network addresses, only under the Pi's own name or an IP address (so another web site can't reach it through
DNS tricks), and every change needs a header that only the page itself sends (so a web site you visit can't post to
it). It never shows your `.env` or API keys.

## Changing settings away from home
Optional: keep your settings in a private config repo the Pi pulls, and run the same page hosted behind "Sign in
with GitHub". Then this page saves by committing to that repo too, and the Pi applies the change within a minute.
See [HOSTED_SETTINGS.md](HOSTED_SETTINGS.md).
