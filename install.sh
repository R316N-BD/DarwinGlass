#!/usr/bin/env bash
# One-step launcher for Darwin Glass on Ubuntu/GNOME.
#
# Usage:
#   ./install.sh                       open the interactive setup menu (default)
#   ./install.sh install --spotlight --widgets both
#   ./install.sh install --spotlight --widgets both --control-center
#   ./install.sh status
#   ./install.sh remove
#
# Everything after the first word is passed to darwin-glass.py unchanged.
set -euo pipefail

cd "$(dirname "$0")"

die() { printf 'Darwin Glass: %s\n' "$1" >&2; exit 1; }

# 1. Run as your normal user. darwin-glass.py refuses root, and sudo is only
#    used below for apt packages.
[ "$(id -u)" -ne 0 ] || die "Run this as your normal user, not with sudo."

# 2. Must be a GNOME session with a D-Bus session bus (a logged-in desktop).
case ":${XDG_CURRENT_DESKTOP:-}:" in
    *:GNOME:*) ;;
    *) die "The active desktop must be GNOME. Run this from a terminal in your GNOME session." ;;
esac
[ -n "${DBUS_SESSION_BUS_ADDRESS:-}" ] || die "No D-Bus session. Run this from a terminal inside your desktop session."

# 3. GNOME Shell version must be one the pinned Golden Gate extension supports.
command -v gnome-shell >/dev/null 2>&1 || die "gnome-shell not found."
shell_version="$(gnome-shell --version | sed -n 's/.*GNOME Shell[[:space:]]\+\([0-9]\+\).*/\1/p')"
case "$shell_version" in
    48|49|50|51) ;;
    *) die "GNOME Shell $shell_version is not supported (need 48 to 51)." ;;
esac

# 4. Install any missing system packages. dpkg -s checks each one.
packages=(git dconf-cli libglib2.0-bin libglib2.0-dev-bin gtk-update-icon-cache xz-utils python3)
missing=()
for pkg in "${packages[@]}"; do
    dpkg -s "$pkg" >/dev/null 2>&1 || missing+=("$pkg")
done
if [ "${#missing[@]}" -gt 0 ]; then
    echo "Installing missing packages: ${missing[*]}"
    sudo apt-get update
    sudo apt-get install -y "${missing[@]}"
fi

# 5. Hand off to the installer. Default to the setup menu when no action is given.
# A leading flag such as --replace-old is an install option, so ./install.sh --replace-old installs.
if [ "$#" -gt 0 ] && [ "${1#-}" != "$1" ]; then
    action=install
else
    action="${1:-setup}"
    [ "$#" -gt 0 ] && shift
fi

if [ "$action" = "update" ]; then
    # Pull first. If the pull fails, nothing is removed. The exec replaces this
    # shell, so bash never reads on from the rewritten script.
    git -C "$(dirname "$0")" pull --ff-only && exec bash "$0" apply-update "$@"
    die "git pull failed. Nothing was removed; fix the pull and run update again."
fi

if [ "$action" = "apply-update" ]; then
    # Reuse the options of the last install (from the guide or the setup window), so an
    # update keeps your choices such as --edge-glow and your fonts. With no saved options,
    # use the same preset as the guide's desktop step. Read them before removing: remove
    # deletes the folder they are saved in.
    saved="${XDG_DATA_HOME:-$HOME/.local/share}/darwin-glass/install-options.json"
    if [ -f "$saved" ]; then
        mapfile -t options < <(python3 -c 'import json,sys; print("\n".join(json.load(open(sys.argv[1]))))' "$saved")
    else
        options=(--full --widgets both --solid --edge-glow)
    fi
    # Remove also puts back the original boot splash, so remember whether the Darwin
    # Glass splash was installed and set it up again after the new install.
    splash=false
    if python3 system/darwin-splash.py status 2>/dev/null | grep -q "^Darwin Glass splash installed: yes"; then
        splash=true
    fi
    # Remove the old version only if one is installed, then install the new one.
    removed=false
    if python3 darwin-glass.py status 2>/dev/null | grep -q "^Darwin Glass state:"; then
        echo "Removing the current installation..."
        if ! python3 darwin-glass.py remove; then
            die "Removing the current installation failed. Nothing new was installed; fix the error above and run update again."
        fi
        removed=true
    fi
    # --replace-old moves leftover Darwin Glass folders aside, so a reinstall is not blocked by them.
    if ! python3 darwin-glass.py install "${options[@]}" --replace-old "$@"; then
        if [ "$removed" = true ]; then
            echo "The previous installation was removed, but the new one did not finish." >&2
            echo "Fix the error above, then run ./install.sh install to set Darwin Glass up again." >&2
        fi
        exit 1
    fi
    if [ "$splash" = true ]; then
        echo "Setting up the boot splash again..."
        sudo python3 system/darwin-splash.py install \
            || echo "The boot splash was not set up again. Run: sudo python3 system/darwin-splash.py install" >&2
    fi
    exit 0
fi

if [ "$action" = "full" ]; then
    # Everything the project offers, with no questions. Only the login-screen step
    # is opt-in, because it changes the login screen for the whole computer.
    login=false
    for arg in "$@"; do
        [ "$arg" = "--with-login-screen" ] && login=true
    done
    python3 darwin-glass.py install --expanded --spotlight --widgets both --solid
    if [ "$login" = true ]; then
        sudo python3 system/darwin-greeter.py install
    fi
    exit 0
fi

exec python3 darwin-glass.py "$action" "$@"
