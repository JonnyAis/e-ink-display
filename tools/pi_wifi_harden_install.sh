#!/bin/bash
# One-time setup on the display Pi (run with sudo): turn off Wi-Fi power saving and install the Wi-Fi watchdog.
# Safe to run again. Undo: sudo rm /etc/NetworkManager/conf.d/eink-wifi-powersave.conf \
#   /etc/systemd/system/eink-wifi-watchdog.{service,timer} /usr/local/bin/eink-wifi-watchdog && sudo systemctl daemon-reload
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

# 1) Wi-Fi power saving off (2 = disable) for every Wi-Fi connection, now and after reboots.
cat > /etc/NetworkManager/conf.d/eink-wifi-powersave.conf <<'CONF'
[connection]
wifi.powersave = 2
CONF
iw dev wlan0 set power_save off || true

# 2) Watchdog: a check every minute; the Wi-Fi is restarted after 5 offline minutes.
install -m 755 "$HERE/pi_wifi_watchdog.sh" /usr/local/bin/eink-wifi-watchdog
cat > /etc/systemd/system/eink-wifi-watchdog.service <<'UNIT'
[Unit]
Description=Restart Wi-Fi if the display Pi has been offline for 5 minutes

[Service]
Type=oneshot
ExecStart=/usr/local/bin/eink-wifi-watchdog
UNIT
cat > /etc/systemd/system/eink-wifi-watchdog.timer <<'UNIT'
[Unit]
Description=Check the display Pi's network every minute

[Timer]
OnBootSec=3min
OnUnitActiveSec=1min

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now eink-wifi-watchdog.timer
echo "Wi-Fi power saving off; watchdog timer enabled."
