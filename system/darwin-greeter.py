#!/usr/bin/env python3
"""Build, install, and remove a separate Darwin Glass GDM theme alternative."""

import argparse
import fcntl
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

PROJECT = Path(__file__).resolve().parents[1]
GROUP = "gdm-theme.gresource"
LINK = Path("/usr/share/gnome-shell") / GROUP
DIRECTORY = Path("/usr/local/share/darwin-glass/gdm")
DESTINATION = DIRECTORY / GROUP
STATE = DIRECTORY / "previous.json"
PREFIX = "/org/gnome/shell/theme/"
GREETER_PALETTES = {
    # The sign-in screen uses its own picture; the desktop wallpaper is unchanged.
    "iphone": ("darwin-glass-greeter-penguin.jpg", "#191b22", "#84baff"),
    "ubuntu": ("darwin-glass-ubuntu.svg", "#2c1024", "#ffa676"),
    "cyber": ("darwin-glass-cyber.jpg", "#0d1b21", "#79ecae"),
}
# GNOME's named accent closest to each palette's focus colour. Ubuntu sets orange.
GREETER_ACCENTS = {"iphone": "blue", "ubuntu": "orange", "cyber": "green"}
# Ubuntu compiles GDM's settings from this folder each time GDM starts, so a file
# here outranks the Ubuntu defaults (orange accent, Ubuntu logo) for the sign-in screen only.
GDM_DCONF = Path("/usr/share/gdm/dconf")
SETTINGS = GDM_DCONF / "95-darwin-glass"
SETTINGS_MARKER = "# Written by Darwin Glass. system/darwin-greeter.py remove deletes this file."


def run(*args, capture=False, quiet=False):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE if capture else None,
                          stderr=subprocess.DEVNULL if quiet else None).stdout


def theme_stylesheets(paths):
    return {path for path in paths if path.startswith(PREFIX)
            and re.fullmatch(r"(?:gnome-shell|gdm|Yaru)(?:[-_.][^.]+)?\.css", Path(path).name)
            and "high-contrast" not in path}


def build(resource, output, palette="iphone"):
    wallpaper, background, focus_color = GREETER_PALETTES[palette]
    asset = f"darwin-glass-greeter{Path(wallpaper).suffix}"
    style = (PROJECT / "appearance/gdm.css").read_text()
    rgb = [int(background[index:index + 2], 16) for index in (1, 3, 5)]
    for token, value in {
        "WALLPAPER": asset, "BACKGROUND": background, "FOCUS": focus_color,
        "GLASS": f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, 0.88)",
    }.items():
        style = style.replace(f"@DARWIN_GREETER_{token}@", value)
    paths = run("gresource", "list", resource, capture=True).decode().splitlines()
    sheets = theme_stylesheets(paths)
    if not sheets:
        raise RuntimeError("The selected GDM resource has no supported GNOME Shell stylesheet.")
    with tempfile.TemporaryDirectory(prefix="darwin-greeter-", dir=output.parent) as scratch:
        root = Path(scratch)
        manifest = ElementTree.Element("gresources")
        bundle = ElementTree.SubElement(manifest, "gresource", prefix="/")
        for index, target in enumerate(paths):
            alias = PurePosixPath(target).relative_to("/")
            if ".." in alias.parts:
                raise RuntimeError("Unexpected path in the base resource.")
            content = run("gresource", "extract", resource, target, capture=True)
            if target in sheets:
                content += b"\n" + style.encode()
            name = f"asset-{index}"
            (root / name).write_bytes(content)
            ElementTree.SubElement(bundle, "file", alias=str(alias)).text = name
        if any(PREFIX + "darwin-glass-greeter" + suffix in paths for suffix in (".jpg", ".svg")):
            raise RuntimeError("The base resource is already a Darwin Glass greeter.")
        reserved = PREFIX + asset
        shutil.copyfile(PROJECT / "assets" / wallpaper, root / asset)
        ElementTree.SubElement(bundle, "file", alias=reserved.lstrip("/")).text = asset
        spec = root / "manifest.xml"
        ElementTree.ElementTree(manifest).write(spec, encoding="utf-8", xml_declaration=True)
        temporary = root / "compiled.gresource"
        run("glib-compile-resources", "--sourcedir", root, "--target", temporary, spec)
        result = run("gresource", "list", temporary, capture=True).decode().splitlines()
        if set(result) != {*paths, reserved}:
            raise RuntimeError("Compiled GDM resource did not preserve the original assets.")
        run("gresource", "extract", temporary, reserved, capture=True)
        temporary.chmod(0o644)
        os.replace(temporary, output)


def settings_text(palette):
    return (f"{SETTINGS_MARKER}\n"
            "[org/gnome/desktop/interface]\n"
            f"accent-color='{GREETER_ACCENTS[palette]}'\n\n"
            "[org/gnome/login-screen]\n"
            "logo=''\n")


def owns_settings():
    try:
        return not SETTINGS.is_symlink() and SETTINGS.read_text().startswith(SETTINGS_MARKER)
    except (OSError, UnicodeDecodeError):
        return False


def write_settings(palette):
    """Set the sign-in screen's accent colour and hide the distribution logo."""
    if not GDM_DCONF.is_dir():
        print("GDM has no settings folder here, so the sign-in accent colour and logo are unchanged.")
        return
    if os.path.lexists(SETTINGS) and not owns_settings():
        raise RuntimeError(f"{SETTINGS} exists and Darwin Glass did not write it. Move it aside first.")
    with tempfile.NamedTemporaryFile("w", dir=GDM_DCONF, prefix=".darwin-glass-", delete=False) as scratch:
        scratch.write(settings_text(palette))
    os.chmod(scratch.name, 0o644)
    os.replace(scratch.name, SETTINGS)


def remove_settings():
    if owns_settings():
        SETTINGS.unlink()
    elif os.path.lexists(SETTINGS):
        print(f"Left {SETTINGS} in place: Darwin Glass did not write it.")


def alternative(*, quiet=False):
    entries = dict(line.split(": ", 1) for line in run(
        "update-alternatives", "--query", GROUP, capture=True, quiet=quiet
    ).decode().splitlines() if ": " in line)
    if entries.get("Link") != str(LINK) or entries.get("Status") not in {"manual", "auto"}:
        raise RuntimeError("This system has no supported Ubuntu GDM theme alternative.")
    current = Path(entries["Value"])
    if not current.is_absolute():
        raise RuntimeError("The active GDM theme resource has an invalid path.")
    return current, entries["Status"]


def probe(owner):
    if STATE.is_file() and owner:
        previous = json.loads(STATE.read_text(encoding="utf-8"))
        if previous.get("owner") == owner:
            return "owned"
    if os.path.lexists(STATE) or os.path.lexists(DESTINATION):
        return "existing"
    display_manager = Path("/etc/X11/default-display-manager")
    if display_manager.is_file() and Path(display_manager.read_text().strip()).name not in {"gdm", "gdm3"}:
        return "unsupported"
    try:
        current, _ = alternative(quiet=True)
        if not current.is_file():
            return "unsupported"
        if shutil.which("gresource"):
            paths = run("gresource", "list", current, capture=True, quiet=True).decode().splitlines()
            if not theme_stylesheets(paths):
                return "unsupported"
    except (RuntimeError, OSError, subprocess.CalledProcessError, KeyError):
        return "unsupported"
    return "available"


def save_previous(previous):
    with tempfile.TemporaryDirectory(prefix="greeter-state-", dir=DIRECTORY) as scratch:
        record = Path(scratch) / "previous.json"
        record.write_text(json.dumps(previous), encoding="utf-8")
        record.chmod(0o644)
        os.replace(record, STATE)


def choose_previous(previous):
    prior = previous["value"]
    if previous["status"] == "auto":
        run("update-alternatives", "--auto", GROUP)
    elif Path(prior).is_file():
        run("update-alternatives", "--set", GROUP, prior)
    else:
        run("update-alternatives", "--auto", GROUP)


def install(owner=None, palette="iphone"):
    current, status = alternative()
    if os.path.lexists(STATE) or os.path.lexists(DESTINATION):
        raise RuntimeError("A Darwin Glass greeter is already staged. Remove it first.")
    if not current.is_file():
        raise RuntimeError("The active GDM theme resource cannot be read.")
    previous = {"value": str(current), "status": status, "owner": owner}
    registered = False
    try:
        save_previous(previous)
        build(current, DESTINATION, palette)
        run("update-alternatives", "--install", LINK, GROUP, DESTINATION, "1")
        registered = True
        run("update-alternatives", "--set", GROUP, DESTINATION)
        write_settings(palette)
    except (Exception, KeyboardInterrupt):
        remove_settings()
        if registered:
            if alternative()[0] == DESTINATION:
                choose_previous(previous)
            run("update-alternatives", "--remove", GROUP, DESTINATION)
        DESTINATION.unlink(missing_ok=True)
        STATE.unlink(missing_ok=True)
        raise
    print("Darwin Glass greeter selected. It will appear the next time GDM starts.")


def remove(owner=None):
    if not STATE.is_file():
        if owner:
            return
        if not os.path.lexists(DESTINATION):
            # Nothing was staged by Darwin Glass, so there is nothing to undo.
            print("No Darwin Glass greeter is installed. Nothing to remove.")
            return
        raise RuntimeError(
            "A Darwin Glass greeter file exists but its rollback record is missing. "
            "Inspect the GDM alternatives with update-alternatives --display gdm-theme.gresource "
            "before changing them."
        )
    previous = json.loads(STATE.read_text(encoding="utf-8"))
    if owner and previous.get("owner") != owner:
        return
    current, _ = alternative()
    if current == DESTINATION:
        choose_previous(previous)
    run("update-alternatives", "--remove", GROUP, DESTINATION)
    remove_settings()
    DESTINATION.unlink(missing_ok=True)
    STATE.unlink()
    print("Darwin Glass greeter removed. The selected theme will appear the next time GDM starts.")


def sync(owner, palette):
    if not owner:
        raise RuntimeError("The desktop installation owner is required.")
    status = probe(owner)
    if status == "available":
        install(owner, palette)
        return
    if status not in {"owned", "existing"}:
        raise RuntimeError("The Ubuntu GDM theme alternative is unavailable on this system.")
    if not STATE.is_file():
        raise RuntimeError("The staged greeter has no rollback record.")
    previous = json.loads(STATE.read_text(encoding="utf-8"))
    if previous.get("owner") not in {None, owner}:
        raise RuntimeError("The staged greeter belongs to another installation. Restore it from that installation first.")
    base = Path(previous["value"])
    if not base.is_file() or base.resolve() == DESTINATION.resolve():
        raise RuntimeError("The original GDM theme resource is unavailable.")
    alternative()
    build(base, DESTINATION, palette)
    run("update-alternatives", "--install", LINK, GROUP, DESTINATION, "1")
    run("update-alternatives", "--set", GROUP, DESTINATION)
    write_settings(palette)
    if previous.get("owner") is None:
        save_previous({**previous, "owner": owner})
    print("Darwin Glass greeter updated. It will appear the next time GDM starts.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("install", "sync"):
        command = commands.add_parser(name)
        command.add_argument("--owner")
        command.add_argument("--palette", choices=GREETER_PALETTES, default="iphone")
    for name in ("remove", "probe"):
        commands.add_parser(name).add_argument("--owner")
    commands.add_parser("status")
    compile_cmd = commands.add_parser("build", help="compile against a chosen resource without changing GDM")
    compile_cmd.add_argument("base", type=Path)
    compile_cmd.add_argument("output", type=Path)
    compile_cmd.add_argument("--palette", choices=GREETER_PALETTES, default="iphone")
    args = parser.parse_args()
    try:
        owner = getattr(args, "owner", None)
        if owner is not None and not re.fullmatch(r"[a-f0-9]{32}", owner):
            raise RuntimeError("Invalid greeter installation owner.")
        if args.action == "probe":
            print(probe(owner))
            return 0
        if args.action == "build":
            output = args.output.absolute()
            if os.path.lexists(output):
                raise RuntimeError(f"Output already exists: {output}")
            build(args.base.absolute(), output, args.palette)
            print(output)
            return 0
        if args.action == "status":
            current, status = alternative()
            print(f"{current} ({status})")
            return 0
        if os.geteuid() != 0:
            raise RuntimeError("GDM installation and removal require administrative privileges.")
        DIRECTORY.mkdir(parents=True, exist_ok=True)
        with (DIRECTORY / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if args.action == "install":
                install(owner, args.palette)
            elif args.action == "sync":
                sync(owner, args.palette)
            else:
                remove(owner)
    except (RuntimeError, OSError, subprocess.CalledProcessError, ValueError, KeyError) as error:
        print(f"Darwin Glass greeter: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
