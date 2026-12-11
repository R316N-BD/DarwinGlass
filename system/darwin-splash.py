#!/usr/bin/env python3
"""Install, remove, or show the Darwin Glass boot splash (a Plymouth theme).

The splash shows the picture in assets/darwin-glass-splash.png while the
computer boots, then fades it in. Installing changes the system boot theme,
so it runs with sudo, like darwin-greeter.py:

    sudo python3 system/darwin-splash.py install
    sudo python3 system/darwin-splash.py remove
    python3 system/darwin-splash.py status

Ubuntu chooses the boot theme through the update-alternatives system: the link
/usr/share/plymouth/themes/default.plymouth points at the selected theme file.
The install adds the Darwin Glass theme as one choice and selects it. Remove
selects the previous choice again and removes the Darwin Glass one.

Everything the install changes is backed up first into one folder:
    /usr/local/share/darwin-glass/splash/
        manifest.json      what was selected before, and the saved config and boot image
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

PROJECT = Path(__file__).resolve().parents[1]
PICTURE = PROJECT / "assets" / "darwin-glass-splash.png"
# The animated splash: frame-00.png, frame-01.png, ... from the uploaded GIF. The
# still picture above is kept as a fallback and as the first frame's source.
FRAMES = sorted((PROJECT / "assets" / "splash").glob("frame-*.png"))
FRAME_DELAY = 6  # Plymouth refreshes to wait between frames
THEME = "darwin-glass-splash"
THEMES = Path("/usr/share/plymouth/themes")
ALTERNATIVE = "default.plymouth"
DEFAULT_LINK = THEMES / ALTERNATIVE
PRIORITY = "500"  # above Ubuntu's own themes, so the choice is clear in update-alternatives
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

def script_text(frame_names):
    """Plymouth script: a dark background, the animation scaled to the screen height,
    a fade-in, then the frames repeat. Plymouth has no string formatting, so each
    frame gets its own line."""
    loads = "\n".join(
        f'frames[{index}] = Image("{name}");' for index, name in enumerate(frame_names))
    return f"""Window.SetBackgroundTopColor(0.02, 0.02, 0.03);
Window.SetBackgroundBottomColor(0.02, 0.02, 0.03);

frame_count = {len(frame_names)};
frame_delay = {FRAME_DELAY};
{loads}
for (index = 0; index < frame_count; index++)
    frames[index] = frames[index].Scale(
        Window.GetHeight() * frames[index].GetWidth() / frames[index].GetHeight(),
        Window.GetHeight());

logo.width = frames[0].GetWidth();
logo.sprite = Sprite(frames[0]);
logo.sprite.SetX(Window.GetX() + (Window.GetWidth() - logo.width) / 2);
logo.sprite.SetY(Window.GetY());
logo.opacity = 0;
logo.sprite.SetOpacity(0);
frame = 0;
ticks = 0;

fun refresh_callback () {{
    if (logo.opacity < 1)
        logo.opacity += 0.02;
    logo.sprite.SetOpacity(logo.opacity);
    ticks++;
    if (ticks >= frame_delay) {{
        ticks = 0;
        frame = (frame + 1) % frame_count;
        logo.sprite.SetImage(frames[frame]);
    }}
}}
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


def theme_file():
    return THEMES / THEME / f"{THEME}.plymouth"


def write_theme(directory):
    """Write the theme files into directory, which must already exist."""
    if not PICTURE.is_file():
        raise RuntimeError(f"The splash picture is missing: {PICTURE}")
    if not FRAMES:
        raise RuntimeError(f"The splash animation frames are missing from {PICTURE.parent / 'splash'}")
    shutil.copy2(PICTURE, directory / "darwin-glass-splash.png")
    names = []
    for index, frame in enumerate(FRAMES):
        name = f"frame-{index:02d}.png"
        shutil.copy2(frame, directory / name)
        names.append(name)
    (directory / f"{THEME}.plymouth").write_text(
        PLYMOUTH_FILE.format(directory=directory, theme=THEME))
    (directory / f"{THEME}.script").write_text(script_text(names))


def alternative():
    """The selected boot theme file and whether it was chosen by hand ('manual') or automatically ('auto')."""
    text = run("update-alternatives", "--query", ALTERNATIVE, capture=True)
    entries = dict(line.split(": ", 1) for line in text.splitlines() if ": " in line)
    value, status = entries.get("Value"), entries.get("Status")
    if not value or status not in {"auto", "manual"}:
        raise RuntimeError(f"This system has no Plymouth boot-theme choice ({ALTERNATIVE}).")
    return value, status


def registered(file):
    """True if the theme file is one of the choices Ubuntu knows about."""
    return str(file) in run("update-alternatives", "--query", ALTERNATIVE, capture=True)


def current_theme():
    return Path(alternative()[0]).parent.name


def require_root(action):
    if os.geteuid() != 0:
        raise RuntimeError(f"Run {action} with sudo: sudo python3 system/darwin-splash.py {action}")


def rebuild_boot_image():
    # update-initramfs rebuilds the boot image so the chosen theme is used on the next boot.
    run("update-initramfs", "-u")


def backup_boot(p):
    """Copy everything the install changes into the backup folder, then write the manifest.

    Every copy must succeed before the install changes anything else.
    """
    if p["manifest"].exists():
        raise RuntimeError(f"A backup from an earlier install is still here: {p['backup']}. "
                           "Run remove first.")
    p["backup"].mkdir(parents=True, exist_ok=True)
    previous_value, previous_status = alternative()
    manifest = {"previous_value": previous_value, "previous_status": previous_status,
                "plymouthd_conf": False, "initrd": None}
    if p["plymouth_conf"].is_file():
        shutil.copy2(p["plymouth_conf"], p["backup"] / "plymouthd.conf")
        manifest["plymouthd_conf"] = True
    if p["initrd"].is_file():
        shutil.copy2(p["initrd"], p["backup"] / "initrd.img")
        manifest["initrd"] = str(p["initrd"])
    p["manifest"].write_text(json.dumps(manifest, indent=2))
    return manifest


def restore_boot(p, manifest):
    """Copy the backed-up config and boot image back. Used by remove, and by install if it fails part-way."""
    if manifest["plymouthd_conf"]:
        shutil.copy2(p["backup"] / "plymouthd.conf", p["plymouth_conf"])
    elif p["plymouth_conf"].exists():
        p["plymouth_conf"].unlink()
    if manifest["initrd"]:
        shutil.copy2(p["backup"] / "initrd.img", manifest["initrd"])


def select_previous(manifest, file):
    """Choose the theme that was selected before, then forget the Darwin Glass choice."""
    if not registered(file):
        return
    previous = manifest["previous_value"]
    if manifest["previous_status"] == "auto" or not Path(previous).is_file():
        run("update-alternatives", "--auto", ALTERNATIVE)
    else:
        run("update-alternatives", "--set", ALTERNATIVE, previous)
    run("update-alternatives", "--remove", ALTERNATIVE, str(file))


def install():
    require_root("install")
    p = paths()
    if (p["themes"] / THEME).exists():
        raise RuntimeError(f"A theme named {THEME} already exists at {p['themes'] / THEME}.")
    manifest = backup_boot(p)
    destination = p["themes"] / THEME
    file = theme_file()
    try:
        destination.mkdir(parents=True)
        write_theme(destination)
        run("update-alternatives", "--install", str(p["default_link"]), ALTERNATIVE, str(file), PRIORITY)
        run("update-alternatives", "--set", ALTERNATIVE, str(file))
        rebuild_boot_image()
    except Exception as failure:
        try:
            select_previous(manifest, file)
        except Exception as cleanup:
            print(f"Darwin Glass splash: the boot-theme choice could not be restored ({cleanup}). "
                  "Run: sudo update-alternatives --auto default.plymouth", file=sys.stderr)
        shutil.rmtree(destination, ignore_errors=True)
        restore_boot(p, manifest)
        p["manifest"].unlink(missing_ok=True)
        raise failure
    print(f"Installed the boot splash. Your previous boot files are backed up in {p['backup']}. Reboot to see it.")


def remove():
    require_root("remove")
    p = paths()
    if not p["manifest"].exists():
        raise RuntimeError("No Darwin Glass boot splash is recorded as installed.")
    manifest = json.loads(p["manifest"].read_text())
    select_previous(manifest, theme_file())
    shutil.rmtree(p["themes"] / THEME, ignore_errors=True)
    restore_boot(p, manifest)
    rebuild_boot_image()
    p["manifest"].unlink()
    previous = Path(manifest["previous_value"]).parent.name
    print(f"Restored the boot files from {p['backup']} and set the boot theme back to "
          f"'{previous}'. Reboot to see it.")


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
        print(f"Darwin Glass splash: {error.filename} is not installed. Install the boot tools with: "
              "sudo apt install plymouth initramfs-tools, then run the splash install again. "
              "Your boot files were not changed.", file=sys.stderr)
        return 1
    except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
        print(f"Darwin Glass splash: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
