#!/usr/bin/env python3
"""Install and roll back the Darwin Glass GNOME preset."""
from contextlib import ExitStack
import argparse
import ast
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parent
HOME = Path.home()
DATA = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
STATE_HOME = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state")
STATE = STATE_HOME / "darwin-glass"
JOURNAL = STATE / "installation.json"
LEGACY_JOURNAL = STATE_HOME / "coastal-glass/installation.json"
GG = "golden-gate-gnome@artdustudiolinux.dev"
SPOTLIGHT = "spotlight@nin"
SHELL = "/org/gnome/shell/"
DESKTOP = "/org/gnome/desktop/"
GG_SETTINGS = SHELL + "extensions/golden-gate-gnome/"
EXT_LISTS = ("enabled-extensions", "disabled-extensions")
CONFLICTS = (
    "ubuntu-dock@ubuntu.com",
    "dash-to-dock@micxgx.gmail.com",
    "dash2dock-lite@icedman.github.com",
    "dash-to-panel@jderose9.github.com",
    "blur-my-shell@aunetx",
    "compiz-alike-magic-lamp-effect@hermes83.github.com",
    "global-menu@unmade.space",
    "globalmenu@ShiroOSL.github.io",
    "user-theme@gnome-shell-extensions.gcampax.github.com",
)
SOURCES = {
    "golden-gate": ("CarmiMbantu/golden-gate-gnome", "a3a40adef4248c96531d536d0f4a4415de767c2f",
                    ["/core/extension/", "/LICENSE", "/THIRD_PARTY_NOTICES.md"]),
    "tahoe": ("xnoviiq/MacOS-26-Gnome", "c3eb105e79d9ea832ffacf188196065ad5c68a8d",
              [f"/extensions/{SPOTLIGHT}/"]),
    "whitesur": ("vinceliuice/WhiteSur-gtk-theme", "d5782652d412137e26fb8ff55b55a5572e4c6995",
                  ["/release/WhiteSur-Dark.tar.xz", "/release/WhiteSur-Light.tar.xz", "/COPYING"]),
    "icons": ("vinceliuice/WhiteSur-icon-theme", "73d8040da51a9ed74e47c7366e7e9ff437601a5c",
              ["/install.sh", "/src/", "/links/", "/COPYING", "/AUTHORS"]),
}


def run(*args, capture=False, cwd=None):
    return subprocess.run(
        args, check=True, text=True, stdout=subprocess.PIPE if capture else None, cwd=cwd
    ).stdout


def require(commands):
    missing = [command for command in commands if not shutil.which(command)]
    if missing:
        raise RuntimeError("Missing commands: " + ", ".join(missing))


def read_key(key):
    return run("dconf", "read", key, capture=True).strip() or None


def write_key(key, value):
    if value is None:
        run("dconf", "reset", key)
    else:
        run("dconf", "write", key, value)


def strings(value):
    return ast.literal_eval(value.removeprefix("@as "))


def variant(value):
    body = json.dumps(value, ensure_ascii=False)
    return "@as " + body if isinstance(value, list) else body


def save(state):
    fd, name = tempfile.mkstemp(dir=STATE, prefix="journal-")
    with os.fdopen(fd, "w") as stream:
        json.dump(state, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(name, JOURNAL)


def source(name, staging, local):
    slug, revision, patterns = SOURCES[name]
    checkout = local / name if local else staging / ("source-" + name)
    if local is None:
        print(f"Fetching {slug} at {revision[:9]}", flush=True)
        checkout.mkdir()
        run("git", "init", "-q", cwd=checkout)
        run("git", "remote", "add", "origin", f"https://github.com/{slug}.git", cwd=checkout)
        run("git", "config", "remote.origin.promisor", "true", cwd=checkout)
        run("git", "config", "remote.origin.partialclonefilter", "blob:none", cwd=checkout)
        run("git", "fetch", "-q", "--depth=1", "--filter=blob:none", "origin", revision, cwd=checkout)
        run("git", "sparse-checkout", "set", "--no-cone", *patterns, cwd=checkout)
        run("git", "checkout", "-q", "--detach", revision, cwd=checkout)
    if run("git", "rev-parse", "HEAD", capture=True, cwd=checkout).strip() != revision:
        raise RuntimeError(f"{checkout} must be checked out at {revision}")
    return checkout


def stage_extension(src, dst, shell, expected_uuid):
    meta = json.loads((src / "metadata.json").read_text())
    if meta["uuid"] != expected_uuid or shell not in meta["shell-version"]:
        raise RuntimeError(f"{expected_uuid} does not declare compatibility with GNOME {shell}.")
    shutil.copytree(src, dst, symlinks=True, ignore=shutil.ignore_patterns("gschemas.compiled"))
    run("glib-compile-schemas", "--strict", dst / "schemas")


def settings(args, theme, icon, wallpaper):
    gentle = args.reduced_motion
    values = {
        DESKTOP + "interface/gtk-theme": theme,
        DESKTOP + "interface/icon-theme": icon,
        DESKTOP + "interface/color-scheme": "prefer-light" if args.light else "prefer-dark",
        DESKTOP + "wm/preferences/button-layout": "close,minimize,maximize:",
    }
    if not args.keep_wallpaper:
        for variant in ("picture-uri", "picture-uri-dark"):
            values[DESKTOP + "background/" + variant] = wallpaper.as_uri()
        values[DESKTOP + "background/picture-options"] = "zoom"
    values.update({GG_SETTINGS + key: value for key, value in {
        "enabled-modules": ["topbar", "dock"] if gentle else ["topbar", "dock", "shell-blur"],
        "topbar-opacity": 0.64 if gentle else 0.39,
        "topbar-blur-sigma": 0 if gentle else 30,
        "topbar-idle-label": "Desktop",
        "dock-position": "bottom",
        "dock-icon-size": 44,
        "dock-padding": 6,
        "dock-edge-margin": 12,
        "dock-radius": 26,
        "dock-magnification": 1.0 if gentle else 1.16,
        "dock-dodge": True,
        "dock-indicator-style": "dot",
        "dock-liquid-glass": True,
        "dock-liquid-glass-color": "#e4eff8" if args.light else "#152a40",
        "dock-liquid-glass-alpha": 0.73 if gentle else 0.48,
        "dock-liquid-glass-highlight": 0.38 if gentle else 0.60,
        "dock-liquid-glass-bounce": not gentle,
        "dock-blur-sigma": 0 if gentle else 16,
        "dock-launch-animation": not gentle,
        "dock-minimize-effect": "none" if gentle else "genie",
        "dock-minimize-genie-duration": 430.0,
        "hide-native-dash": False,
        "animation-profile": "none" if gentle else "dynamic",
        "shell-blur-panel": False,
        "shell-blur-dock": False,
    }.items()})
    if args.spotlight:
        values[SHELL + "extensions/spotlight/theme-preference"] = "default"
    return values


def extension_lists(args):
    activate = [GG]
    suspend = list(CONFLICTS)
    if args.spotlight:
        activate.append(SPOTLIGHT)
        suspend.append("search-light@icedman.github.com")
    active_values, disabled_values = [
        strings(run("gsettings", "get", "org.gnome.shell", key, capture=True).strip())
        for key in EXT_LISTS
    ]
    # Write GNOME's disabled list too, since Ubuntu Dock can be enabled by the session mode.
    changes = {
        SHELL + "disabled-extensions": (
            disabled_values, list(dict.fromkeys([x for x in disabled_values if x not in activate] + suspend))
        ),
        SHELL + "enabled-extensions": (
            active_values, list(dict.fromkeys([x for x in active_values if x not in suspend] + activate))
        ),
    }
    return changes


def rollback(state, journal=JOURNAL, interrupted=False):
    for key, record in reversed(list(state["keys"].items())):
        current = read_key(key)
        if interrupted or current == record["applied"]:
            if current != record["before"]:
                write_key(key, record["before"])
        elif "members" in record:
            effective = run("gsettings", "get", "org.gnome.shell",
                            key.rsplit("/", 1)[1], capture=True).strip()
            items = strings(current or effective)
            for item, originally_present in record["members"].items():
                if originally_present and item not in items:
                    items.append(item)
                elif not originally_present and item in items:
                    items.remove(item)
            if items != strings(current or effective):
                write_key(key, variant(items))
        else:
            print(f"Kept later change to {key}")
    for name in reversed(state["paths"]):
        target = Path(name)
        marker = target / f".{journal.parent.name}-owner"
        if not target.is_symlink() and marker.is_file() and marker.read_text() == state["owner"]:
            shutil.rmtree(target)
    journal.unlink()


def apply(args):
    require(("gnome-shell", "gnome-extensions", "gsettings", "dconf", "git", "bash",
             "tar", "xz", "gtk-update-icon-cache", "glib-compile-schemas"))
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        raise RuntimeError("Run this from a terminal in your logged-in GNOME session.")
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
    if "GNOME" not in desktop:
        raise RuntimeError("The active desktop must be GNOME.")
    match = re.search(r"GNOME Shell\s+(\d+)", run("gnome-shell", "--version", capture=True))
    if match is None or match[1] not in {"48", "49", "50", "51"}:
        raise RuntimeError("The pinned Golden Gate extension declares GNOME Shell 48 through 51.")
    if run("gsettings", "get", "org.gnome.shell", "disable-user-extensions", capture=True).strip() == "true":
        raise RuntimeError("Enable extensions in GNOME Extensions, then rerun the installer.")

    color = "Light" if args.light else "Dark"
    base_theme = f"WhiteSur-{color}"
    theme = f"Darwin-Glass-WhiteSur-{color}"
    icon_base = "Darwin-Glass-WhiteSur"
    icon = f"{icon_base}-{color.lower()}"
    icons = [icon_base, f"{icon_base}-light", f"{icon_base}-dark"]
    extensions = DATA / "gnome-shell/extensions"
    dirs = [DATA / "themes" / theme, *(DATA / "icons" / name for name in icons),
            DATA / "darwin-glass", extensions / GG]
    if args.spotlight:
        dirs.append(extensions / SPOTLIGHT)
    for target in dirs:
        if os.path.lexists(target):
            raise RuntimeError(f"An existing installation occupies {target}. Preserve or move it before proceeding.")

    DATA.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".darwin-glass-", dir=DATA) as work:
        staging = Path(work)
        staged_icons = staging / "staged-icons"
        staged_icons.mkdir()
        whitesur = source("whitesur", staging, args.sources)
        run("tar", "-xJf", whitesur / "release" / f"{base_theme}.tar.xz",
            "--no-same-owner", "--no-same-permissions", "-C", staging)
        staged_theme = staging / base_theme
        if not (staged_theme / "gtk-3.0/gtk.css").is_file():
            raise RuntimeError("WhiteSur archive is missing the GTK theme.")
        index = staged_theme / "index.theme"
        index.write_text(index.read_text().replace(base_theme, theme))
        icon_source = source("icons", staging, args.sources)
        # Quote both upstream path expansions so XDG paths with spaces also work.
        icon_build = staging / "icon-build"
        icon_build.mkdir()
        for name in ("src", "links"):
            (icon_build / name).symlink_to(icon_source / name, target_is_directory=True)
        builder = (icon_source / "install.sh").read_text()
        builder = builder.replace('cd ${dest}', 'cd "${dest}"')
        builder = builder.replace('cp -r ${SRC_DIR}/src/status/', 'cp -r "${SRC_DIR}"/src/status/')
        script = icon_build / "install.sh"
        script.write_text(builder)
        run("bash", script, "-d", staged_icons, "-n", icon_base, cwd=staging)
        for notice in ("COPYING", "AUTHORS"):
            shutil.copy2(icon_source / notice, staged_icons / icon_base / notice)
        shutil.copy2(whitesur / "COPYING", staged_theme / "COPYING")
        for name in icons:
            if not (staged_icons / name / "index.theme").is_file():
                raise RuntimeError(f"WhiteSur did not build the expected icon theme {name}.")
        assets = staging / "wallpaper"
        shutil.copytree(ROOT / "assets", assets)
        golden = source("golden-gate", staging, args.sources)
        stage_extension(golden / "core/extension", staging / GG, match[1], GG)
        for notice in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
            shutil.copy2(golden / notice, staging / GG / notice)
        staged_paths = [staged_theme, *(staged_icons / name for name in icons), assets, staging / GG]
        if args.spotlight:
            tahoe = source("tahoe", staging, args.sources)
            stage_extension(tahoe / "extensions" / SPOTLIGHT, staging / SPOTLIGHT, match[1], SPOTLIGHT)
            staged_paths.append(staging / SPOTLIGHT)

        values = settings(args, theme, icon, DATA / "darwin-glass/darwin-glass.svg")
        lists = extension_lists(args)
        for key, (_, after) in lists.items():
            values[key] = after
        owner = uuid.uuid4().hex
        state = {"phase": "installing", "owner": owner, "paths": [], "keys": {}}
        save(state)
        try:
            for staged, target in zip(staged_paths, dirs, strict=True):
                (staged / ".darwin-glass-owner").write_text(owner)
                target.parent.mkdir(parents=True, exist_ok=True)
                state["paths"].append(str(target))
                save(state)
                if os.path.lexists(target):
                    raise RuntimeError(f"Destination appeared during installation: {target}")
                staged.rename(target)
            for key, value in values.items():
                change = {"before": read_key(key), "applied": None}
                if key in lists:
                    before, after = lists[key]
                    change["members"] = {
                        item: item in before for item in sorted(set(before) ^ set(after))
                    }
                state["keys"][key] = change
                save(state)
                write_key(key, variant(value))
                change["applied"] = read_key(key)
                if change["applied"] is None:
                    raise RuntimeError(f"dconf could not persist {key}.")
                save(state)
            state["phase"] = "installed"
            save(state)
        except (Exception, KeyboardInterrupt):
            rollback(state, interrupted=True)
            raise
    print("Darwin Glass installed. Log out and back in to load the new Shell extensions.")
    if args.spotlight:
        print("Press Ctrl+Space for Spotlight, or change its shortcut in GNOME Extensions.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    install = actions.add_parser("install", help="install the theme in the current user account")
    install.add_argument("--light", action="store_true", help="apply the light WhiteSur and dock variants")
    install.add_argument("--reduced-motion", action="store_true", help="reduce blur and dock animation")
    install.add_argument("--keep-wallpaper", action="store_true", help="keep the current desktop wallpaper")
    install.add_argument("--spotlight", action="store_true", help="use Tahoe's Spotlight instead of overview search")
    install.add_argument("--sources", type=lambda path: Path(path).resolve(),
                         help="use existing checkouts at the pinned commits")
    actions.add_parser("remove", help="restore previous settings and remove installed assets")
    actions.add_parser("status", help="show the installation state")
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error("Run as your desktop user without sudo.")
    try:
        STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
        with ExitStack() as locks:
            lock = locks.enter_context((STATE / "lock").open("a"))
            fcntl.flock(lock, fcntl.LOCK_EX)
            if LEGACY_JOURNAL.parent.is_dir():
                legacy_lock = locks.enter_context((LEGACY_JOURNAL.parent / "lock").open("a"))
                fcntl.flock(legacy_lock, fcntl.LOCK_EX)
            journal = JOURNAL if JOURNAL.exists() else LEGACY_JOURNAL
            if args.action == "install":
                if journal.exists():
                    raise RuntimeError("An installation already exists. Run remove before reinstalling Darwin Glass.")
                apply(args)
            elif not journal.exists():
                print("Darwin Glass is not installed for this account.")
            else:
                state = json.loads(journal.read_text())
                if args.action == "status":
                    print(f"Darwin Glass state: {state['phase']}")
                    for path in state["paths"]:
                        print(f"  {path}")
                else:
                    require(("gsettings", "dconf"))
                    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
                        raise RuntimeError("Run this from a terminal in your logged-in GNOME session.")
                    rollback(state, journal, interrupted=state["phase"] != "installed")
                    print("Previous settings restored. Log out and back in to unload the extensions.")
    except (RuntimeError, subprocess.CalledProcessError, OSError, ValueError, KeyboardInterrupt) as error:
        print(f"Darwin Glass: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
