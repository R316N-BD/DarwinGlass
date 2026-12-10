#!/usr/bin/env python3
"""Install, remove, or show the Darwin Glass boot splash (a Plymouth theme).

The splash shows the picture in assets/darwin-glass-splash.png while the
computer boots, then fades it in. Installing changes the system boot theme,
so it runs with sudo, like darwin-greeter.py:

    sudo python3 darwin-splash.py install
    sudo python3 darwin-splash.py remove
    python3 darwin-splash.py status
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

PROJECT = Path(__file__).resolve().parent
PICTURE = PROJECT / "assets" / "darwin-glass-splash.png"
THEME = "darwin-glass-splash"
THEMES = Path("/usr/share/plymouth/themes")
STATE = Path("/usr/local/share/darwin-glass/splash-previous.json")

PLYMOUTH_FILE = """[Plymouth Theme]
Name=Darwin Glass Splash
Description=Darwin Glass boot splash
ModuleName=script

[script]
ImageDir={directory}
ScriptFile={directory}/{theme}.script
"""

# Plymouth script: a dark background, the picture scaled to the screen height,
# and a fade-in. Plymouth draws the picture while the system boots.
SCRIPT = """Window.SetBackgroundTopColor(0.02, 0.02, 0.03);
Window.SetBackgroundBottomColor(0.02, 0.02, 0.03);

logo.image = Image("darwin-glass-splash.png");
logo.ratio = logo.image.GetWidth() / logo.image.GetHeight();
logo.width = Window.GetHeight() * logo.ratio;
logo.image = logo.image.Scale(logo.width, Window.GetHeight());
logo.sprite = Sprite(logo.image);
logo.sprite.SetX(Window.GetX() + (Window.GetWidth() - logo.width) / 2);
logo.sprite.SetY(Window.GetY());
logo.opacity = 0;
logo.sprite.SetOpacity(0);

fun refresh_callback () {
    if (logo.opacity < 1)
        logo.opacity += 0.02;
    logo.sprite.SetOpacity(logo.opacity);
}
Plymouth.SetRefreshFunction(refresh_callback);
"""


def run(*args, capture=False):
    result = subprocess.run(args, check=True, text=True, capture_output=capture)
    return result.stdout.strip() if capture else None


def write_theme(directory):
    """Write the theme files into directory, which must already exist."""
    if not PICTURE.is_file():
        raise RuntimeError(f"The splash picture is missing: {PICTURE}")
    shutil.copy2(PICTURE, directory / "darwin-glass-splash.png")
    (directory / f"{THEME}.plymouth").write_text(
        PLYMOUTH_FILE.format(directory=directory, theme=THEME))
    (directory / f"{THEME}.script").write_text(SCRIPT)


def current_theme():
    return run("plymouth-set-default-theme", capture=True)


def install():
    if os.geteuid() != 0:
        raise RuntimeError("Run install with sudo: sudo python3 darwin-splash.py install")
    if STATE.exists():
        raise RuntimeError(f"The splash is already installed. Run remove first: {STATE}")
    previous = current_theme()
    destination = THEMES / THEME
    if destination.exists():
        raise RuntimeError(f"A theme named {THEME} already exists at {destination}.")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"previous": previous}))
    destination.mkdir(parents=True)
    try:
        write_theme(destination)
        # -R rebuilds the boot image so the new splash is used on the next boot.
        run("plymouth-set-default-theme", "-R", THEME)
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        run("plymouth-set-default-theme", "-R", previous)
        STATE.unlink(missing_ok=True)
        raise
    print(f"Installed the boot splash. The previous theme was '{previous}'. Reboot to see it.")


def remove():
    if os.geteuid() != 0:
        raise RuntimeError("Run remove with sudo: sudo python3 darwin-splash.py remove")
    if not STATE.exists():
        raise RuntimeError("No Darwin Glass boot splash is recorded as installed.")
    previous = json.loads(STATE.read_text())["previous"]
    run("plymouth-set-default-theme", "-R", previous)
    shutil.rmtree(THEMES / THEME, ignore_errors=True)
    STATE.unlink()
    print(f"Restored the boot theme '{previous}'. Reboot to see it.")


def status():
    installed = (THEMES / THEME).is_dir()
    print(f"Default boot theme: {current_theme()}")
    print(f"Darwin Glass splash files present: {'yes' if installed else 'no'}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("install", "remove", "status"):
        commands.add_parser(name)
    args = parser.parse_args(argv)
    try:
        if args.command == "install":
            install()
        elif args.command == "remove":
            remove()
        else:
            return status()
    except (RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Darwin Glass splash: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
