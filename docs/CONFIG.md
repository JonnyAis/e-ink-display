# Your settings vs. the shared code

This repo is shared, so it holds **code and neutral defaults only**. Anything that is about *your* display
(which team you follow, your bus stops, the name on the greeting, your Pi's address) lives outside it.

| What | Where | Committed? |
|---|---|---|
| Code, pages, tests, docs | this repo | yes |
| Neutral defaults (example team, empty stop list) | `config.example.toml` | yes |
| Your team, bus stops, greetings (names) | `config.toml` (repo root) or `~/.config/eink/config.toml` | **no** (git-ignored) |
| API keys (`OBA_KEY`) | `.env` on the device | **no** (git-ignored) |
| Pi host / user | `pi.env` in the repo root or `~/.config/eink/pi.env` (`PI_HOST=...`, `PI_USER=...`), one per PC | **no** (git-ignored) |
| Logos, reference photos, one-off pages for your house | a private folder or private repo of your own | **no** |

## Set up
```bash
cp config.example.toml config.toml   # then edit it
```
Only put the keys you want to change; anything missing falls back to `config.example.toml`.
To keep the file somewhere else (for example a private repo), point at it: `EINK_CONFIG=/path/to/config.toml`.

On the Pi, copy your `config.toml` next to the app (or to `~/.config/eink/config.toml`). It is not deployed by git.
To change settings from anywhere, without your PC, keep them in a private config repo the Pi pulls: see
[HOSTED_SETTINGS.md](HOSTED_SETTINGS.md).

## In code
```python
from app import config
config.get("team.abbr")
config.get("bus.stops", [])
```
Pages read config only for *what* to show; previews and tests use fixed demo data so they look the same on every
machine. `tests/conftest.py` forces the example config during tests.

## The guard
`tools/check_personal.py` reads the values in *your* `config.toml` and `.env` and fails if any of them appear in
files git would publish. The list of what to look for never enters the repo.
- `python -m pytest` runs it over every tracked file (skipped on machines with no personal config).
- The pre-commit hook runs it over staged changes. Enable once per clone: `git config core.hooksPath .githooks`.
- GitHub Actions runs it on every pull request, using an encrypted copy of your values (the `PERSONAL_TERMS` secret).
  This covers commits made where no `config.toml` exists, such as cloud sessions. Refresh it with `Pi-SyncPrivacyTerms`.

To protect words that aren't settings (your neighbourhood, street, family names), list them in `config.toml`:
```toml
[privacy]
extra_terms = ["word one", "word two"]
```
Matching ignores case and needs at least 4 characters.

Values that are also in `config.example.toml` are ignored, so following the example team is fine.

Git history is not rewritten by any of this: anything committed before stays in history.

## Advent calendar
A door-grid advent calendar joins the rotation by itself from December 1 to 25 and drops out after Christmas Day.
It is on unless you turn it off:
```toml
[advent]
enabled = false        # never show it
show_secs = 15         # how long it stays up
```

### Your own doors
Replace any door with your own picture and caption: a logo, a flag, a photo. Logos and photos are private, so they
never go in the repo: put the files in `assets/advent/` in the project root (git-ignored, and deploys never touch
`assets/` on the Pi), then list them in `config.toml`:
```toml
[advent.doors]
4 = { caption = "Our team", image = "assets/advent/team.png" }     # PNG or JPG; transparent PNGs work best
5 = { caption = "Scotland", picture = "flag_scotland" }            # or a built-in picture
6 = { caption = "Snow day" }                                       # keep the picture, change the caption
```
Doors you leave out keep their built-in picture. Images become black-and-white silhouettes (anything that isn't
near-white turns black), trimmed and centred; simple, bold logos read best. Long captions wrap onto two lines.
A missing or broken image falls back to the built-in door, so the page never shows a blank.

Built-in pictures: `star`, `tree`, `snowflake`, `bell`, `gift`, `snowman`, `cane`, `ornament`, `candle`, `mitten`,
`heart`, `moon`, `stocking`, `gingerbread`, `mug`, `hat`, `sled`, `bulb`, `cookie`, `globe`, `wreath`, `holly`,
`flag_england`, `flag_scotland`.

On the Pi: `Pi-PushAdvent` copies `assets\advent` over, and `Pi-PushConfig` sends the `config.toml` change.
Preview on your PC with `python -m app.preview_advent` (it shows demo logos, not yours).

## Christmas mode
```toml
[christmas]
enabled = true
```
On December 24 and 25 only (the Pi's date): a snow globe with the time replaces the bus screen, a Santa tracker joins
the rotation, and the team and scores pages take a break; the advent calendar and greetings keep going. On the 26th
the bus screen comes back by itself, so there is nothing to undo. The settings page has the same switch (Greetings).

The tracker follows the midnight wave that NORAD's Santa tracker follows: Santa takes off when it is midnight at the
date line (10:00 UTC on Christmas Eve), visits each time zone around its own midnight heading west, and reaches you at
your midnight. It shows where he is, the next stop, an estimated gift count and how long until he reaches your house.
Preview: `python -m app.preview_christmas`.

## Greetings
Short full-screen "hello, <name>" moments over the bus screen. Off unless you list them; one block each:
```toml
[[greetings]]
name = "Alex"          # empty -> a plain "hello"
style = "spooky"       # "spooky" (one frame), "slow_build" (the name builds letter by letter), "ballpark" or "christmas"
every_secs = 60        # how often
show_secs = 2          # how long it stays up; must be less than every_secs
```
For `slow_build`, give it about 10 seconds (`show_secs = 10`): roughly two thirds builds the name, the rest holds it.
For `ballpark` (a home run that bursts into fireworks, then the name with fireworks and baseballs), give it about
8 seconds: the hit and the bursts take a bit under half, the rest holds the name.
`christmas` is a snowy-night slow build: the name builds letter by letter while snow falls and a string of lights
switches on bulb by bulb, then the trees' stars shine. Give it about 10 seconds, like `slow_build`.
Four more Christmas styles go with it, so each child can have their own: `reindeer` (a reindeer leaps across the
sky, then its nose shines), `snowflake` (big flakes drift down), `stocking` (a candy cane and a present pop out of a
stocking) and `ornament` (baubles swing, then sparkle). Each builds the name under "Merry Christmas"; about 10 seconds.
Entries with an unknown style or a `show_secs` that isn't shorter than `every_secs` are logged and skipped.
The older single setting `[greeting] name = "..."` still works and means one spooky greeting every 60 s for 2 s.
The names are personal values, so after adding one, refresh the CI copy with `Pi-SyncPrivacyTerms`, and copy your
`config.toml` to the Pi (`Pi-PushConfig`): git deploys don't carry it.
