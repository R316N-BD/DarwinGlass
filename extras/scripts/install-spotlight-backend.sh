#!/usr/bin/env bash
set -euo pipefail
# Install and enable Tracker for Spotlight content search
echo "Installing Tracker3 search backend..."
if command -v apt &>/dev/null; then
    sudo apt install -y tracker3 tracker3-miners
elif command -v dnf &>/dev/null; then
    sudo dnf install -y tracker3 tracker3-miners
elif command -v pacman &>/dev/null; then
    sudo pacman -S --needed --noconfirm tracker3 tracker3-miners
else
    echo "Unsupported distro. Install tracker3 manually."
    exit 1
fi
# Enable indexing
gsettings set org.freedesktop.Tracker3.Miner.Files enable-monitors true
gsettings set org.freedesktop.Tracker3.Miner.Files index-on-battery true
# Start miners
systemctl --user daemon-reload
systemctl --user enable --now tracker-miner-fs-3.service tracker-miner-fs-control-3.service 2>/dev/null || true
echo "Tracker3 enabled. Spotlight will index files, apps, and settings."
