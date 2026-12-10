#!/usr/bin/env python3
"""Toggle between Darwin Glass light/dark presets based on time of day."""
import argparse
import datetime
import subprocess
import sys

def run(*args):
    try:
        return subprocess.run(args, check=True, text=True, capture_output=True).stdout.strip()
    except (FileNotFoundError, subprocess.CalledProcessError):
        return None

def current_scheme():
    return run("gsettings", "get", "org.gnome.desktop.interface", "color-scheme") or "prefer-dark"

def is_dark_time(sunset, sunrise):
    """True if current time is in dark period (after sunset or before sunrise)."""
    now = datetime.datetime.now().time()
    if sunrise < sunset:  # normal case: sunrise 6am, sunset 8pm
        return now >= sunset or now < sunrise
    else:  # overnight case: sunset 8pm, sunrise 6am next day
        return now >= sunset or now < sunrise

def apply_mode(dark):
    scheme = "prefer-dark" if dark else "prefer-light"
    if current_scheme() == scheme:
        return
    subprocess.run(["gsettings", "set", "org.gnome.desktop.interface", "color-scheme", scheme], check=True)
    # Darwin Glass theme names follow the pattern: Dark/Light suffix
    try:
        gtk = run("gsettings", "get", "org.gnome.desktop.interface", "gtk-theme")
        if "Darwin-Glass" in gtk:
            new_gtk = gtk.replace("Dark", "Light") if not dark else gtk.replace("Light", "Dark")
            subprocess.run(["gsettings", "set", "org.gnome.desktop.interface", "gtk-theme", new_gtk], check=True)
    except subprocess.CalledProcessError:
        pass

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sunset", default="20:00", help="HH:MM for dark mode")
    parser.add_argument("--sunrise", default="06:00", help="HH:MM for light mode")
    parser.add_argument("--check-now", action="store_true", help="apply once and exit")
    args = parser.parse_args()

    sunset = datetime.datetime.strptime(args.sunset, "%H:%M").time()
    sunrise = datetime.datetime.strptime(args.sunrise, "%H:%M").time()
    dark = is_dark_time(sunset, sunrise)
    apply_mode(dark)
    if args.check_now:
        print(f"Applied {'dark' if dark else 'light'} mode.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
