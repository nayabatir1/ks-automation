#!/bin/bash
# One-time setup. Run from the project folder as your normal user (not sudo):  ./install.sh
# Installs packages, creates the venv, installs + starts the systemd user timer, enables NTP.
# The units are user units (~/.config/systemd/user); sudo is only asked for apt, linger and NTP.
set -euo pipefail
[ "$(id -u)" != 0 ] || { echo "run as your normal user, not root: ./install.sh"; exit 1; }
DIR="$(cd "$(dirname "$0")" && pwd)"
UNITS="$HOME/.config/systemd/user"

echo "== packages"
sudo apt-get install -y adb tesseract-ocr python3-venv unzip

echo "== python venv"
[ -x "$DIR/.venv/bin/python" ] || python3 -m venv "$DIR/.venv"
"$DIR/.venv/bin/pip" install -q -r "$DIR/requirements.txt"

echo "== old units (if any): system-wide ones, and the user timer's old name android-cron"
for f in android-cron.timer android-cron.service adb-server.service; do
  if [ -e "/etc/systemd/system/$f" ]; then
    sudo systemctl disable --now "$f" || true
    sudo rm -f "/etc/systemd/system/$f"
  fi
done
sudo systemctl daemon-reload
for f in android-cron.timer android-cron.service; do
  if [ -e "$UNITS/$f" ]; then
    systemctl --user disable --now "$f" || true
    rm -f "$UNITS/$f"
  fi
done

echo "== systemd user units"
mkdir -p "$UNITS"
for f in adb-server.service ks-automation.service ks-automation.timer ks-telegram.service; do
  sed -e "s|__DIR__|$DIR|g" "$DIR/systemd/$f" > "$UNITS/$f"
done
adb kill-server 2>/dev/null || true   # the service takes over the adb server
sudo loginctl enable-linger "$USER"   # user units run without a login and start at boot
systemctl --user daemon-reload
systemctl --user enable --now adb-server.service ks-automation.timer
if grep -q "^TELEGRAM_TOKEN=" "$DIR/.env" 2>/dev/null; then systemctl --user enable --now ks-telegram.service; fi

echo "== time sync"
sudo timedatectl set-ntp true

echo; systemctl --user list-timers ks-automation.timer --no-pager
echo; echo "done. logs: $DIR/logs/runner.log   status: $DIR/.venv/bin/python run.py --list"
