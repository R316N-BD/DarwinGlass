#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

echo "=== Darwin Glass: Applying all macOS-like extras ==="

# 1. Auto light/dark scheduler
echo "[1/6] Installing auto-dark scheduler..."
bash "$SCRIPT_DIR/install-auto-dark.sh"

# 2. Fractional scaling detection
echo "[2/6] Detecting optimal display scaling..."
python3 "$SCRIPT_DIR/detect-display-scaling.py"

# 3. App transparency CSS
echo "[3/6] Installing app transparency CSS..."
mkdir -p ~/.config/gtk-4.0
cp "$REPO_ROOT/appearance/app-transparency.css" ~/.config/gtk-4.0/gtk.css

# 4. Mission Control keybindings
echo "[4/6] Binding Mission Control (Super+Down/F3)..."
bash "$SCRIPT_DIR/enable-mission-control.sh"

# 5. Spotlight backend (Tracker3)
echo "[5/6] Installing Spotlight search backend..."
bash "$SCRIPT_DIR/install-spotlight-backend.sh"

# 6. Dynamic Island placeholder
echo "[6/6] Dynamic Island-style notch..."
bash "$SCRIPT_DIR/enable-dynamic-island.sh"

echo ""
echo "=== All extras applied! ==="
echo "Log out and back in for all changes to take effect."
echo "To revert: python3 $REPO_ROOT/darwin-glass.py remove"
