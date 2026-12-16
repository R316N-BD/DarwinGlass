"""Optional desktop appearance modules and reversible user-file changes."""

import ast
import base64
import configparser
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
from xml.etree import ElementTree

from darwin_palette import PALETTES, firefox_css, gtk_css, mix, rgb_css, shell_css

LOCK = "darwin-glass-lock@r316n-bd.github.io"
BLUR = "blur-my-shell@aunetx"
GLASS_WIDGETS = "liquidglass-widgets@local"
ORBIT = "global-menu@unmade.space"
ROUNDED = "rounded-windows@marcosgt.github.io"
# The genie when you minimize a window (bundled with MacOS-26-Gnome).
MAGIC_LAMP = "compiz-alike-magic-lamp-effect@hermes83.github.com"
# Windows that wobble while you drag them (vendor/wobbly).
WOBBLY = "compiz-windows-effect@hermes83.github.com"
USER_THEME = "user-theme@gnome-shell-extensions.gcampax.github.com"
CURSOR_THEME = "MacTahoe-dark-cursors"
FLATPAK_THEME_DIR = "darwin-glass-theme"
JUST_PERFECTION = "just-perfection-desktop@just-perfection"
SHELL = "/org/gnome/shell/"
DESKTOP = "/org/gnome/desktop/"
# Generic abstract artwork from the MacOS-26 bundle (no Apple product renders).
WALLPAPER_EXTRAS = (
    "red-black-material-8k-t2.jpeg",
    "ipad-abstract-5k-m2.jpeg",
    "color4bg_2026-11-12.png",
)
# google/fonts paths installed into ~/.local/share/fonts (both OFL licensed).
FONT_FILES = (
    "ofl/inter/Inter[opsz,wght].ttf",
    "ofl/jetbrainsmono/JetBrainsMono[wght].ttf",
    "ofl/jetbrainsmono/JetBrainsMono-Italic[wght].ttf",
)
FONT_LICENSES = ("ofl/inter/OFL.txt", "ofl/jetbrainsmono/OFL.txt")
FONT_SETTINGS = {
    DESKTOP + "interface/font-name": "Inter 11",
    DESKTOP + "interface/document-font-name": "Inter 11",
    DESKTOP + "wm/preferences/titlebar-font": "Inter Bold 11",
}
APPINDICATOR = "appindicatorsupport@rgcjonas.gmail.com"
TRAY_EXTENSIONS = ("ubuntu-appindicators@ubuntu.com", APPINDICATOR)
APP_FOLDER_SCHEMA = "org.gnome.desktop.app-folders"
APP_FOLDER_LIST = DESKTOP + "app-folders/folder-children"
APP_GROUPS = {
    "darwin-glass-utilities": ("Utilities", (
        "org.gnome.Calculator.desktop", "org.gnome.clocks.desktop",
        "org.gnome.DiskUtility.desktop", "org.gnome.SystemMonitor.desktop",
        "org.gnome.font-viewer.desktop", "org.gnome.Snapshot.desktop",
    )),
    "darwin-glass-productivity": ("Productivity", (
        "org.gnome.Calendar.desktop", "org.gnome.TextEditor.desktop",
        "libreoffice-startcenter.desktop", "obsidian.desktop",
    )),
}
APP_ORDER = (
    "org.gnome.Nautilus.desktop", "firefox.desktop", "firefox_firefox.desktop",
    "org.gnome.Calendar.desktop", "org.gnome.clocks.desktop", "org.gnome.Calculator.desktop",
    "org.gnome.TextEditor.desktop", "org.gnome.Ptyxis.desktop", "org.gnome.Settings.desktop",
)
ICON_NAMES = {
    "obsidian": ("obsidian.svg", "Obsidian.svg"),
    "github-desktop": ("github-desktop.svg", "appimagekit-github-desktop.svg"),
    "wireshark": ("org.wireshark.Wireshark.svg", "wireshark.svg"),
    "liner": ("io.liner.Liner.svg", "Liner.svg"),
    "libreoffice": ("libreoffice.svg", "libreoffice-startcenter.svg"),
}
# Accent colours from GNOME-macOS-Tahoe's generate_accent_variants.py (MIT,
# Copyright (c) 2025 Kayozxo). The hex values are reused; the script is not run.
TAHOE_ACCENT_PALETTE = {
    "blue": "#3b82f6", "green": "#10b981", "purple": "#8b5cf6", "pink": "#ec4899",
    "orange": "#f59e0b", "red": "#ef4444", "teal": "#14b8a6", "indigo": "#6366f1",
    "rose": "#f43f5e", "emerald": "#059669", "violet": "#7c3aed", "amber": "#d97706",
    "cyan": "#06b6d4", "lime": "#84cc16", "sky": "#0ea5e9", "slate": "#64748b",
}


def _mix(colour, other, weight):
    """Blend colour towards other by weight (0 keeps colour, 1 returns other)."""
    a = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(other[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * weight):02x}" for x, y in zip(a, b))


def _accent(colour):
    # Dark dock tint: the accent pushed mostly towards near-black.
    # Light dock tint: the accent pushed mostly towards white.
    return (colour, _mix(colour, "#101418", 0.72), _mix(colour, "#ffffff", 0.88))


# Each tuple contains the GTK accent and the dark/light dock tints.
# The four hand-tuned accents come first and keep their original tints.
ACCENTS = {
    **{key: (palette.accent, palette.dark, palette.light) for key, palette in PALETTES.items()},
    "ocean": ("#23748c", "#152a40", "#e4eff8"),
    "iris": ("#6851a1", "#291f44", "#ede5f8"),
    "amber": ("#8c541e", "#392a23", "#f8ede0"),
    "rose": ("#a34470", "#432537", "#f9e5ef"),
}
for _name, _colour in TAHOE_ACCENT_PALETTE.items():
    ACCENTS.setdefault(_name, _accent(_colour))
FIREFOX_PREF = b'user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", true);'
FIREFOX_PREF_LINE = re.compile(
    rb'(?m)^[ \t]*user_pref\("toolkit\.legacyUserProfileCustomizations\.stylesheets",'
    rb'[ \t]*(true|false)\);[ \t]*(?:\r?\n|$)'
)


class RawVariant(str):
    """A value already serialized in GLib's GVariant notation."""


def capture_file(path):
    """Read a regular user file without following links."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None, 0o644
    if not stat.S_ISREG(info.st_mode):
        raise RuntimeError(f"Preserving non-regular configuration path {path}.")
    return path.read_bytes(), stat.S_IMODE(info.st_mode)


def digest(data):
    return None if data is None else hashlib.sha256(data).hexdigest()


def atomic_write(path, data, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".darwin-glass-")
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def encode(data):
    return None if data is None else base64.b64encode(data).decode()


def plan_change(changes, path, old, mode, new, undo=None):
    if old == new:
        return
    record = {"path": str(path), "before": encode(old),
              "applied": digest(new), "mode": mode, "data": new}
    if undo:
        record["undo"] = [encode(value) for value in undo]
    changes.append(record)


def owned_file(changes, path, content):
    old, mode = capture_file(path)
    if old is not None:
        raise RuntimeError(f"Preserving existing file {path}.")
    plan_change(changes, path, old, mode, content)


def restore_files(records):
    for record in reversed(records):
        path = Path(record["path"])
        try:
            current, current_mode = capture_file(path)
        except RuntimeError as error:
            print(error)
            continue
        saved = record["before"]
        before = None if saved is None else base64.b64decode(saved)
        if digest(current) == digest(before):
            continue
        if digest(current) != record["applied"]:
            if current is not None and record.get("undo"):
                needle, replacement = (base64.b64decode(value) for value in record["undo"])
                if current.count(needle) == 1:
                    atomic_write(path, current.replace(needle, replacement, 1), current_mode)
            print(f"Kept later change to {path}")
        elif before is None:
            path.unlink()
        else:
            atomic_write(path, before, record["mode"])


def firefox_profile(home, requested):
    if requested:
        path = requested.resolve()
        if not path.is_dir() or not (path / "prefs.js").is_file():
            raise RuntimeError("Choose a Firefox profile directory containing prefs.js.")
        return path

    roots = (home / ".mozilla/firefox", home / "snap/firefox/common/.mozilla/firefox",
             home / ".var/app/org.mozilla.firefox/.mozilla/firefox")
    candidates = set()
    for root in roots:
        ini = root / "profiles.ini"
        if not ini.is_file():
            continue
        config = configparser.ConfigParser(interpolation=None)
        config.read(ini, encoding="utf-8")
        paths = {root / config[s]["Default"] for s in config
                 if s.startswith("Install") and config[s].get("Default")}
        if not paths:
            paths = {root / config[s]["Path"] for s in config if s.startswith("Profile")
                     and config[s].get("Default") == "1" and config[s].get("Path")}
        candidates.update(p.resolve() for p in paths if (p / "prefs.js").is_file())

    if len(candidates) == 1:
        return candidates.pop()
    if candidates:
        print("Firefox profiles are ambiguous. Use --firefox-profile with the profile to style.")
    else:
        print("No initialized Firefox profile found. Open Firefox once and use --firefox-profile.")
    return None


def require_closed_firefox(profile):
    # Linux Firefox takes an advisory fcntl lock and may leave the file behind.
    if (profile / "lock").is_symlink():
        target = os.readlink(profile / "lock")
        pid = re.search(r"[+:](\d+)$", target)
        if pid and (Path("/proc") / pid[1]).exists():
            raise RuntimeError("Close Firefox before applying or removing its theme.")
    for name in (".parentlock", "parent.lock"):
        path = profile / name
        if not path.is_file() or path.is_symlink():
            continue
        try:
            with path.open("r+b") as stream:
                fcntl.lockf(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("Close Firefox before applying or removing its theme.") from error


# 3D Holographic is both finishes at once: the holographic colours with the 3D
# bevels and the pointer tilt.
COMBINED_EFFECT = "3d-holographic"


def effect_parts(effect):
    """The single finishes an effect is made of."""
    return ("tilt", "holographic") if effect == COMBINED_EFFECT else (effect,)


def effect_classes(effect):
    """Style classes for a surface, so the CSS of every part applies."""
    return " ".join(f"darwin-effect-{part}" for part in effect_parts(effect))


def tilts(effect):
    return "tilt" in effect_parts(effect)


def dock_finish(effect):
    """The dockFinish() name in surface-effects.js; it draws one finish at a time."""
    return "holographic" if effect == COMBINED_EFFECT else effect


def effect_stylesheet(appearance, effect, surface):
    if effect == "glass":
        return ""
    return "".join("\n" + (appearance / f"{part}-{surface}.css").read_text()
                   for part in effect_parts(effect))


def prepare_firefox(changes, profile, appearance, effect="glass", palette=None):
    require_closed_firefox(profile)
    chrome = profile / "chrome"
    styles = (appearance / "firefox.css").read_text() + effect_stylesheet(appearance, effect, "firefox")
    if palette is not None:
        styles += firefox_css(palette)
    owned_file(changes, chrome / "darwin-glass.css", styles.encode())
    target = chrome / "userChrome.css"
    old, mode = capture_file(target)
    content = old or b""
    # Keep a UTF-8 BOM and a CSS @charset rule in their required positions.
    bom = b"\xef\xbb\xbf" if content.startswith(b"\xef\xbb\xbf") else b""
    content = content[len(bom):]
    charset = re.match(rb'@charset\s+["\'][^"\']+["\'];[^\S\r\n]*(?:\r?\n|$)', content)
    offset = charset.end() if charset else 0
    import_rule = b'/* Darwin Glass */\n@import url("darwin-glass.css");\n'
    plan_change(changes, target, old, mode, bom + content[:offset] + import_rule + content[offset:],
                undo=(import_rule, b""))

    target = profile / "user.js"
    old, mode = capture_file(target)
    pref_rule = b"\n// Darwin Glass\n" + FIREFOX_PREF + b"\n"
    plan_change(changes, target, old, mode, (old or b"") + pref_rule, undo=(pref_rule, b""))
    prefs, _ = capture_file(profile / "prefs.js")
    previous = FIREFOX_PREF_LINE.search(prefs or b"")
    return {"profile": str(profile), "preference": previous[1].decode() if previous else None}


def restore_firefox_preference(record):
    profile = Path(record["profile"])
    path = profile / "prefs.js"
    contents, mode = capture_file(path)
    if not contents:
        return
    own_value = FIREFOX_PREF_LINE.search(contents)
    previous = record["preference"]
    if not own_value or own_value[1] != b"true" or previous == "true":
        return
    replacement = FIREFOX_PREF.replace(b"true);", b"false);") + b"\n" if previous == "false" else b""
    atomic_write(path, FIREFOX_PREF_LINE.sub(replacement, contents, count=1), mode)


def gtk_style(appearance, accent, buttons, effect="glass"):
    accent_css = ACCENTS[accent][0]
    title_css = (appearance / f"{'traffic-lights' if buttons == 'traffic' else 'standard-controls'}.css").read_text()
    stylesheet = ((appearance / "gtk4.css").read_text().replace("@DARWIN_ACCENT@", accent_css)
                  .replace("@DARWIN_ON_ACCENT@", "#ffffff")
                  .replace("@DARWIN_BUTTONS@", title_css))
    return (stylesheet + effect_stylesheet(appearance, effect, "gtk4")).encode()


def append_css(path, css):
    with path.open("a", encoding="utf-8") as stream:
        stream.write("\n" + css)


def apply_gtk_palette(theme, palette, light, accent, toolkit):
    append_css(theme / "gtk.css", gtk_css(palette, light, accent, toolkit))
    dark = theme / "gtk-dark.css"
    if dark.is_file() and not dark.samefile(theme / "gtk.css"):
        append_css(dark, gtk_css(palette, False, accent, toolkit))


def copy_gtk(releases, target, license_file, palette=None, accent=None):
    target.mkdir()
    for color in ("Light", "Dark"):
        gtk = releases / f"MacTahoe-{color}" / "gtk-4.0"
        if not (gtk / "gtk.css").is_file():
            raise RuntimeError(f"MacTahoe {color} is missing its GTK4 stylesheet.")
        variant = target / color
        shutil.copytree(gtk, variant, symlinks=True)
        if palette is not None:
            apply_gtk_palette(variant, palette, color == "Light", accent, "gtk-4.0")
    shutil.copy2(license_file, target / "COPYING")


def prepend_gtk_theme(changes, target, *stylesheets):
    old, mode = capture_file(target)
    imports = ("/* Darwin Glass */\n" + "".join(
        f'@import url("{stylesheet}");\n' for stylesheet in stylesheets)).encode()
    plan_change(changes, target, old, mode, imports + (old or b""), undo=(imports, b""))


def prepare_gtk(changes, config, appearance, installed, args):
    gtk = config / "gtk-4.0"
    owned_file(changes, gtk / "darwin-glass.css", gtk_style(appearance, args.accent, args.controls, args.effect))
    selected = "Light" if args.light else "Dark"
    for name, color in (("gtk.css", selected), ("gtk-dark.css", "Dark")):
        prepend_gtk_theme(changes, gtk / name, (installed / color / "gtk.css").as_uri(),
                          "darwin-glass.css")


def flatpak_configs(home, run):
    if not shutil.which("flatpak"):
        return []
    try:
        listed = run("flatpak", "list", "--app", "--columns=application", capture=True)
    except subprocess.CalledProcessError:
        print("Could not list installed Flatpak apps.")
        return []
    app_ids = sorted({line.strip() for line in listed.splitlines()
                      if re.fullmatch(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_-]+){2,}", line.strip())})
    app_data = home / ".var/app"
    configs = []
    for app_id in app_ids:
        config = app_data / app_id / "config"
        directories = (app_data.parent, app_data, config.parent, config, config / "gtk-3.0", config / "gtk-4.0")
        if any(path.is_symlink() or (path.exists() and not path.is_dir()) for path in directories):
            print(f"Preserving custom GTK paths for {app_id}.")
            continue
        if os.path.lexists(config / FLATPAK_THEME_DIR):
            print(f"Preserving the existing theme directory for {app_id}.")
            continue
        try:
            for toolkit in ("gtk-3.0", "gtk-4.0"):
                for name in ("gtk.css", "gtk-dark.css"):
                    capture_file(config / toolkit / name)
        except RuntimeError as error:
            print(error)
            continue
        configs.append(config)
    return configs


def stage_flatpak_gtk(staged, releases, appearance, license_file, args):
    selected = "Light" if args.light else "Dark"
    for toolkit in ("gtk-3.0", "gtk-4.0"):
        for color in dict.fromkeys((selected, "Dark")):
            source = releases / f"MacTahoe-{color}" / toolkit
            if not (source / "gtk.css").is_file():
                raise RuntimeError(f"MacTahoe {color} is missing its {toolkit} stylesheet.")
            target = staged / toolkit / color
            shutil.copytree(source, target, symlinks=True)
            apply_gtk_palette(target, PALETTES[args.palette], color == "Light", ACCENTS[args.accent][0], toolkit)
    (staged / "darwin-glass.css").write_bytes(gtk_style(appearance, args.accent, args.controls, args.effect))
    shutil.copy2(license_file, staged / "COPYING")


def prepare_flatpak_gtk(changes, config, light):
    for toolkit in ("gtk-3.0", "gtk-4.0"):
        for name, color in (("gtk.css", "Light" if light else "Dark"), ("gtk-dark.css", "Dark")):
            styles = [f"../{FLATPAK_THEME_DIR}/{toolkit}/{color}/gtk.css"]
            if toolkit == "gtk-4.0":
                styles.append(f"../{FLATPAK_THEME_DIR}/darwin-glass.css")
            prepend_gtk_theme(changes, config / toolkit / name, *styles)


def prepare_qt_theme(changes, config, light):
    settings = config / "Kvantum/kvantum.kvconfig"
    environment = config / "environment.d/90-darwin-glass-qt.conf"
    current_style = os.environ.get("QT_STYLE_OVERRIDE")
    if current_style not in (None, "", "kvantum") or os.path.lexists(settings):
        print("Existing Qt appearance settings are active. Select MacTahoe in Kvantum Manager to switch.")
        return
    if environment.parent.is_symlink() or os.path.lexists(environment):
        print("Preserving the existing Qt session configuration.")
        return
    theme = "MacTahoe" if light else "MacTahoeDark"
    owned_file(changes, settings, f"[General]\ntheme={theme}\n".encode())
    owned_file(changes, environment, b"QT_STYLE_OVERRIDE=kvantum\n")


def apply_qt_palette(theme, palette):
    for name, light in (("MacTahoe.kvconfig", True), ("MacTahoeDark.kvconfig", False)):
        path = theme / name
        text = path.read_text()
        headings = re.search(r"(?ms)^\[GeneralColors\]\n(.*?)(?=^\[|\Z)", text)
        if not headings:
            raise RuntimeError(f"MacTahoe is missing the color table in {name}.")
        background = palette.light if light else palette.dark
        base = mix(background, "#ffffff", 0.52 if light else 0.04)
        values = {
            "window.color": background,
            "base.color": base,
            "alt.base.color": mix(base, palette.accent, 0.06 if light else 0.10),
            "highlight.color": palette.accent,
            "inactive.highlight.color": palette.accent,
            "highlight.text.color": "#ffffff",
            "inactive.highlight.text.color": "#ffffff",
            "link.color": palette.accent if light else palette.accent_dark,
        }
        colors = re.sub(r"(?m)^([\w.]+)=([^\n]*)",
                        lambda match: f"{match[1]}={values.get(match[1], match[2])}", headings[1])
        path.write_text(text[:headings.start(1)] + colors + text[headings.end(1):])


def icon_id_matches(app, name):
    # Launcher ids mix separators: github_desktop.desktop is GitHub Desktop.
    name = name.replace("_", "-")
    return re.search(r"(?<![a-z0-9])" + re.escape(app) + r"(?![a-z0-9])", name)


def desktop_files(folder):
    # A folder this account cannot list is skipped, not allowed to stop the install.
    try:
        return sorted(folder.glob("*.desktop"))
    except OSError:
        return []


def icon_overrides(changes, data, app_dirs, staged_icons, installed_icons):
    candidates = {}
    for folder in app_dirs:
        if not folder.is_dir():
            continue
        for path in desktop_files(folder):
            name = path.stem.casefold()
            if path.name in candidates or not any(icon_id_matches(app, name) for app in ICON_NAMES):
                continue
            # System candidates must be Snap exports. AppImages register per-user files.
            if folder != data / "applications" and "snapd" not in str(folder):
                continue
            candidates[path.name] = path

    for name, source in candidates.items():
        match = next(app for app in ICON_NAMES if icon_id_matches(app, source.stem.casefold()))
        relative = next((Path("apps/scalable") / icon for icon in ICON_NAMES[match]
                         if (staged_icons / "apps/scalable" / icon).is_file()), None)
        if relative is None:
            continue
        target = data / "applications" / name
        old, mode = capture_file(target)
        try:
            entry = old if old is not None else source.read_bytes()
        except OSError:
            continue
        content = entry.decode("utf-8")
        section = re.search(r"(?m)^\[Desktop Entry\]\s*\n(?P<body>.*?)(?=^\[|\Z)", content, re.S)
        if not section:
            continue
        body = section["body"]
        icon = "Icon=" + str(installed_icons / relative)
        if "\n" in icon:
            continue
        original_icon = re.search(r"(?m)^Icon=[^\r\n]*", body)
        if original_icon:
            body = body[:original_icon.start()] + icon + body[original_icon.end():]
            undo = (icon.encode(), original_icon[0].encode())
        else:
            body = icon + "\n" + body
            undo = ((icon + "\n").encode(), b"")
        updated = content[:section.start("body")] + body + content[section.end("body"):]
        plan_change(changes, target, old, mode, updated.encode(), undo=undo)


def desktop_dirs(data):
    system = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    return (data / "applications", Path("/var/lib/snapd/desktop/applications"),
            *(Path(path) / "applications" for path in system.split(":") if path))


def desktop_settings(run, data):
    schemas = set(run("gsettings", "list-schemas", capture=True).splitlines())
    relocatable = set(run("gsettings", "list-relocatable-schemas", capture=True).splitlines())
    values = {}
    if shutil.which("fc-match"):
        sans = run("fc-match", "--format=%{family}", "Inter", capture=True)
        if "Inter" in sans.split(","):
            values.update({
                DESKTOP + "interface/font-name": "Inter 11",
                DESKTOP + "interface/document-font-name": "Inter 11",
                DESKTOP + "wm/preferences/titlebar-font": "Inter Bold 11",
            })
    if "org.gnome.Ptyxis" in schemas and "org.gnome.Ptyxis.Profile" in relocatable:
        identifier = run("gsettings", "get", "org.gnome.Ptyxis",
                         "default-profile-uuid", capture=True).strip().strip("'")
        if re.fullmatch(r"[A-Fa-f0-9-]{32,36}", identifier):
            values[f"/org/gnome/Ptyxis/Profiles/{identifier}/opacity"] = 0.78
    if "org.gnome.Terminal.ProfilesList" in schemas and "org.gnome.Terminal.Legacy.Profile" in relocatable:
        identifier = run("gsettings", "get", "org.gnome.Terminal.ProfilesList",
                         "default", capture=True).strip().strip("'")
        if re.fullmatch(r"[A-Fa-f0-9-]{32,36}", identifier):
            base = f"/org/gnome/terminal/legacy/profiles:/:{identifier}/"
            keys = run("gsettings", "list-keys", "org.gnome.Terminal.Legacy.Profile:" + base,
                       capture=True).splitlines()
            if {"use-transparent-background", "background-transparency-percent"} <= set(keys):
                values[base + "use-transparent-background"] = True
                values[base + "background-transparency-percent"] = 22

    return values


def widget_settings(schema, weather_place=None):
    path = SHELL + "extensions/liquidglass-widgets/"
    keys = ElementTree.parse(schema).getroot().findall(".//key")
    enabled = {"timer-enabled", "music-enabled"}
    values = {path + key.attrib["name"]: key.attrib["name"] in enabled
              for key in keys if key.attrib["name"].endswith("-enabled") and key.attrib["type"] == "b"}
    if weather_place:
        # Weather is opt-in: it sends the place name to Open-Meteo. Latitude and
        # longitude both 0 tells the widget to look the place name up.
        values.update({
            path + "weather-enabled": True,
            path + "weather-location": weather_place,
            path + "weather-latitude": 0.0,
            path + "weather-longitude": 0.0,
        })
    return values


def rounded_settings():
    """macOS-style 25px window corners, including libadwaita/libhandy apps."""
    path = SHELL + "extensions/rounded-windows/"
    return {
        path + "corner-radius": 25,
        path + "skip-libadwaita-app": False,
        path + "skip-libhandy-app": False,
    }


def blur_settings(config, expanded=False):
    values = {}
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(config)
    path = SHELL + "extensions/blur-my-shell/"
    for key in ("pipelines", "settings-version"):
        values[path + key] = RawVariant(parser["blur-my-shell"][key])
    for area in ("overview", "appfolder", "panel", "dash-to-dock", "applications", "screenshot",
                 "lockscreen", "window-list", "coverflow-alt-tab", "popup"):
        # The expanded preset adds panel, window and popup glass; the default
        # preset deliberately leaves those off.
        values[path + area + "/blur"] = area in ("overview", "appfolder") or (
            expanded and area in ("panel", "applications", "popup"))
    values[path + "appfolder/pipeline"] = "pipeline_liquid_glass"
    values[path + "overview/pipeline"] = "pipeline_liquid_glass"
    # Turning a surface's glass on in settings should give the liquid-glass look, not plain blur.
    for area in ("panel", "dash-to-dock", "applications", "popup"):
        values[path + area + "/pipeline"] = "pipeline_liquid_glass"
    return values


def expand_dock(extension, appearance, replace_once, dock_path=None, extension_root=None):
    root = extension_root or extension
    shutil.copy2(appearance / "app-grid.svg", root / "darwin-app-grid.svg")
    path = dock_path or extension / "modules/dock.js"
    replace_once(path, "const items = favCount + runningCount + rightCount;",
                 "const items = favCount + runningCount + rightCount + 1;")
    replace_once(path, "        for (const app of favs) {",
                 """        const grid = new St.Button({
            style_class: 'gg-dock-item',
            reactive: true,
            can_focus: true,
            track_hover: true,
            accessible_name: 'Show Applications',
            child: new St.Icon({
                gicon: new Gio.FileIcon({file: Gio.File.new_for_path(
                    GLib.build_filenamev([this._core._extension.path, 'darwin-app-grid.svg']))}),
                icon_size: this._effectiveIconSize,
                style_class: 'gg-dock-icon',
            }),
        });
        grid.connect('notify::hover', () => {
            if (grid.hover)
                this._showDashLabel(grid, [], 'Show Applications');
            else
                this._hideDashLabel();
        });
        grid.connect('clicked', () => Main.overview.showApps());
        this._box.add_child(grid);

        for (const app of favs) {""")


PANEL_HIDE = """                this._hiddenPanelExtras.push({actor, box, index});
"""
# Another extension can destroy a top bar item while Golden Gate holds it out of the
# panel. Putting a destroyed actor back crashed GNOME Shell with signal 11 (a crash,
# not an exception, so the upstream try/catch could not stop it).
PANEL_HIDE_TRACKED = """                const entry = {actor, box, index, gone: false, destroyId: 0};
                try {
                    entry.destroyId = actor.connect('destroy', () => {
                        entry.gone = true;
                    });
                } catch (_e) {}
                this._hiddenPanelExtras.push(entry);
"""
PANEL_RESTORE = """        for (const {actor, box, index} of this._hiddenPanelExtras) {
            try {
                box.insert_child_at_index(actor,"""
PANEL_RESTORE_SAFE = """        for (const entry of this._hiddenPanelExtras) {
            const {actor, box, index} = entry;
            // Skip items that were destroyed, or put back by their own extension.
            if (entry.gone)
                continue;
            try {
                if (entry.destroyId)
                    actor.disconnect(entry.destroyId);
            } catch (_e) {}
            if (actor.get_parent?.()) {
                actor.show?.();
                continue;
            }
            try {
                box.insert_child_at_index(actor,"""


def stage_safe_panel_restore(extension, replace_once):
    """Golden Gate gives hidden top bar items back on disable; skip any that were destroyed."""
    topbar = extension / "modules" / "topbar.js"
    replace_once(topbar, PANEL_HIDE, PANEL_HIDE_TRACKED)
    replace_once(topbar, PANEL_RESTORE, PANEL_RESTORE_SAFE)


def stage_battery_percentage(extension, replace_once):
    """Show GNOME's battery percentage beside Golden Gate's battery icon.

    Golden Gate hides GNOME's own status indicators, which hold the percentage
    text, and mirrors only the icon. This copies the text and its visibility,
    so Settings > Power > Show Battery Percentage works again.
    """
    path = extension / "modules/topbar.js"
    replace_once(path, "        this._batteryButton.add_child(this._batteryIcon);\n",
                 """        // A panel button lays out one child, so the icon and percentage share a box.
        this._darwinBatteryBox = new St.BoxLayout({style_class: 'darwin-battery-box'});
        this._darwinBatteryBox.add_child(this._batteryIcon);
        this._darwinBatteryLabel = new St.Label({
            style_class: 'darwin-battery-percentage',
            style: 'margin-left: 4px;',
            y_align: Clutter.ActorAlign.CENTER,
            visible: false,
        });
        this._darwinBatteryBox.add_child(this._darwinBatteryLabel);
        this._batteryButton.add_child(this._darwinBatteryBox);
""")
    replace_once(path, "            this._batteryIcon, this._batteryButton);\n    }\n",
                 """            this._batteryIcon, this._batteryButton);
        this._darwinBindBatteryPercentage(quick._system?._percentageLabel);
    }

    _darwinBindBatteryPercentage(source) {
        const label = this._darwinBatteryLabel;
        if (!source || !label)
            return;
        const existing = this._statusIconBindings.get('battery-percentage');
        if (existing?.source === source)
            return;
        if (existing)
            this._disconnectSignals(existing.signals);
        const signals = [];
        const sync = () => {
            try {
                label.text = source.text ?? '';
                label.visible = !!source.visible && label.text !== '';
            } catch (_e) {}
        };
        sync();
        for (const property of ['text', 'visible'])
            this._connect(source, `notify::${property}`, sync, signals);
        this._statusIconBindings.set('battery-percentage', {source, signals});
    }
""")
    replace_once(path, "this._wifiIcon = this._batteryIcon = null;",
                 "this._wifiIcon = this._batteryIcon = this._darwinBatteryLabel = this._darwinBatteryBox = null;")


def stage_golden_dock_interactions(extension, root, replace_once, dock_path=None):
    path = dock_path or extension / "modules/dock.js"
    # GNOME Shell 50 removed affectsInputRegion from addChrome and rejects it
    # ("Unrecognized parameter"), so the dock would fail to start. Chrome actors
    # are in the input region anyway.
    replace_once(path, "            affectsInputRegion: true,\n            trackFullscreen: false,",
                 "            trackFullscreen: false,")
    replace_once(path, "addChrome(popup, {affectsInputRegion: true, trackFullscreen: true});",
                 "addChrome(popup, {trackFullscreen: true});")
    shutil.copy2(root / "integrations/dock-magnification.js", path.with_name("darwin-dock-magnification.js"))
    shutil.copy2(root / "integrations/dock-recent-apps.js", path.with_name("darwin-dock-recent-apps.js"))
    replace_once(path, "import {GGMinimizeEffects} from '../lib/minimizeEffects.js';",
                 """import {AppMenu} from 'resource:///org/gnome/shell/ui/appMenu.js';
import {PopupMenuManager} from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {dockMagnification} from './darwin-dock-magnification.js';
import {recentDockApps} from './darwin-dock-recent-apps.js';
import {GGMinimizeEffects} from '../lib/minimizeEffects.js';""")
    replace_once(path, "        this._connect(this._appSystem, 'app-state-changed', () => {",
                 "        this._connect(this._appSystem, 'app-state-changed', (_system, app) => {\n            this._recordRecentApp(app);")
    replace_once(path, "        const pos = this._getString('dock-position', 'bottom');\n        const vertical = pos === 'left' || pos === 'right';\n        this._effectiveIconSize = this._computeEffectiveIconSize(favs.length, running.length, vertical);",
                 "        const recent = this._recentApps(favs, running);\n        const pos = this._getString('dock-position', 'bottom');\n        const vertical = pos === 'left' || pos === 'right';\n        this._effectiveIconSize = this._computeEffectiveIconSize(favs.length, running.length + recent.length, vertical);")
    replace_once(path, "        if (favs.length > 0 && running.length > 0)",
                 "        if (favs.length > 0 && (running.length > 0 || recent.length > 0))")
    replace_once(path, "        const rightItems = this._buildRightSection(vertical);\n        if (rightItems.length > 0 && (favs.length > 0 || running.length > 0))",
                 """        if (running.length > 0 && recent.length > 0)
            this._box.add_child(this._createSeparator(vertical));
        for (const app of recent) {
            const {btn, indicator} = this._createAppButton(app);
            this._box.add_child(btn);
            this._items.set(app.get_id(), {app, btn, indicator});
        }

        const rightItems = this._buildRightSection(vertical);
        if (rightItems.length > 0 && (favs.length > 0 || running.length > 0 || recent.length > 0))""")
    replace_once(path, "    _syncRunningApps() {", """    _recordRecentApp(app) {
        if (!app || app.get_state() !== Shell.AppState.RUNNING)
            return;
        const id = app.get_id();
        if (!id)
            return;
        const ids = this._getStrv('dock-recent-apps', []);
        const updated = [id, ...ids.filter(previous => previous !== id)].slice(0, 12);
        try { this._settings()?.set_strv('dock-recent-apps', updated); } catch (_e) {}
    }

    _recentApps(favs, running) {
        const favorites = new Set(favs.map(app => app.get_id()));
        const runningIds = new Set(running.map(app => app.get_id()));
        return recentDockApps(this._getStrv('dock-recent-apps', []),
            favorites, runningIds, id => this._appSystem.lookup_app(id));
    }

    _syncRunningApps() {""")
    replace_once(path, "        const expected = [...favs, ...running].map(a => a.get_id());",
                 "        const expected = [...favs, ...running, ...this._recentApps(favs, running)].map(a => a.get_id());")
    replace_once(path, "        this._box.destroy_all_children();",
                 "        this._darwinMagnifiedItems = null;\n        this._box.destroy_all_children();")
    replace_once(path, "        const [sx] = anchor.get_transformed_position();",
                 """        const [sx] = anchor.get_transformed_position();
        const hoverOffset = anchor.get_child?.()?.translation_x ?? 0;""")
    replace_once(path, "Math.round(sx + (aw - w) / 2)",
                 "Math.round(sx + hoverOffset + (aw - w) / 2)")
    source = path.read_text()
    start = source.index("    _updateMagnification() {")
    end = source.index("    _syncDodge() {", start)
    replace_once(path, source[start:end],
                 """    _updateMagnification() {
        if (!this._enabled || !this._box)
            return;

        const peak = Math.max(1, Math.min(2.5, this._getDouble('dock-magnification', 1.45)));
        if (!St.Settings.get().enable_animations || this._getString('animation-profile', 'dynamic') === 'none' ||
            peak <= 1.01) {
            this._resetMagnification();
            return;
        }

        const [px, py] = global.get_pointer();
        const [x, y] = this._box.get_transformed_position();
        const [width, height] = this._box.get_transformed_size();
        if (!(px >= x && px <= x + width && py >= y && py <= y + height)) {
            this._resetMagnification();
            return;
        }

        const position = this._getString('dock-position', 'bottom');
        const vertical = position === 'left' || position === 'right';
        const items = this._box.get_children()
            .filter(button => button.has_style_class_name?.('gg-dock-item') && button.get_child?.())
            .map(button => {
                const [bx, by] = button.get_transformed_position();
                const [bw, bh] = button.get_transformed_size();
                return {visual: button.get_child(), center: vertical ? by + bh / 2 : bx + bw / 2};
            })
            .filter(item => Number.isFinite(item.center));
        const iconSize = this._effectiveIconSize || 48;
        const motion = dockMagnification(items.map(item => item.center), vertical ? py : px, iconSize, peak);
        this._darwinMagnifiedItems = items;
        items.forEach(({visual}, index) => {
            const {scale, spread, lift} = motion[index];
            visual.remove_transition('scale-x');
            visual.remove_transition('scale-y');
            visual.remove_transition('translation-x');
            visual.remove_transition('translation-y');
            visual.set_pivot_point(vertical ? (position === 'left' ? 0 : 1) : 0.5, vertical ? 0.5 : 1);
            visual.set_scale(scale, scale);
            visual.translation_x = vertical ? lift * (position === 'left' ? 1 : -1) : spread;
            visual.translation_y = vertical ? spread : -lift;
        });
    }

    _resetMagnification() {
        const items = this._darwinMagnifiedItems ?? [];
        this._darwinMagnifiedItems = null;
        for (const {visual} of items) {
            visual.ease({
                scale_x: 1, scale_y: 1, translation_x: 0, translation_y: 0,
                duration: St.Settings.get().enable_animations ? 150 : 0,
                mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            });
        }
    }

""")
    replace_once(path, """        btn.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === 3) {
                // Right click - for MVP, just activate/focus
                this._activateApp(app);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });""",
                 """        let menu = null;
        btn.connect('button-press-event', (_actor, event) => {
            if (event.get_button() !== Clutter.BUTTON_SECONDARY)
                return Clutter.EVENT_PROPAGATE;
            this._hideDashLabel(true);
            this._resetMagnification();
            if (!menu) {
                menu = new AppMenu(btn, St.Side.TOP, {favoritesSection: true, showSingleWindows: true});
                Main.uiGroup.add_child(menu.actor);
                menu.actor.hide();
                const manager = new PopupMenuManager(btn);
                manager.addMenu(menu);
                menu.setApp(app);
            }
            menu.open();
            return Clutter.EVENT_STOP;
        });
        btn.connect('destroy', () => menu?.destroy());""")
    replace_once(path, """    _activateApp(app) {
        if (!app)
            return;
        const windows = app.get_windows();
        const focused = this._tracker.focus_app === app;
        if (focused && windows.length > 0) {
            // Simple toggle: minimize if focused (MVP behavior)
            windows[0].minimize();
            return;
        }
        if (windows.length > 0) {
            Main.activateWindow(windows[0]);
            return;
        }
        app.activate();
    }""", """    _activateApp(app) {
        if (!app)
            return;
        const windows = app.get_windows();
        if (windows.length === 0) {
            app.activate();
            return;
        }
        // macOS Dock clicks activate an app; they do not minimize a focused
        // window. Prefer the focused window, then a visible one, and restore a
        // minimized window when every window of the app is minimized.
        const focused = global.display.focus_window;
        const win = windows.includes(focused) ? focused :
            (windows.find(window => !window.minimized) ?? windows[0]);
        if (win.minimized)
            win.unminimize();
        Main.activateWindow(win);
    }""")
    _stage_golden_favorite_drag(path, root, replace_once)


def _stage_golden_favorite_drag(path, root, replace_once):
    """Add GNOME Shell's native app drag protocol to the single dock actor."""
    shutil.copy2(root / "integrations/dock-favorites.js", path.with_name("darwin-dock-favorites.js"))
    replace_once(path, "import * as AppFavorites from 'resource:///org/gnome/shell/ui/appFavorites.js';",
                 """import * as AppDisplay from 'resource:///org/gnome/shell/ui/appDisplay.js';
import * as DND from 'resource:///org/gnome/shell/ui/dnd.js';
import * as AppFavorites from 'resource:///org/gnome/shell/ui/appFavorites.js';
import {favoriteDropPosition} from './darwin-dock-favorites.js';""")
    replace_once(path, "        this._container.set_child(this._box);",
                 "        this._container.set_child(this._box);\n        this._box._delegate = this;")
    replace_once(path, "        btn.connect('destroy', () => menu?.destroy());",
                 """        btn.connect('destroy', () => menu?.destroy());
        btn._delegate = {
            app,
            dock: this,
            getDragActor: () => app.create_icon_texture(iconSize),
            getDragActorSource: () => btn,
        };
        btn._draggable = DND.makeDraggable(btn, {timeoutThreshold: 200});
        btn._draggable.connect('drag-begin', () => {
            this._hideDashLabel(true);
            this._resetMagnification();
        });
        btn.connect('destroy', () => {
            btn._delegate = null;
            btn._draggable = null;
        });""")
    replace_once(path, "    _createSeparator(vertical) {", """    _favoriteDragApp(source) {
        if (source?.dock === this || source instanceof AppDisplay.AppIcon)
            return source.app;
        return null;
    }

    _favoriteDropPosition(x, y, app) {
        const favs = this._appFavorites.getFavorites();
        const vertical = ['left', 'right'].includes(this._getString('dock-position', 'bottom'));
        const centers = favs.map(favorite => {
            const allocation = this._items.get(favorite.get_id())?.btn?.get_allocation_box();
            return allocation ? (vertical
                ? (allocation.y1 + allocation.y2) / 2
                : (allocation.x1 + allocation.x2) / 2) : NaN;
        }).filter(Number.isFinite);
        return favoriteDropPosition(centers, vertical ? y : x,
            favs.findIndex(favorite => favorite.get_id() === app.get_id()));
    }

    handleDragOver(source, actor, x, y, time) {
        const app = this._favoriteDragApp(source);
        if (!app || app.is_window_backed() || !global.settings.is_writable('favorite-apps'))
            return DND.DragMotionResult.NO_DROP;
        return DND.DragMotionResult.MOVE_DROP;
    }

    acceptDrop(source, actor, x, y, time) {
        const app = this._favoriteDragApp(source);
        if (!app || app.is_window_backed() || !global.settings.is_writable('favorite-apps'))
            return false;
        const id = app.get_id();
        const current = this._appFavorites.getFavorites();
        const previous = current.findIndex(favorite => favorite.get_id() === id);
        const target = this._favoriteDropPosition(x, y, app);
        if (previous === target)
            return true;
        global.compositor.get_laters().add(Meta.LaterType.BEFORE_REDRAW, () => {
            if (previous >= 0)
                this._appFavorites.moveFavoriteToPos(id, target);
            else
                this._appFavorites.addFavoriteAtPos(id, target);
            return GLib.SOURCE_REMOVE;
        });
        return true;
    }

    _createSeparator(vertical) {""")


def stage_tahoe_dock_effects(extension, root, effect, reduced_motion, replace_once):
    for name in ("surface-effects.js", "tahoe-dock-health.js", "tahoe-dock-options.js"):
        shutil.copy2(root / "integrations" / name, extension / f"darwin-{name}")
    shutil.copy2(root / "appearance/app-grid.svg", extension / "darwin-app-grid.svg")
    extension_js = extension / "extension.js"
    for path in (extension_js, extension / "prefs.js"):
        source = path.read_text()
        path.write_text(source.replace(".config/d2da/", ".config/darwin-glass-tahoe-dock/"))
    replace_once(extension_js, "export default class Dash2DockLiteExt extends Extension {",
                 """import {dockFinish} from './darwin-surface-effects.js';
import {tahoeDockHealth} from './darwin-tahoe-dock-health.js';
import {syncMonitorDocks} from './darwin-tahoe-dock-options.js';

export default class Dash2DockLiteExt extends Extension {
  darwinDockReady() {
    return tahoeDockHealth.ready(this);
  }

  darwinSuspendDock() {
    tahoeDockHealth.suspend(this);
  }""")
    replace_once(extension_js, "  createDock() {\n    let d = new Dock({ extension: this });",
                 """  createDock(monitorIndex = null, config = null) {
    const d = new Dock({ extension: this });
    if (monitorIndex !== null) d._monitorIndex = monitorIndex;
    if (config) d._config = config;""")
    replace_once(extension_js, "  enable() {",
                 """  enable() {
    this.darwinDockFailed = false;
    this.darwinDockSuspended = false;""")
    replace_once(extension_js, """    d.dock();
    this.dock = d;
    this.docks.push(this.dock);""",
                 """    this.dock = d;
    this.docks.push(d);
    d.dock();""")
    replace_once(extension_js, "  createTheDocks() {",
                 """  createTheDocks() {
    if (this.darwinDockSuspended) return;
""")
    source = extension_js.read_text()
    start = source.index("    if (this._config.docks) {")
    stop = source.index("    // only one dock", start)
    replace_once(extension_js, source[start:stop],
                 """    if (Array.isArray(this._config?.docks)) {
      syncMonitorDocks(this, Main.layoutManager.monitors, this._config.docks);
      return;
    }

""")
    replace_once(extension_js, """      if (count != this.docks.length) {
        this.destroyDocks();
      }

      for (let i = 0; i < count; i++) {
        let d = this.createDock();
        d._monitorIndex = i;
      }""",
                 """      if (count === this.docks.length) return;
      this.destroyDocks();
      for (let i = 0; i < count; i++) {
        this.createDock(i);
      }""")
    replace_once(extension_js, "    this.docks = [];\n  }\n\n  recreateAllDocks",
                 "    this.docks = [];\n    this.listeners = [this.services];\n  }\n\n  recreateAllDocks")
    replace_once(extension_js, "    this._loadConfig();", "    const configLoaded = this._loadConfig();")
    replace_once(extension_js, """    this._loTimer.runOnce(() => {
      this.startUp();
    }, 250);""",
                 """    const startupTimer = this._loTimer;
    configLoaded.catch(error => console.warn('Darwin Glass could not load Tahoe dock settings:', error))
      .then(() => {
        if (this._loTimer === startupTimer && !this.darwinDockSuspended)
          startupTimer.runOnce(() => this.startUp(), 250);
      });""")
    replace_once(extension_js, "        this._config = JSON.parse(contents);",
                 """        const config = JSON.parse(contents);
        if (config && typeof config === 'object' && !Array.isArray(config))
          this._config = config;""")
    replace_once(extension_js, "  _onOverviewShowing() {",
                 """  _onOverviewShowing() {
    if (this.darwinDockSuspended) return;""")
    replace_once(extension_js, """  _onOverviewHidden() {
    //Main.overview.dash.set_height(1);
    this._inOverview = false;""",
                 """  _onOverviewHidden() {
    if (this.darwinDockSuspended) return;
    this._inOverview = false;
    if (!this.autohide_dash) {
      this.docks.forEach(dock => dock.slideIn());
      this.animate({refresh: true});
    }""")
    replace_once(extension_js, "    this._backgroundStyle = `${border_style} ${panel_borders}`;",
                 f"""    this._backgroundStyle = `${{border_style}} ${{panel_borders}}`;
    this._darwinHoverStyle = null;
    if (!this.panel_mode) {{
      const [r, g, b, opacity] = this.background_color;
      const colors = [r, g, b].map(value => Math.round(value * 255));
      const base = border_style.replace(' !important', '');
      this._backgroundStyle = base + dockFinish('{dock_finish(effect)}', colors, opacity);
      if ('{dock_finish(effect)}' === 'holographic')
        this._darwinHoverStyle = base + dockFinish('holographic', colors, opacity, true);
    }}""")
    dock_js = extension / "dock.js"
    # dock.js does not import GLib upstream; the Downloads patch below needs it.
    replace_once(dock_js, "import { Animator } from './animator.js';",
                 "import { Animator } from './animator.js';\n"
                 "import GLib from 'gi://GLib';\n"
                 "import {specialFolder} from './darwin-tahoe-dock-options.js';")
    replace_once(dock_js, "folder: Gio.File.new_for_path('Downloads').get_path(),",
                 "folder: specialFolder(GLib.UserDirectory.DIRECTORY_DOWNLOAD, 'Downloads'),")
    replace_once(dock_js, "          let icon = this.dash._showAppsIcon._icon;",
                 """          let icon = this.dash._showAppsIcon._icon;
          this._darwinAppGridIcon ??= new Gio.FileIcon({file: this.extension.dir.get_child('darwin-app-grid.svg')});
          icon.gicon = this._darwinAppGridIcon;""")
    replace_once(dock_js, "      this._monitorIndex = this.extension._queryDisplay(this._monitorIndex);",
                 """      if (!this._config)
        this._monitorIndex = this.extension._queryDisplay(this._monitorIndex);""")
    replace_once(dock_js, "      this.animator.animate(dt);",
                 """      if (this.extension.darwinDockFailed) return;
      try {
        this.animator.animate(dt);
      } catch (error) {
        this.extension.darwinDockFailed = true;
        console.error('Darwin Glass: Tahoe dock animation failed', error);
        return;
      }""")
    animator = extension / "animator.js"
    replace_once(animator, "    let noAnimation = !dock.extension.animate_icons_unmute;",
                 """    let noAnimation = !dock.extension.animate_icons_unmute ||
      !St.Settings.get().enable_animations;""")
    replace_once(animator, "      dock._background.style = dock.extension._backgroundStyle;",
                 """      const focusedStyle = nearestIcon && St.Settings.get().enable_animations
        ? dock.extension._darwinHoverStyle : null;
      const style = focusedStyle ?? dock.extension._backgroundStyle;
      if (dock._background.style !== style)
        dock._background.style = style;""")
    if tilts(effect) and not reduced_motion:
        replace_once(animator, "import St from 'gi://St';",
                     "import St from 'gi://St';\nimport {tiltDockIcon} from './darwin-surface-effects.js';")
        replace_once(animator, "        let renderer = icon._renderer;",
                     """        let renderer = icon._renderer;
        tiltDockIcon(renderer, icon, pointer, nearestIcon === icon &&
          St.Settings.get().enable_animations);""")
        replace_once(animator, TAHOE_RENDERER_POSITION, TAHOE_RENDERER_POSITION_PIVOTED)
    stage_tahoe_launchers(extension / "services.js", replace_once)


# The dock draws each icon as a larger picture shrunk from its top-left corner.
# tiltDockIcon moves the picture's pivot to its centre so the tilt turns around the
# middle, and Clutter scales around the same pivot. Without this, every icon slid down
# and right after the first hover and sank out of the glass bar.
TAHOE_RENDERER_POSITION = """            renderer.set_position(
              p[0] + adjustX + icon._icon.translationX - renderOffset[0],
              ry
            );
"""
TAHOE_RENDERER_POSITION_PIVOTED = TAHOE_RENDERER_POSITION + """            {
              const [pivotX, pivotY] = renderer.get_pivot_point();
              const shrink = baseSize * (1 - scaleToTarget);
              if (pivotX || pivotY)
                renderer.set_position(renderer.x - shrink * pivotX, renderer.y - shrink * pivotY);
            }
"""


def stage_tahoe_launchers(path, replace_once):
    replace_once(path, "import GLib from 'gi://GLib';",
                 "import GLib from 'gi://GLib';\n"
                 "import {folderLauncher, specialFolder} from './darwin-tahoe-dock-options.js';")
    replace_once(path, "this._downloadsDir = Gio.File.new_for_path('Downloads');",
                 """this._downloadsDir = Gio.File.new_for_path(
        specialFolder(GLib.UserDirectory.DIRECTORY_DOWNLOAD, 'Downloads'));""")
    source = path.read_text()
    start = source.index("    let open_app", source.index("  setupTrashIcon() {"))
    stop = source.index("    let content =", start)
    replace_once(path, source[start:stop],
                 "    const open_app = 'gio open';\n    const trash_action = 'gio trash --empty';\n\n")
    replace_once(path, "Exec=${trash_action}\\nTerminal=true\\n", "Exec=${trash_action}\\n")
    replace_once(path, "    let extension_path = this.extension.path;\n    let appname = `trash-dash2dock-lite.desktop`;",
                 "    let appname = `trash-dash2dock-lite.desktop`;")
    replace_once(path, "    // expand\n    let full_path = Gio.file_new_for_path(path).get_path();\n"
                 "    let extension_path = this.extension.path;\n", "")
    replace_once(path, "    // let open_app = 'xdg-open';\n    let open_app = 'nautilus --select';\n\n", "")
    replace_once(path, "Exec=${open_app} ${full_path}", "Exec=${folderLauncher(path)}")
    for name, directory in (("Downloads", "DOWNLOAD"), ("Documents", "DOCUMENTS")):
        replace_once(path, f"      '{name}'\n    );",
                     f"      specialFolder(GLib.UserDirectory.DIRECTORY_{directory}, '{name}')\n    );")
    apps = path.parent / "apps"
    replace_once(apps / "empty-trash.sh", "rm -rf ~/.local/share/Trash/*", "exec gio trash --empty")
    replace_once(apps / "trash-dash2dock-lite.desktop",
                 "Exec={extension_path}/dash2dock-lite@icedman.github.com/apps/empty-trash.sh\nTerminal=true",
                 "Exec=gio trash --empty")


def translate_panel_labels(path):
    labels = {
        "Caméra": "Camera",
        "Localisation": "Location",
        "Partage": "Sharing",
        "Accès récent": "Recent Access",
        "Précédent": "Previous",
        "Lecture / Pause": "Play / Pause",
        "Suivant": "Next",
        "Recopie d’écran": "Screen Mirroring",
        "Organisation des fenêtres": "Window Layout",
        "Concentration": "Do Not Disturb",
        "Concentration — options": "Do Not Disturb Options",
        "Désactivée": "Off",
        "Activée": "On",
        "Accessibilité": "Accessibility",
        "Mode sombre": "Dark Mode",
        "Bureau": "Desktop",
        "À propos de ce système": "About This System",
        "Réglages système": "System Settings",
        "Verrouiller": "Lock Screen",
        "Redémarrer": "Restart",
        "Éteindre": "Power Off",
        "À propos de ${name}": "About ${name}",
        "Masquer": "Hide",
        "Quitter": "Quit",
        "Réglages Wi-Fi": "Wi-Fi Settings",
        "Centre de contrôle": "Quick Settings",
        "Réglages d'alimentation": "Power Settings",
    }
    source = path.read_text()
    for french, english in labels.items():
        for quote in ("'", '"', "`"):
            source = source.replace(f"{quote}{french}{quote}", f"{quote}{english}{quote}")
    path.write_text(source)


def polish_quick_settings(extension, root, replace_once):
    path = extension / "modules/topbar.js"

    def replace_section(start, end, replacement):
        source = path.read_text()
        first = source.index(start)
        replace_once(path, source[first:source.index(end, first)], replacement)

    replace_once(path, "import Clutter from 'gi://Clutter';",
                 """import Clutter from 'gi://Clutter';
import {mountSlider} from './darwin-quick-settings.js';""")
    replace_once(path, "style_class: 'gg-cc-root',",
                 "style_class: 'gg-cc-root darwin-quick-settings',")
    replace_section("    _ccFindItem(items, regex) {", "    _ccPrivacyPill(quick) {", "")
    replace_section("    _ccSliderTile(item,", "    /**\n     * Replace the native quick-settings grid", "")
    replace_section("        const main = new St.BoxLayout({\n            style_class: 'gg-cc-main',",
                    "        const networkItems", """        const connectivityLayout = new Clutter.GridLayout({
            column_homogeneous: true,
            column_spacing: 8,
        });
        const connectivity = new St.Widget({
            style_class: 'darwin-connectivity',
            layout_manager: connectivityLayout,
            x_expand: true,
        });
""")
    replace_once(path, """        left.add_child(this._ccStatusPill({
            item: wifiItem,""", """        const wifi = this._ccStatusPill({
            item: wifiItem,""")
    replace_once(path, """            panel: 'wifi',
        }));""", """            panel: 'wifi',
        });""")
    replace_once(path, """        const btItem = this._ccFindItem(quick._bluetooth?.quickSettingsItems,
            /bluetooth|blueetooth/i);
        left.add_child(this._ccStatusPill({
            item: btItem,""", """        const btItem = quick._bluetooth?.quickSettingsItems?.[0];
        const bluetooth = this._ccStatusPill({
            item: btItem,""")
    replace_once(path, """            subtitleOf: item => item.checked ? 'On' : 'Off',
            fallbackSubtitle: 'On',""", """            subtitleOf: item => item.checked ? item.subtitle || 'On' : 'Off',
            fallbackSubtitle: 'Unavailable',""")
    replace_section("            panel: 'bluetooth',\n", "        const utilities", """            panel: 'bluetooth',
        });
        wifi.x_expand = bluetooth.x_expand = true;
        connectivityLayout.attach(wifi, 0, 0, 1, 1);
        connectivityLayout.attach(bluetooth, 1, 0, 1, 1);
        root.add_child(connectivity);

        const sliders = new St.BoxLayout({
            style_class: 'darwin-slider-rows',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });
        for (const item of [
            quick._volumeOutput?.quickSettingsItems?.[0],
            quick._brightness?.quickSettingsItems?.[0],
        ]) {
            const restore = mountSlider(item, sliders);
            if (restore)
                this._controlNativeItems.push(restore);
        }
        if (this._controlNativeItems.length)
            root.add_child(sliders);
        else
            sliders.destroy();

        root.add_child(this._ccPill({
            icon: 'multimedia-share-symbolic',
            title: 'Sharing',
            subtitle: 'GNOME Settings',
            onClick: () => this._spawn('gnome-control-center sharing'),
        }).button);
        root.add_child(this._ccMediaTile());

""")
    replace_section("        // Reparent native GNOME items back into their grid",
                    "        if (this._controlRoot && this._controlHost)", """        for (const restore of this._controlNativeItems.reverse())
            restore();
        this._controlNativeItems = [];

""")
    replace_once(path, "        this._hiddenMenuButtons = [];\n", "")
    shutil.copy2(root / "integrations/quick-settings.js", path.with_name("darwin-quick-settings.js"))
    with (extension / "stylesheet.css").open("a") as stream:
        stream.write("\n" + (root / "appearance/quick-settings.css").read_text())


def append_surface_styles(extension, root):
    append_css(extension / "stylesheet.css", (root / "appearance/surface-effects.css").read_text())


def stage_shell_palette(extension, palette, surface):
    append_css(extension / "stylesheet.css", shell_css(palette, surface))


def stage_panel_palette(extension, palette, replace_once):
    path = extension / "modules/topbar.js"
    replace_once(path, """        // Warm translucent brown sampled from the supplied macOS wallpaper
        // strip (#795841 -> #6B5543), with a darker warm state for solid mode.
        const startColor = this._solid ? '46,34,28' : '121,88,65';
        const endColor = this._solid ? '28,21,18' : '107,85,67';""",
                 f"""        const startColor = this._solid ? '{rgb_css(mix(palette.dark, palette.light, 0.07))}'
            : '{rgb_css(mix(palette.dark, palette.accent_dark, 0.24))}';
        const endColor = this._solid ? '{rgb_css(palette.dark)}'
            : '{rgb_css(mix(palette.dark, palette.accent_dark, 0.12))}';""")
    stage_shell_palette(extension, palette, "panel")


def stage_surface_effect(extension, root, effect, reduced_motion, replace_once):
    topbar = extension / "modules/topbar.js"
    dock = extension / "modules/dock.js"
    shutil.copy2(root / "integrations/surface-effects.js", dock.with_name("darwin-surface-effects.js"))
    append_surface_styles(extension, root)
    replace_once(topbar, "style_class: 'gg-cc-root darwin-quick-settings',",
                 f"style_class: 'gg-cc-root darwin-quick-settings {effect_classes(effect)}',")
    replace_once(dock, "style_class: 'gg-dock',",
                 f"style_class: 'gg-dock {effect_classes(effect)}',")
    replace_once(dock, "import {GGMinimizeEffects} from '../lib/minimizeEffects.js';",
                 """import {GGMinimizeEffects} from '../lib/minimizeEffects.js';
import {dockFinish} from './darwin-surface-effects.js';""")
    replace_once(dock, """                `padding: ${paddingY}px ${paddingX}px;`
            );
            return;""", f"""                `padding: ${{paddingY}}px ${{paddingX}}px;` +
                dockFinish('{dock_finish(effect)}', [r, g, b], a, this._glassHover && St.Settings.get().enable_animations)
            );
            return;""")
    if tilts(effect) and not reduced_motion:
        replace_once(topbar, "import {mountSlider} from './darwin-quick-settings.js';",
                     """import {mountSlider} from './darwin-quick-settings.js';
import {attachTilt} from './darwin-surface-effects.js';""")
        replace_once(topbar, """        button.set_child(box);
        if (onClick)""", """        button.set_child(box);
        attachTilt(button, box);
        if (onClick)""")
        replace_once(dock, "import {dockFinish} from './darwin-surface-effects.js';",
                     "import {attachTilt, dockFinish} from './darwin-surface-effects.js';")
        replace_once(dock, "        btn.set_child(wrapper);\n\n        btn.set_pivot_point(0.5, 1.0);",
                     """        btn.set_child(wrapper);
        attachTilt(btn, icon);

        btn.set_pivot_point(0.5, 1.0);""")
        replace_once(dock, "        btn.set_child(inner);\n        btn.set_pivot_point(0.5, 1.0);",
                     """        btn.set_child(inner);
        attachTilt(btn, icon);
        btn.set_pivot_point(0.5, 1.0);""")


def expand_panel(extension, replace_once):
    path = extension / "modules/topbar.js"
    replace_once(path, "this._appLabel.text = app?.get_name?.() ?? idleLabel;",
                 """this._appLabel.text = app?.get_id?.() === 'org.gnome.Nautilus.desktop'
            ? 'Finder'
            : app?.get_name?.() ?? idleLabel;""")
    replace_once(path, """            const leftOrder = [system, appLabel, ...menuBar].filter(Boolean);
            const rightOrder = [wifi, battery, search, quickSettings, dateMenu]""",
                 """            const orbit = left.get_children().filter(actor => actor.first_child?._globalMenuButton);
            const keyboard = panel.statusArea?.keyboard;
            const inputBox = keyboard?.get_first_child();
            if (inputBox && this._darwinInput?.get_parent() !== inputBox) {
                this._darwinInput?.get_parent()?.remove_style_class_name('darwin-layout-labels');
                this._darwinInput?.destroy();
                this._darwinInput = new St.Label({
                    text: '⌘', style_class: 'darwin-layout-glyph',
                    y_align: Clutter.ActorAlign.CENTER,
                });
                inputBox.add_style_class_name('darwin-layout-labels');
                inputBox.add_child(this._darwinInput);
            }
            const leftOrder = [system, appLabel, ...(orbit.length ? orbit : menuBar)].filter(Boolean);
            const rightOrder = [wifi, battery, search, keyboard?.container, quickSettings, dateMenu]""")
    replace_once(path, """    _destroyActors() {
        const panel = Main.panel;""",
                 """    _destroyActors() {
        this._darwinInput?.get_parent()?.remove_style_class_name('darwin-layout-labels');
        this._darwinInput?.destroy();
        this._darwinInput = null;
        const panel = Main.panel;""")
    with (extension / "stylesheet.css").open("a") as stream:
        stream.write("""
.darwin-layout-labels StLabel {
    color: transparent;
    font-size: 0;
    padding: 0;
}
.darwin-layout-labels .darwin-layout-glyph {
    color: #f3f6fa;
    font-size: 13px;
    padding: 0 3px;
}
""")


def extension_dirs(data):
    directories = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    paths = (data, *(Path(path) for path in directories.split(":") if path))
    return tuple(path / "gnome-shell/extensions" for path in paths)


def compatible_extension(directories, candidates, shell):
    for uuid in candidates:
        for folder in directories:
            extension = folder / uuid
            if not extension.exists():
                continue
            try:
                metadata = json.loads((extension / "metadata.json").read_text())
            except (OSError, ValueError):
                break
            if metadata.get("uuid") == uuid and shell in metadata.get("shell-version", ()):
                return uuid
            # A user extension with the same UUID shadows the system copy.
            break
    return None


def stage_tahoe_gtk3(source, target, theme, license_file):
    gtk = source / "gtk-3.0"
    if not (gtk / "gtk.css").is_file():
        raise RuntimeError("MacTahoe is missing its GTK3 stylesheet.")
    shutil.copytree(gtk, target / "gtk-3.0", symlinks=True)
    if (source / "gtk-2.0/gtkrc").is_file():
        shutil.copytree(source / "gtk-2.0", target / "gtk-2.0", symlinks=True)
    (target / "index.theme").write_text(
        f"[Desktop Entry]\nType=X-GNOME-Metatheme\nName={theme}\n"
        f"\n[X-GNOME-Metatheme]\nGtkTheme={theme}\n"
    )
    shutil.copy2(license_file, target / "COPYING")


def keep_panel_tray(extension, replace_once, expanded):
    path = extension / "modules/topbar.js"
    order = "wifi, battery, search, keyboard?.container, quickSettings, dateMenu" if expanded else (
        "wifi, battery, search, quickSettings, dateMenu"
    )
    replace_once(path, f"            const rightOrder = [{order}]",
                 f"""            const tray = Object.entries(panel.statusArea ?? {{}})
                .filter(([role]) => role.startsWith('appindicator-'))
                .map(([, indicator]) => indicator?.container);
            const rightOrder = [...tray, {order}]""")


def gsettings_array(raw):
    value = ast.literal_eval(raw.strip().removeprefix("@as "))
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError("Expected an array of extension or app names from GNOME.")
    return value


def app_grid_settings(run, data, with_folders=False):
    # Gnome Shell's default is an empty array. Keep reordered pages and
    # folders anyone already arranged.
    layout = run("gsettings", "get", "org.gnome.shell", "app-picker-layout", capture=True).strip()
    if layout.removeprefix("@aa{sv} ") != "[]":
        return {}, {}

    directories = desktop_dirs(data)
    installed = {}
    for root in directories:
        if root.is_dir():
            for path in desktop_files(root):
                installed.setdefault(path.name, path)
    values = {}
    lists = {}
    grouped = set()
    new_folders = []
    if with_folders:
        folders = gsettings_array(run("gsettings", "get", APP_FOLDER_SCHEMA,
                                      "folder-children", capture=True))
        reserved_categories = set()
        for identifier in folders:
            # A malformed or unfamiliar folder name must stay untouched.
            if not re.fullmatch(r"[A-Za-z0-9_.-]+", identifier):
                continue
            schema = APP_FOLDER_SCHEMA + ".folder:" + DESKTOP + f"app-folders/folders/{identifier}/"
            grouped.update(gsettings_array(run("gsettings", "get", schema, "apps", capture=True)))
            reserved_categories.update(gsettings_array(run("gsettings", "get", schema,
                                                            "categories", capture=True)))

        for identifier, (name, members) in APP_GROUPS.items():
            if identifier in folders or name.casefold() in {item.casefold() for item in folders}:
                continue
            apps = []
            for app in members:
                if app not in installed or app in grouped:
                    continue
                if reserved_categories:
                    entry = configparser.ConfigParser(interpolation=None, strict=False)
                    try:
                        entry.read(installed[app], encoding="utf-8")
                    except (configparser.Error, UnicodeError):
                        continue
                    section = entry["Desktop Entry"] if entry.has_section("Desktop Entry") else {}
                    if reserved_categories.intersection(section.get("Categories", "").split(";")):
                        continue
                apps.append(app)
            if len(apps) < 2:
                continue
            base = DESKTOP + f"app-folders/folders/{identifier}/"
            values.update({base + "name": name, base + "translate": False, base + "apps": apps})
            grouped.update(apps)
            new_folders.append(identifier)
        if new_folders:
            lists[APP_FOLDER_LIST] = (folders, folders + new_folders)

    launchers = [item for item in APP_ORDER if item in installed and item not in grouped] + new_folders
    if launchers:
        positions = ", ".join(f"'{name}': <{{'position': <{index}>}}>"
                              for index, name in enumerate(launchers))
        values[SHELL + "app-picker-layout"] = RawVariant("[{" + positions + "}]")
    return values, lists
