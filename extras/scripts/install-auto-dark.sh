#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.local/share/darwin-glass/scripts"
mkdir -p "$DEST"
cp "$SCRIPT_DIR/darwin-glass-auto-dark.py" "$DEST/"
mkdir -p "$HOME/.config/systemd/user"
cp "$SCRIPT_DIR/../systemd/user/"darwin-glass-auto-dark.{service,timer} "$HOME/.config/systemd/user/"
systemctl --user daemon-reload
systemctl --user enable --now darwin-glass-auto-dark.timer
echo "Auto-dark enabled. Edit times with: systemctl --user edit darwin-glass-auto-dark.service"
