# Display settings (private)

This private repo is where the e-ink display's settings live. Keep it private: it holds your bus stops, names and
pictures. Secrets (API keys) never go here; they stay in `.env` on the Pi.

| File | What it is |
|---|---|
| `config.toml` | Your settings, the same file described in the display repo's `docs/CONFIG.md` |
| `pictures/advent/*.png` | Your own advent door pictures; `config.toml` points at them as `assets/advent/<name>.png` |
| `.github/workflows/check.yml` | Checks every change with the display's own code before the Pi sees it |

Change settings on the settings page (hosted or on the Pi), or edit `config.toml` here and push. The Pi checks this
repo every minute, applies the newest commit with a health check, and puts the old settings back if the display
doesn't come up. It reports what happened as `status.json` on the `status` branch.

Every save is a commit, so the history is your undo: revert a commit to go back.
