#!/usr/bin/env bash
set -euo pipefail
# Bind Mission Control (window spread) to Super+Down (like macOS)
gsettings set org.gnome.shell.keybindings toggle-overview "['<Super>Down']"
# Also bind to F3 (macOS Mission Control key)
gsettings set org.gnome.shell.keybindings toggle-overview "['<Super>Down', 'F3']"
# Expose all windows with Ctrl+Up (macOS default is F3, but Ctrl+Up avoids conflict)
gsettings set org.gnome.desktop.wm.keybindings switch-applications "['<Super>Tab']"
gsettings set org.gnome.desktop.wm.keybindings switch-windows "['<Alt>Tab']"
echo "Mission Control bound to Super+Down or F3."
