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

PROJECT = Path(__file__).resolve().parent
GROUP = "gdm-theme.gresource"
LINK = Path("/usr/share/gnome-shell") / GROUP
DIRECTORY = Path("/usr/local/share/darwin-glass/gdm")
DESTINATION = DIRECTORY / GROUP
STATE = DIRECTORY / "previous.json"
PREFIX = "/org/gnome/shell/theme/"


def run(*args, capture=False):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE if capture else None).stdout


def build(resource, output):
    paths = run("gresource", "list", resource, capture=True).decode().splitlines()
    sheets = [path for path in paths if path.startswith(PREFIX)
              and re.fullmatch(r"(?:gnome-shell|gdm|Yaru)(?:[-_.][^.]+)?\.css", Path(path).name)
              and "high-contrast" not in path]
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
                content += b"\n" + (PROJECT / "appearance/gdm.css").read_bytes()
            name = f"asset-{index}"
            (root / name).write_bytes(content)
            ElementTree.SubElement(bundle, "file", alias=str(alias)).text = name
        reserved = PREFIX + "darwin-glass-greeter.svg"
        if reserved in paths:
            raise RuntimeError("The base resource is already a Darwin Glass greeter.")
        shutil.copyfile(PROJECT / "assets/darwin-glass.svg", root / "wallpaper.svg")
        ElementTree.SubElement(bundle, "file", alias=reserved.lstrip("/")).text = "wallpaper.svg"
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


def alternative():
    entries = dict(line.split(": ", 1) for line in run(
        "update-alternatives", "--query", GROUP, capture=True
    ).decode().splitlines() if ": " in line)
    if entries.get("Link") != str(LINK) or entries.get("Status") not in {"manual", "auto"}:
        raise RuntimeError("This system has no supported Ubuntu GDM theme alternative.")
    current = Path(entries["Value"])
    if not current.is_absolute() or not current.is_file():
        raise RuntimeError("The active GDM theme resource cannot be read.")
    return current, entries["Status"]


def choose_previous(previous):
    prior = previous["value"]
    if previous["status"] == "auto":
        run("update-alternatives", "--auto", GROUP)
    elif Path(prior).is_file():
        run("update-alternatives", "--set", GROUP, prior)
    else:
        run("update-alternatives", "--auto", GROUP)


def install():
    current, status = alternative()
    if STATE.exists() or DESTINATION.exists():
        raise RuntimeError("A Darwin Glass greeter is already staged. Remove it first.")
    build(current, DESTINATION)
    previous = {"value": str(current), "status": status}
    registered = False
    try:
        STATE.write_text(json.dumps(previous), encoding="utf-8")
        run("update-alternatives", "--install", LINK, GROUP, DESTINATION, "1")
        registered = True
        run("update-alternatives", "--set", GROUP, DESTINATION)
    except (OSError, subprocess.CalledProcessError, KeyboardInterrupt):
        if registered:
            if alternative()[0] == DESTINATION:
                choose_previous(previous)
            run("update-alternatives", "--remove", GROUP, DESTINATION)
        DESTINATION.unlink(missing_ok=True)
        STATE.unlink(missing_ok=True)
        raise
    print("Darwin Glass greeter selected. It will appear the next time GDM starts.")


def remove():
    if not STATE.is_file():
        raise RuntimeError("No rollback record was found. Inspect the GDM alternatives before changing them.")
    current, _ = alternative()
    previous = json.loads(STATE.read_text(encoding="utf-8"))
    if current == DESTINATION:
        choose_previous(previous)
    run("update-alternatives", "--remove", GROUP, DESTINATION)
    DESTINATION.unlink(missing_ok=True)
    STATE.unlink()
    print("Darwin Glass greeter removed. The selected theme will appear the next time GDM starts.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("install")
    commands.add_parser("remove")
    commands.add_parser("status")
    compile_cmd = commands.add_parser("build", help="compile against a chosen resource without changing GDM")
    compile_cmd.add_argument("base", type=Path)
    compile_cmd.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "build":
            output = args.output.absolute()
            if os.path.lexists(output):
                raise RuntimeError(f"Output already exists: {output}")
            build(args.base.absolute(), output)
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
                install()
            else:
                remove()
    except (RuntimeError, OSError, subprocess.CalledProcessError, ValueError, KeyError) as error:
        print(f"Darwin Glass greeter: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
