#!/bin/bash
# Wi-Fi watchdog for the display Pi. Runs every minute from eink-wifi-watchdog.timer.
# If the Pi has been offline (no gateway ping, or no DNS) for 5 checks in a row, bounce the Wi-Fi.
# Why: on 2026-12-16 the Pi lost Wi-Fi at 2:37 AM and stayed offline until someone power-cycled it.
set -u
STATE=/run/eink-wifi-watchdog.fails
LIMIT=5
IFACE=wlan0

online() {
    local gw
    gw=$(ip route show default dev "$IFACE" 2>/dev/null | awk '/default/ {print $3; exit}')
    [ -n "$gw" ] || return 1
    ping -c1 -W3 "$gw" >/dev/null 2>&1 || return 1
    getent hosts api.pugetsound.onebusaway.org >/dev/null 2>&1 || return 1
}

if online; then
    rm -f "$STATE"
    exit 0
fi

fails=$(( $(cat "$STATE" 2>/dev/null || echo 0) + 1 ))
echo "$fails" > "$STATE"
logger -t eink-wifi-watchdog "offline check $fails/$LIMIT"

if [ "$fails" -ge "$LIMIT" ]; then
    logger -t eink-wifi-watchdog "offline for $LIMIT checks; restarting Wi-Fi"
    nmcli radio wifi off; sleep 5; nmcli radio wifi on
    sleep 20
    online || systemctl restart NetworkManager
    rm -f "$STATE"
fi
