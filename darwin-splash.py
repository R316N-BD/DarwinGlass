#!/usr/bin/env python3
"""Install, remove, or show the Darwin Glass boot splash (a Plymouth theme).

The splash shows the picture in assets/darwin-glass-splash.png while the
computer boots, then fades it in. Installing changes the system boot theme,
so it runs with sudo, like darwin-greeter.py:

    sudo python3 darwin-splash.py install
    sudo python3 darwin-splash.py remove
    python3 darwin-splash.py status

Everything the install changes is backed up first into one folder:
    /usr/local/share/darwin-glass/splash/
        manifest.json      what was there before (boot theme, config, initramfs)
        plymouthd.conf     copy of /etc/plymouth/plymouthd.conf, if it existed
        initrd.img         copy of the current boot image, if it existed
Remove copies those files back and then rebuilds the boot image.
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
DEFAULT_LINK = THEMES / "default.plymouth"
PLYMOUTH_CONF = Path("/etc/plymouth/plymouthd.conf")
BOOT = Path("/boot")
BACKUP = Path("/usr/local/share/darwin-glass/splash")
MANIFEST = BACKUP / "manifest.json"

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


def paths():
    """Every location the install may change, resolved at call time so tests can redirect them."""
    kernel = os.uname().release
    return {
        "themes": THEMES,
        "default_link": DEFAULT_LINK,
        "plymouth_conf": PLYMOUTH_CONF,
        "initrd": BOOT / f"initrd.img-{kernel}",
        "backup": BACKUP,
        "manifest": MANIFEST,
    }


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


def require_root(action):
    if os.geteuid() != 0:
        raise RuntimeError(f"Run {action} with sudo: sudo python3 darwin-splash.py {action}")


def backup_boot(p):
    """Copy everything the install changes into the backup folder, then write the manifest.

    Every copy must succeed before the install changes anything else.
    """
    if p["manifest"].exists():
        raise RuntimeError(f"A backup from an earlier install is still here: {p['backup']}. "
                           "Run remove first.")
    p["backup"].mkdir(parents=True, exist_ok=True)
    manifest = {"previous_theme": current_theme(), "default_link": None,
                "plymouthd_conf": False, "initrd": None}
    if p["default_link"].is_symlink():
        manifest["default_link"] = os.readlink(p["default_link"])
    if p["plymouth_conf"].is_file():
        shutil.copy2(p["plymouth_conf"], p["backup"] / "plymouthd.conf")
        manifest["plymouthd_conf"] = True
    if p["initrd"].is_file():
        shutil.copy2(p["initrd"], p["backup"] / "initrd.img")
        manifest["initrd"] = str(p["initrd"])
    p["manifest"].write_text(json.dumps(manifest, indent=2))
    return manifest


def restore_boot(p, manifest):
    """Copy the backed-up files back. Used by remove, and by install if it fails part-way."""
    if manifest["plymouthd_conf"]:
        shutil.copy2(p["backup"] / "plymouthd.conf", p["plymouth_conf"])
    elif p["plymouth_conf"].exists():
        p["plymouth_conf"].unlink()
    if manifest["initrd"]:
        shutil.copy2(p["backup"] / "initrd.img", manifest["initrd"])
    if manifest["default_link"]:
        if p["default_link"].is_symlink() or p["default_link"].exists():
            p["default_link"].unlink()
        os.symlink(manifest["default_link"], p["default_link"])


def install():
    require_root("install")
    p = paths()
    if (p["themes"] / THEME).exists():
        raise RuntimeError(f"A theme named {THEME} already exists at {p['themes'] / THEME}.")
    manifest = backup_boot(p)
    destination = p["themes"] / THEME
    try:
        destination.mkdir(parents=True)
        write_theme(destination)
        # -R rebuilds the boot image so the new splash is used on the next boot.
        run("plymouth-set-default-theme", "-R", THEME)
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        restore_boot(p, manifest)
        p["manifest"].unlink(missing_ok=True)
        raise
    print(f"Installed the boot splash. Your previous boot files are backed up in {p['backup']}. Reboot to see it.")


def remove():
    require_root("remove")
    p = paths()
    if not p["manifest"].exists():
        raise RuntimeError("No Darwin Glass boot splash is recorded as installed.")
    manifest = json.loads(p["manifest"].read_text())
    shutil.rmtree(p["themes"] / THEME, ignore_errors=True)
    restore_boot(p, manifest)
    # Rebuild the boot image from the restored theme choice.
    run("plymouth-set-default-theme", "-R", manifest["previous_theme"])
    p["manifest"].unlink()
    print(f"Restored the boot files from {p['backup']} and set the boot theme back to "
          f"'{manifest['previous_theme']}'. Reboot to see it.")


def status():
    p = paths()
    print(f"Default boot theme: {current_theme()}")
    print(f"Darwin Glass splash installed: {'yes' if p['manifest'].exists() else 'no'}")
    print(f"Backup folder: {p['backup']}")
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
    except FileNotFoundError as error:
        print(f"Darwin Glass splash: Plymouth is not installed ({error.filename}). "
              "Install it with: sudo apt install plymouth, then run the splash install again. "
              "Your boot files were not changed.", file=sys.stderr)
        return 1
    except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
        print(f"Darwin Glass splash: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
