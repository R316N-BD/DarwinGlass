#!/usr/bin/env python3
"""Suggest optimal fractional scaling for GNOME."""
import subprocess
import sys

def get_primary_mode():
    try:
        out = subprocess.run(["gnome-randr", "query"], capture_output=True, text=True, check=True).stdout
    except (FileNotFoundError, subprocess.CalledProcessError):
        return None, None
    lines = out.splitlines()
    current = None
    for line in lines:
        if "current" in line and "x" in line:
            # Parse "1920x1080@60.0" from "  1920x1080@60.0  current*"
            parts = line.strip().split()
            for part in parts:
                if "x" in part and "@" in part:
                    res = part.split("@")[0]
                    w, h = map(int, res.split("x"))
                    return w, h
    return None, None

def suggest_scale(width, height):
    if not width:
        return None, "Could not detect display. Use gnome-randr or xrandr manually."
    ppi = width / 15.6  # rough 15.6" laptop baseline; refine with edid if available
    if width >= 3840:
        return 200, "4K/UHD display: 200% scaling recommended"
    elif width >= 2560:
        return 150, "QHD display: 150% fractional scaling recommended"
    elif width >= 1920:
        if height >= 1440:  # 16:10 or 3:2
            return 125, "FHD+ display: 125% fractional scaling recommended"
        return 100, "FHD display: 100% (native) or 125% for readability"
    return 100, "Small display: 100%"

def main():
    w, h = get_primary_mode()
    scale, msg = suggest_scale(w, h)
    print(f"Detected: {w}x{h}" if w else msg)
    if scale:
        print(f"Suggested scale: {scale}%")
        print(f"Run: gsettings set org.gnome.mutter experimental-features \"['scale-monitor-framebuffer']\"")
        print("Then: Settings → Displays → Scale")
    return 0

if __name__ == "__main__":
    sys.exit(main())
