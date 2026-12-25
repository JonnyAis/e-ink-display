#!/usr/bin/env bash
# Runs ON THE PI from eink-config-sync.timer (every minute), and right after a save on the Pi's own settings page.
# Off unless CONFIG_REPO is set. See docs/HOSTED_SETTINGS.md.
#
# Your settings live in a private "config repo": config.toml and pictures/advent/*.png. When its main branch moves,
# this copies the pictures into assets/advent/, installs config.toml with tools/pi_deploy.sh config (checks the app
# loads, backs up, restarts, watches, puts the old settings back if the display doesn't come up), and reports the
# result as status.json on the config repo's `status` branch so the settings pages can show it.
# A commit that was rejected is not tried again until main moves.
#
# Environment (or CONFIG_* lines in ~/.config/eink/pi.env on the Pi):
#   CONFIG_REPO    git URL of the config repo, e.g. git@github.com:<you>/<repo>.git   (required)
#   CONFIG_BRANCH  default main
#   CONFIG_KEY     the Pi's deploy key for that repo, default ~/.ssh/eink_config (needs write access, for status)
#   APP_DIR        default ~/transit-display
#   DEPLOY         default $APP_DIR/tools/pi_deploy.sh
# State lives in $APP_DIR/.config-sync/: repo (the clone), applied, failed, status.json, last-run.log.
set -euo pipefail

ENV_FILE="${EINK_PI_ENV:-$HOME/.config/eink/pi.env}"
if [ -f "$ENV_FILE" ]; then
    while IFS='=' read -r k v; do
        k="${k//[[:space:]]/}"; v="${v%$'\r'}"; v="${v#"${v%%[![:space:]]*}"}"; v="${v%"${v##*[![:space:]]}"}"
        case "$k" in
            CONFIG_REPO|CONFIG_BRANCH|CONFIG_KEY) if [ -z "${!k:-}" ]; then export "$k=$v"; fi ;;
        esac
    done < "$ENV_FILE"
fi

APP_DIR="${APP_DIR:-$HOME/transit-display}"
BRANCH="${CONFIG_BRANCH:-main}"
KEY="${CONFIG_KEY:-$HOME/.ssh/eink_config}"
DEPLOY="${DEPLOY:-$APP_DIR/tools/pi_deploy.sh}"
STATE="$APP_DIR/.config-sync"
CLONE="$STATE/repo"
log() { printf '[config-sync] %s\n' "$*"; }

[ -n "${CONFIG_REPO:-}" ] || { log "no CONFIG_REPO set; settings come from Pi-PushConfig / the Pi's page"; exit 0; }
mkdir -p "$STATE"
exec 9>"$STATE/lock"
flock -w 300 9 || { log "another sync is still running"; exit 0; }
if [ -f "$KEY" ]; then
    export GIT_SSH_COMMAND="ssh -i $KEY -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
fi
export GIT_AUTHOR_NAME="E-ink display" GIT_AUTHOR_EMAIL="eink-display@users.noreply.github.com"
export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME" GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"

if [ ! -d "$CLONE/.git" ]; then
    log "cloning the config repo"
    rm -rf "$CLONE"
    git clone --quiet --no-checkout "$CONFIG_REPO" "$CLONE" || { log "could not clone $CONFIG_REPO (deploy key added?)"; exit 1; }
elif [ "$(git -C "$CLONE" remote get-url origin)" != "$CONFIG_REPO" ]; then
    git -C "$CLONE" remote set-url origin "$CONFIG_REPO"
fi
git -C "$CLONE" fetch --quiet --force origin "+refs/heads/$BRANCH:refs/remotes/origin/$BRANCH" 2>/dev/null || {
    log "can't reach the config repo right now; the display keeps its current settings"; exit 0; }

want="$(git -C "$CLONE" rev-parse "refs/remotes/origin/$BRANCH")"
have="$(cat "$STATE/applied" 2>/dev/null || true)"
failed="$(cat "$STATE/failed" 2>/dev/null || true)"
[ "$want" = "$have" ] && exit 0
[ "$want" = "$failed" ] && exit 0

report() {   # report <ok|failed> <message>: remember the result and publish status.json on the status branch
    local result="$1" message="$2" blob tree commit
    WANT="$want" RESULT="$result" MESSAGE="$message" python3 -c '
import json, os, time
print(json.dumps({"commit": os.environ["WANT"], "result": os.environ["RESULT"], "log": os.environ["MESSAGE"][-3000:],
                  "time": time.strftime("%Y-%m-%dT%H:%M:%S%z")}, indent=1))' > "$STATE/status.json"
    if [ "$result" = ok ]; then echo "$want" > "$STATE/applied"; rm -f "$STATE/failed"
    else echo "$want" > "$STATE/failed"; fi
    blob="$(git -C "$CLONE" hash-object -w "$STATE/status.json")"
    tree="$(printf '100644 blob %s\tstatus.json\n' "$blob" | git -C "$CLONE" mktree)"
    commit="$(git -C "$CLONE" commit-tree "$tree" -m "Display: $result with ${want:0:7}")"
    git -C "$CLONE" push --quiet --force origin "$commit:refs/heads/status" 2>/dev/null \
        || log "could not publish the status (is the deploy key allowed to write?)"
}

log "applying ${want:0:7} ($(git -C "$CLONE" log -1 --format=%s "$want"))"
git -C "$CLONE" checkout --quiet --force --detach "$want"
if [ ! -f "$CLONE/config.toml" ]; then
    report failed "The config repo has no config.toml at ${want:0:7}."; log "no config.toml; nothing changed"; exit 1
fi
if [ -d "$CLONE/pictures/advent" ]; then     # new pictures are harmless until config.toml points at them
    mkdir -p "$APP_DIR/assets/advent"
    find "$CLONE/pictures/advent" -maxdepth 1 -name '*.png' -type f -exec cp -p {} "$APP_DIR/assets/advent/" \;
fi

if cmp -s "$CLONE/config.toml" "$APP_DIR/config.toml"; then
    report ok "Settings unchanged; pictures up to date."
    log "settings already in place"
elif out="$(APP_DIR="$APP_DIR" bash "$DEPLOY" config "$CLONE/config.toml" 2>&1)"; then
    printf '%s\n' "$out" > "$STATE/last-run.log"
    report ok "$out"
    log "live: ${want:0:7}"
else
    printf '%s\n' "$out" > "$STATE/last-run.log"
    report failed "$out"
    log "the display couldn't use ${want:0:7}; it kept its previous settings (see $STATE/last-run.log)"
    exit 1
fi
