#!/usr/bin/env bash
# Rebuild kit: copy the doorbell's folder from the Pi to the laptop.
#
#   bash backup_pi.sh [pi@pablo98pi.local] [destination folder]
#
# No sudo needed. Saves ~/porchlight (code, models, cues, house rules, recordings,
# visit log, exact package list) plus notes on the Pi's system setup, and leaves
# out the virtual environment and secrets.env (API keys stay on the Pi; re-enter
# them by hand after a restore). Restore steps: RESTORE.md.
set -euo pipefail
HOST="${1:-pi@pablo98pi.local}"
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="${2:-$HERE/../../../../Final Project/backups}"   # Labs/Final Project/backups (outside git)
mkdir -p "$DEST"
OUT="$DEST/porchlight-kit-$(date +%Y%m%d-%H%M).tar.gz"

# notes the rebuild needs, written next to the code on the Pi
ssh "$HOST" 'cd ~/porchlight && {
  echo "# Porchlight system notes, $(date -Is)"
  echo "## OS";            grep PRETTY_NAME /etc/os-release; uname -r; hostname
  echo "## Python";        .venv/bin/python --version
  echo "## Screen service"; systemctl cat porchlight-screen 2>/dev/null
  echo "## Wi-Fi power save (must be off: it caused the Pi to drop off Wi-Fi)"
  nmcli -t -f NAME,TYPE connection show --active | grep 802-11-wireless | cut -d: -f1 | while read -r c; do
    echo "$c: powersave=$(nmcli -g 802-11-wireless.powersave connection show "$c") (2 = off)"; done
  /usr/sbin/iw dev wlan0 get power_save 2>&1
  echo "## I2C devices";   /usr/sbin/i2cdetect -y 1 2>/dev/null | tail -8
  echo "## Audio";         aplay -l 2>/dev/null | grep card; arecord -l 2>/dev/null | grep card
} > system-notes.txt 2>&1; .venv/bin/pip freeze > requirements-pi.lock'

ssh "$HOST" 'cd ~ && tar czf - --exclude=porchlight/.venv --exclude=porchlight/secrets.env \
  --exclude="*/__pycache__" porchlight' > "$OUT"

if tar tzf "$OUT" | grep -q "secrets.env"; then
  echo "ERROR: the keys file got into the backup; deleting it" >&2; rm -f "$OUT"; exit 1
fi
echo "rebuild kit: $OUT ($(du -h "$OUT" | cut -f1), $(tar tzf "$OUT" | wc -l) files)"
