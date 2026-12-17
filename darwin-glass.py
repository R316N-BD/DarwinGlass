#!/usr/bin/env python3
"""Install and roll back the Darwin Glass GNOME preset."""
from contextlib import ExitStack, contextmanager
import argparse
import ast
import base64
import errno
import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from urllib.parse import unquote, urlsplit
import uuid

# The helper modules live in lib/, so the top of the repository stays readable.
sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

import darwin_extras as extras  # noqa: E402
import darwin_system as system
from darwin_palette import GNOME_ACCENTS, PALETTES, rgb

ROOT = Path(__file__).resolve().parent
HOME = Path.home()
DATA = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
STATE_HOME = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state")
STATE = STATE_HOME / "darwin-glass"
JOURNAL = STATE / "installation.json"
# Desktop changes wait here until the next sign-in, so the current desktop does not change during install.
PENDING = DATA / "darwin-glass" / "pending-login.json"
AUTOSTART = CONFIG / "autostart" / "darwin-glass-apply.desktop"
LAUNCHER = DATA / "darwin-glass" / "apply-at-login.sh"
CRASH_CHECK = DATA / "darwin-glass" / "check-at-login.sh"
CRASH_AUTOSTART = CONFIG / "autostart" / "darwin-glass-crash-check.desktop"
# The autostart entry runs after GNOME Shell has started, so the Ubuntu dock showed for
# a moment before Darwin Glass replaced it. This user service applies the changes
# before the shell starts; the autostart entry stays as the fallback.
EARLY_APPLY = CONFIG / "systemd" / "user" / "darwin-glass-apply.service"
EARLY_APPLY_HOOK = CONFIG / "systemd" / "user" / "graphical-session-pre.target.d" / "darwin-glass.conf"
SPLASH_MANIFEST = Path("/usr/local/share/darwin-glass/splash/manifest.json")
LEGACY_JOURNAL = STATE_HOME / "coastal-glass/installation.json"
GG = "golden-gate-gnome@artdustudiolinux.dev"
SPOTLIGHT = "spotlight@nin"
WIDGETS = "darwin-glass-widgets@r316n-bd.github.io"
EDGE_GLOW = "darwin-glass-effects@r316n-bd.github.io"
# Interface font used when the repo's fonts/ folder is picked up automatically. Check the
# family name with: fc-scan --format "%{family}\n" fonts/<file>
REPO_FONT_NAME = "SF Pro Text 11"
TAHOE_DOCK_SOURCE = "dash2dock-lite@icedman.github.com"
TAHOE_DOCK = "darwin-glass-tahoe-dock@r316n-bd.github.io"
TAHOE_DOCK_SCHEMA = "org.gnome.shell.extensions.darwin-glass-tahoe-dock"
SHELL = "/org/gnome/shell/"
EDGE_GLOW_SETTINGS = SHELL + "extensions/darwin-glass-effects/"
DESKTOP = "/org/gnome/desktop/"
BACKGROUND_URIS = tuple(DESKTOP + "background/" + key for key in ("picture-uri", "picture-uri-dark"))
WALLPAPER_URIS = (*BACKGROUND_URIS, DESKTOP + "screensaver/picture-uri")
TAHOE_DOCK_SETTINGS = SHELL + "extensions/darwin-glass-tahoe-dock/"
GG_SETTINGS = SHELL + "extensions/golden-gate-gnome/"
WIDGET_SETTINGS = SHELL + "extensions/darwin-glass-widgets/"
MACOS_CC = "macos-control-center@keyunge.dev"
MACOS_CC_SCHEMA = "org.gnome.shell.extensions.macos-control-center"
MACOS_CC_SETTINGS = (
    SHELL + "extensions/macos-control-center/",
    SHELL + "extensions/macos-control-center/glass/",
    SHELL + "extensions/macos-control-center/widgets/",
)
# These extension defaults add status icons Darwin Glass already provides. Keep the
# Golden Gate's top bar already shows a Control Center gear, so hide
# macos-control-center's own button and the redundant status icons.
MACOS_CC_DUPLICATE_PANEL_KEYS = (
    "show-panel-control-center",
    "show-panel-wifi",
    "show-panel-bluetooth",
    "show-panel-battery",
    "show-panel-battery-percentage",
)
# Settings of Darwin Glass's own extensions. Remove deletes those extensions, so these go back
# to their original values even when the extension rewrote them after it loaded.
OWNED_EXTENSION_KEYS = (EDGE_GLOW_SETTINGS, TAHOE_DOCK_SETTINGS, GG_SETTINGS, WIDGET_SETTINGS, *MACOS_CC_SETTINGS)
EXT_LISTS = ("enabled-extensions", "disabled-extensions")
CONFLICTS = (
    "ubuntu-dock@ubuntu.com",
    "dash-to-dock@micxgx.gmail.com",
    TAHOE_DOCK_SOURCE,
    TAHOE_DOCK,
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
    "mactahoe": ("vinceliuice/MacTahoe-gtk-theme", "1e45e19f510edb8cde18fa84d6cd5319f60b086b",
                 ["/release/MacTahoe-Dark.tar.xz", "/release/MacTahoe-Light.tar.xz", "/COPYING"]),
    "mactahoe-qt": ("vinceliuice/MacTahoe-kde", "cbf6a1f71b591d143184855d62f6272ce533e7c3",
                    ["/Kvantum/MacTahoe/", "/LICENSE"]),
    "user-themes": ("GNOME/gnome-shell-extensions", "c981667a97cbd9ef3a743b00803467b843e65c85",
                    ["/extensions/user-theme/", "/COPYING"]),
    "whitesur": ("vinceliuice/WhiteSur-gtk-theme", "99247ecd219bdc1c7409baff062b4aafcf1102a7",
                  ["/release/WhiteSur-Dark.tar.xz", "/release/WhiteSur-Light.tar.xz",
                  "/release/WhiteSur-Dark-solid.tar.xz", "/release/WhiteSur-Light-solid.tar.xz", "/COPYING"]),
    "icons": ("vinceliuice/WhiteSur-icon-theme", "73d8040da51a9ed74e47c7366e7e9ff437601a5c",
              ["/install.sh", "/src/", "/links/", "/COPYING", "/AUTHORS"]),
    "cursors": ("vinceliuice/MacTahoe-icon-theme", "839848b9a8a38a92a6936e30c4abe35cc6f2546d",
                ["/cursors/dist-dark/", "/cursors/LICENSE"]),
    "wobbly": ("hermes83/compiz-windows-effect", "891f3721a9f8935e6f8b2b01948e0394af2dce48",
               ["/extension.js", "/prefs.js", "/settings_data.js", "/metadata.json", "/LICENSE",
                "/src/", "/schemas/"]),
    "fonts": ("google/fonts", "1179807583d55291a13604e30b6affd988d08bb4",
              ["/ofl/inter/", "/ofl/jetbrainsmono/"]),
}
COMMANDS = ("gnome-shell", "gnome-extensions", "gsettings", "dconf", "git", "bash",
            "tar", "xz", "gtk-update-icon-cache", "glib-compile-schemas")
SUPPORTED_SHELLS = {"48", "49", "50", "51"}
EFFECTS = ("glass", "tilt", "holographic", extras.COMBINED_EFFECT)
MIN_FREE_BYTES = 500 * 1024 * 1024


WALLPAPER_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".svg"}
FONT_TYPES = {".otf", ".ttf"}


def run(*args, capture=False, cwd=None):
    return subprocess.run(
        args, check=True, text=True, stdout=subprocess.PIPE if capture else None, cwd=cwd
    ).stdout


def require(commands):
    missing = [command for command in commands if not shutil.which(command)]
    if missing:
        raise RuntimeError("Missing commands: " + ", ".join(missing))


def read_key(key):
    try:
        return run("dconf", "read", key, capture=True).strip() or None
    except subprocess.CalledProcessError:
        # dconf exits non-zero for a key that has never been written; that is
        # an unset key, not an installation failure.
        return None


def write_key(key, value):
    if value is None:
        run("dconf", "reset", key)
    else:
        run("dconf", "write", key, value)


def strings(value):
    return ast.literal_eval(value.removeprefix("@as "))


def variant(value):
    if isinstance(value, extras.RawVariant):
        return value
    body = json.dumps(value, ensure_ascii=False)
    return "@as " + body if isinstance(value, list) else body


def save(state, journal=None):
    journal = JOURNAL if journal is None else journal
    fd, name = tempfile.mkstemp(dir=journal.parent, prefix="journal-")
    with os.fdopen(fd, "w") as stream:
        json.dump(state, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(name, journal)
    for stale in journal.parent.glob("journal-*"):  # leftovers from a hard crash mid-save
        try:
            stale.unlink()
        except OSError:
            pass


def check_environment():
    """Read-only preflight. Returns (name, ok, detail, critical) tuples."""

    checks = []

    def add(name, critical, fn):
        try:
            ok, detail = fn()
        except Exception as exc:  # doctor must survive any single failure
            ok, detail = False, str(exc)
        checks.append((name, ok, detail, critical))

    def _commands():
        missing = [c for c in COMMANDS if not shutil.which(c)]
        return not missing, ("all present" if not missing
                             else "Missing commands: " + ", ".join(missing))

    def _dbus():
        ok = bool(os.environ.get("DBUS_SESSION_BUS_ADDRESS"))
        return ok, ("session bus found" if ok else
                    "Run this from a terminal in your logged-in GNOME session.")

    def _desktop():
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
        return ("GNOME" in desktop,
                os.environ.get("XDG_CURRENT_DESKTOP") or "The active desktop must be GNOME.")

    def _shell():
        if not shutil.which("gnome-shell"):
            return False, "gnome-shell not found"
        match = re.search(r"GNOME Shell\s+(\d+)", run("gnome-shell", "--version", capture=True))
        ok = match is not None and match[1] in SUPPORTED_SHELLS
        return ok, (match.group(0) if ok else
                    "The pinned Golden Gate extension declares GNOME Shell 48 through 51.")

    def _extensions_enabled():
        value = run("gsettings", "get", "org.gnome.shell",
                    "disable-user-extensions", capture=True).strip()
        if value != "true":
            return True, "user extensions enabled"
        from darwin_diagnostics import crash_marker, shell_crashes
        crashes = shell_crashes()
        if crashes or crash_marker():
            named = ", ".join(crashes[-1]["extensions"]) if crashes else ""
            return False, ("GNOME Shell crashed and turned extensions off"
                           + (f" (crash trace names {named})" if named else "")
                           + ". Run python3 darwin-glass.py diagnose for details, then turn them back on with: "
                           "gsettings set org.gnome.shell disable-user-extensions false")
        return False, "Enable extensions in GNOME Extensions, then rerun the installer."

    def _network():
        import socket
        try:
            with socket.create_connection(("github.com", 443), timeout=5):
                return True, "github.com reachable"
        except OSError:
            return False, "GitHub is unreachable; pass --sources <dir> for offline installs."

    def _disk():
        free = shutil.disk_usage(HOME).free
        return free >= MIN_FREE_BYTES, f"{free // 2**20} MiB free"

    add("required commands", True, _commands)
    add("GNOME session bus", True, _dbus)
    add("GNOME desktop", True, _desktop)
    add("supported GNOME Shell", True, _shell)
    add("extensions enabled", True, _extensions_enabled)
    add("network", True, _network)
    add("disk space", True, _disk)
    return checks


def source(name, staging, local, selection=None):
    slug, revision, patterns = SOURCES[name]
    vendored = ROOT / "vendor" / name
    if local is None and (vendored / "PINNED").is_file():
        # Vendored copies ship in this repo, so installs need no network access.
        if (vendored / "PINNED").read_text().split() != [slug, revision]:
            raise RuntimeError(f"Vendored {name} does not match the pinned revision.")
        return vendored
    checkout = local / name if local else staging / ("source-" + name)
    if local is None:
        print(f"Fetching {slug} at {revision[:9]}", flush=True)
        checkout.mkdir()
        run("git", "init", "-q", cwd=checkout)
        run("git", "remote", "add", "origin", f"https://github.com/{slug}.git", cwd=checkout)
        run("git", "config", "remote.origin.promisor", "true", cwd=checkout)
        run("git", "config", "remote.origin.partialclonefilter", "blob:none", cwd=checkout)
        run("git", "fetch", "-q", "--depth=1", "--filter=blob:none", "origin", revision, cwd=checkout)
        run("git", "sparse-checkout", "set", "--no-cone", *(selection or patterns), cwd=checkout)
        run("git", "checkout", "-q", "--detach", revision, cwd=checkout)
    if run("git", "rev-parse", "HEAD", capture=True, cwd=checkout).strip() != revision:
        raise RuntimeError(f"{checkout} must be checked out at {revision}")
    return checkout


# GNOME Shell updates extensions from extensions.gnome.org by itself and swaps the new
# version in when it restarts. That replaced Darwin Glass's Just Perfection once, which
# dropped the ownership marker, so remove kept it and the next install stopped. It would
# also undo every patch in Golden Gate. No published version is this high.
PINNED_EXTENSION_VERSION = 999999


def pin_extension_version(metadata):
    values = json.loads(metadata.read_text())
    original = values.get("version")
    values["version"] = PINNED_EXTENSION_VERSION
    if original is not None:
        # Extension Manager shows version-name, so keep the real version visible.
        values.setdefault("version-name", f"{original} (Darwin Glass)")
    metadata.write_text(json.dumps(values, indent=2) + "\n")


def stage_extension(src, dst, shell, expected_uuid, *, configure=None):
    meta = json.loads((src / "metadata.json").read_text())
    if meta["uuid"] != expected_uuid or shell not in meta["shell-version"]:
        raise RuntimeError(f"{expected_uuid} does not declare compatibility with GNOME {shell}.")
    shutil.copytree(src, dst, symlinks=True, ignore=shutil.ignore_patterns("gschemas.compiled", "locale"))  # English text only
    if configure:
        configure(dst)
    pin_extension_version(dst / "metadata.json")
    if (dst / "schemas").is_dir():
        run("glib-compile-schemas", "--strict", dst / "schemas")


TAHOE_MONITORS_CHANGED = """      'monitors-changed',
      () => {
        this._updateMultiMonitorPreference();
      },
"""
# With fractional scaling, changing the display scale only emits monitors-changed: the
# St scale factor the dock listens to stays 1. Upstream then kept the dock at the old
# size, so it glitched until you signed out. Rebuild it at the new size instead.
TAHOE_MONITORS_REBUILD = """      'monitors-changed',
      () => {
        this._updateMultiMonitorPreference();
        this._updateLayout();
        this.recreateAllDocks();
        this.animate({ refresh: true });
      },
"""

TAHOE_FIND_ICONS = """    _findIcons() {
      if (this._icons && !this._dragging) {
"""
# Rebuilding the dock destroys the old one while its launch-bounce animation can still be
# running. That animation then asks the destroyed dock for its icons, this.dash is null,
# and the error makes the watchdog give up on the dock. A destroyed dock has no icons.
TAHOE_FIND_ICONS_SAFE = """    _findIcons() {
      if (!this.dash) {
        return [];
      }
      if (this._icons && !this._dragging) {
"""


UNIFIED_DOCK_ROOT = '''import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as Config from 'resource:///org/gnome/shell/misc/config.js';
import Shell from 'gi://Shell';
import TahoeDock from './tahoe-extension.js';
import {GGDockModule} from './golden-gate/modules/dock.js';

const DOCK_SCHEMA = 'org.gnome.shell.extensions.darwin-glass-tahoe-dock';

export default class DarwinGlassDockExtension extends TahoeDock {
    enable() {
        this._enabled = false;
        this._backend = this._resolveBackend(this._getString('dock-backend', 'auto'));
        this._ggDock = null;
        Main.overview.d2dl = this;
        if (this._backend === 'golden-gate') {
            this._ggDock = new GGDockModule(this._ggCore());
            this._ggDock.enable();
        } else {
            super.enable();
        }
        this._connectSettings();
        this._connectRecents();
        this._enabled = true;
    }

    disable() {
        this._enabled = false;
        this._disconnectRecents();
        if (this._backend === 'golden-gate' && this._ggDock) {
            this._ggDock.disable();
            this._ggDock = null;
        } else {
            super.disable();
        }
        Main.overview.d2dl = null;
        this._disconnectSettings();
        this._backend = null;
    }

    // Keep the macOS-style recent-apps list warm on both backends; the Golden
    // Gate dock shows up to three of these when it is active.
    _connectRecents() {
        this._appSystem = Shell.AppSystem.get_default();
        this._recentsId = this._appSystem.connect('app-state-changed', (_system, app) => {
            if (!this._enabled || !app || app.get_state() !== Shell.AppState.RUNNING)
                return;
            const id = app.get_id();
            if (!id)
                return;
            try {
                const recent = this._settings.get_strv('dock-recent-apps', []);
                this._settings.set_strv('dock-recent-apps',
                    [id, ...recent.filter(previous => previous !== id)].slice(0, 12));
            } catch (_e) {}
        });
        this._recentsKeyId = this._settings.connect('changed::dock-recent-apps', () => {
            if (this._enabled)
                this._rebuildFromSettings();
        });
    }

    _disconnectRecents() {
        if (this._appSystem && this._recentsId) {
            try { this._appSystem.disconnect(this._recentsId); } catch (_e) {}
        }
        if (this._settings && this._recentsKeyId) {
            try { this._settings.disconnect(this._recentsKeyId); } catch (_e) {}
        }
        this._appSystem = null;
        this._recentsId = null;
        this._recentsKeyId = null;
    }

    _resolveBackend(requested) {
        if (requested === 'golden-gate' || requested === 'tahoe')
            return requested;
        return Number.parseInt(Config.PACKAGE_VERSION, 10) >= 50 ? 'golden-gate' : 'tahoe';
    }

    _rebuildFromSettings() {
        if (this._backend === 'golden-gate' && this._ggDock?._box)
            this._ggDock._rebuild();
    }

    _ggCore() {
        return {
            settings: this.getSettings(DOCK_SCHEMA),
            logger: console,
            extension: this,
            _extension: this,
            registry: {enabledModules: []},
        };
    }

    _connectSettings() {
        this._settings = this.getSettings(DOCK_SCHEMA);
        this._settingsId = this._settings.connect('changed::dock-backend', () => {
            if (this._enabled)
                this._switchBackend(this._getString('dock-backend', 'auto'));
        });
    }

    _disconnectSettings() {
        if (this._settings && this._settingsId) {
            try { this._settings.disconnect(this._settingsId); } catch (_e) {}
        }
        this._settingsId = null;
    }

    _switchBackend(requested) {
        const backend = this._resolveBackend(requested);
        if (backend === this._backend)
            return;
        if (this._backend === 'golden-gate') {
            this._ggDock?.disable();
            this._ggDock = null;
        }
        if (this._backend === 'tahoe')
            super.disable();
        this._backend = backend;
        if (backend === 'golden-gate') {
            this._ggDock = new GGDockModule(this._ggCore());
            this._ggDock.enable();
        } else {
            super.enable();
        }
    }

    _getString(key, fallback) {
        try { return this.getSettings(DOCK_SCHEMA).get_string(key) ?? fallback; }
        catch (_e) { return fallback; }
    }
}
'''


def _merge_gg_dock_keys(tahoe_schema, gg_schema):
    """Add the Golden Gate dock keys to the Tahoe dock schema.

    Golden Gate's ``dock-padding`` is an int, while the Tahoe dock owns the
    same-named key as a double. The Golden Gate dock module reads
    ``dock-padding-px`` instead, so its padding can live next to the Tahoe
    double without changing either dock's public schema.
    """
    tree = ET.parse(tahoe_schema)
    root = tree.getroot()
    # The file is a <schemalist> wrapping one <schema>; keys belong inside it.
    schema = root.find("schema") if root.tag == "schemalist" else root
    if schema is None:
        schema = root
    gg = ET.parse(gg_schema).getroot()
    gg_schema = gg.find("schema") if gg.tag == "schemalist" else gg
    if gg_schema is None:
        gg_schema = gg
    existing = {key.get("name") for key in schema.findall("key")}
    for key in gg_schema.findall("key"):
        name = key.get("name")
        if not name:
            continue
        if not (name.startswith("dock-") or name == "hide-native-dash"):
            continue
        if name == "dock-padding":
            key = ET.fromstring(ET.tostring(key))
            key.set("name", "dock-padding-px")
        if name in existing:
            continue
        schema.append(key)
        existing.add(name)
    if "dock-padding-px" not in existing:
        key = ET.Element("key", {"name": "dock-padding-px", "type": "i"})
        default = ET.SubElement(key, "default")
        default.text = "10"
        summary = ET.SubElement(key, "summary")
        summary.text = "Golden Gate dock padding"
        description = ET.SubElement(key, "description")
        description.text = "Inner padding used by the Golden Gate dock inside Darwin Glass."
        schema.append(key)
        existing.add("dock-padding-px")
    if "dock-backend" not in existing:
        key = ET.Element("key", {"name": "dock-backend", "type": "s"})
        default = ET.SubElement(key, "default")
        default.text = "'auto'"
        summary = ET.SubElement(key, "summary")
        summary.text = "Dock backend"
        description = ET.SubElement(key, "description")
        description.text = "Use the Tahoe dock, the Golden Gate dock, or choose automatically (Golden Gate on GNOME 50–51)."
        schema.append(key)
        existing.add("dock-backend")
    if "dock-recent-apps" not in existing:
        key = ET.Element("key", {"name": "dock-recent-apps", "type": "as"})
        ET.SubElement(key, "default").text = "[]"
        ET.SubElement(key, "summary").text = "Recent dock apps"
        ET.SubElement(key, "description").text = "Most recently opened non-favorite apps."
        schema.append(key)
    tree.write(tahoe_schema, encoding="utf-8", xml_declaration=True)


def stage_dock_preferences(extension, replace_once):
    """Add a macOS-style preferences page for the Golden Gate dock keys.

    The Tahoe dock's preferences window only exposes Tahoe-schema keys, so the
    Golden Gate backend's dock-backend / position / minimize-effect / liquid-glass
    / icon-size / padding keys are invisible in the GUI. Build an Adwaita page
    programmatically (no .ui XML) and wire it straight to GSettings.
    """
    prefs = extension / "prefs.js"
    helper = """function _darwinDockPrefs(window, settings) {
  const page = new Adw.PreferencesPage();
  page.set_name('darwin-dock');
  page.set_title('Darwin Glass Dock');
  page.set_icon_name('preferences-system-symbolic');
  const group = new Adw.PreferencesGroup();
  group.set_title('macOS Dock');
  group.set_description('Backend and behavior of the Darwin Glass dock.');
  page.add(group);

  const stringRow = (title, subtitle, key, options) => {
    const row = new Adw.ActionRow();
    row.set_title(title);
    if (subtitle) row.set_subtitle(subtitle);
    const drop = new Gtk.DropDown();
    drop.set_valign(Gtk.Align.CENTER);
    const list = new Gtk.StringList();
    options.forEach(o => list.append(o));
    drop.set_model(list);
    drop.set_selected(Math.max(0, options.indexOf(settings.get_string(key))));
    drop.connect('notify::selected', () => {
      settings.set_string(key, options[drop.get_selected()]);
    });
    row.set_activatable_widget(drop);
    row.add_child(drop);
    return row;
  };

  const switchRow = (title, subtitle, key) => {
    const row = new Adw.ActionRow();
    row.set_title(title);
    if (subtitle) row.set_subtitle(subtitle);
    const sw = new Gtk.Switch();
    sw.set_valign(Gtk.Align.CENTER);
    sw.set_active(settings.get_boolean(key));
    sw.connect('notify::active', () => settings.set_boolean(key, sw.get_active()));
    row.set_activatable_widget(sw);
    row.add_child(sw);
    return row;
  };

  const scaleRow = (title, subtitle, key, min, max, step) => {
    const row = new Adw.ActionRow();
    row.set_title(title);
    if (subtitle) row.set_subtitle(subtitle);
    const scale = new Gtk.Scale({orientation: Gtk.Orientation.HORIZONTAL});
    scale.set_valign(Gtk.Align.CENTER);
    scale.set_hexpand(true);
    scale.set_draw_value(false);
    const adj = new Gtk.Adjustment({lower: min, upper: max, step_increment: step});
    adj.set_value(settings.get_int(key));
    scale.set_adjustment(adj);
    scale.connect('value-changed', () => settings.set_int(key, Math.round(adj.get_value())));
    row.add_child(scale);
    return row;
  };

  group.add(stringRow('Dock backend', 'Automatic uses the Golden Gate dock on GNOME 50+.', 'dock-backend', ['auto', 'tahoe', 'golden-gate']));
  group.add(stringRow('Position', 'Screen edge for the dock.', 'dock-position', ['bottom', 'left', 'right']));
  group.add(stringRow('Minimize effect', 'Animation when a window minimizes to the dock.', 'dock-minimize-effect', ['genie', 'scale', 'none']));
  group.add(switchRow('Liquid glass', 'Frosted-glass dock surface.', 'dock-liquid-glass'));
  group.add(scaleRow('Icon size', 'Dock icon size in pixels.', 'dock-icon-size', 20, 96, 1));
  group.add(scaleRow('Padding', 'Inner dock padding in pixels.', 'dock-padding-px', 0, 40, 1));

  window.add(page);
}

"""
    replace_once(prefs, "export default class Preferences", helper + "export default class Preferences")
    replace_once(prefs, "this._settings = settings;",
                 "this._settings = settings;\n    _darwinDockPrefs(window, settings);")


def stage_unified_dock(extension, root, effect, reduced_motion, replace_once):
    """Turn the Tahoe dock extension into the one Darwin Glass dock.

    The Tahoe dock keeps its UUID, schema and preferences. Golden Gate's dock
    module is added beside it, plus a small root class that selects the
    backend. Golden Gate's topbar/Quick Settings extension stays installed
    separately with its dock module disabled.
    """
    # The Tahoe class keeps its own file; the platform loads the root below.
    shutil.move(extension / "extension.js", extension / "tahoe-extension.js")
    gg_source = ROOT / "vendor/golden-gate/core/extension"
    gg_dir = extension / "golden-gate"
    (gg_dir / "modules").mkdir(parents=True, exist_ok=True)
    shutil.copy2(gg_source / "modules/dock.js", gg_dir / "modules/dock.js")
    shutil.copytree(gg_source / "lib", gg_dir / "lib", dirs_exist_ok=True)
    # Golden Gate's standalone extension loads the same class in this Shell.
    # Its inferred GType name collides with our vendored copy at import time,
    # leaving the entire unified dock in ERROR before either backend can start.
    replace_once(gg_dir / "lib/minimizeEffects.js", "GObject.registerClass(this);",
                 "GObject.registerClass({GTypeName: 'DarwinGlassDockGenieEffect'}, this);")
    for notice in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        source = ROOT / "vendor/golden-gate" / notice
        if source.is_file():
            shutil.copy2(source, gg_dir / notice)
    gg_dock = gg_dir / "modules/dock.js"
    source = gg_dock.read_text()
    if source.count("'dock-padding'") < 5:
        raise RuntimeError("Golden Gate dock padding keys changed upstream.")
    gg_dock.write_text(source.replace("'dock-padding'", "'dock-padding-px'"))
    extras.stage_golden_dock_interactions(extension, root, replace_once, dock_path=gg_dock)
    extras.expand_dock(extension, root / "appearance", replace_once,
                       dock_path=gg_dock, extension_root=extension)
    (extension / "extension.js").write_text(UNIFIED_DOCK_ROOT)
    _merge_gg_dock_keys(
        extension / "schemas" / f"{TAHOE_DOCK_SCHEMA}.gschema.xml",
        ROOT / "vendor/golden-gate/core/extension/schemas/"
        "org.gnome.shell.extensions.golden-gate-gnome.gschema.xml",
    )
    metadata = json.loads((extension / "metadata.json").read_text())
    metadata["name"] = "Darwin Glass Dock"
    if "51" not in metadata.get("shell-version", []):
        metadata["shell-version"].append("51")
    (extension / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    # Golden Gate's stylesheet defines .gg-dock-item/.gg-dock-icon. The Tahoe
    # dock loads this file, so adding it gives the Golden Gate backend the same
    # base styles as the separate Golden Gate extension did.
    stylesheet = extension / "stylesheet.css"
    gg_stylesheet = gg_source / "stylesheet.css"
    if stylesheet.is_file() and gg_stylesheet.is_file():
        text = stylesheet.read_text()
        if ".gg-dock-item" not in text:
            stylesheet.write_text(text + "\n/* Darwin Glass Golden Gate dock */\n" + gg_stylesheet.read_text())


def configure_tahoe_dock(extension, effect, reduced_motion):
    meta = extension / "metadata.json"
    values = json.loads(meta.read_text())
    values.pop("_generated", None)
    values.update({
        "uuid": TAHOE_DOCK, "name": "Darwin Glass Dock",
        "schema-id": TAHOE_DOCK_SCHEMA, "settings-schema": TAHOE_DOCK_SCHEMA,
    })
    meta.write_text(json.dumps(values, indent=2) + "\n")
    original_schema = "org.gnome.shell.extensions.dash2dock-lite"
    schema = extension / "schemas" / f"{original_schema}.gschema.xml"
    replace_once(schema, original_schema, TAHOE_DOCK_SCHEMA)
    replace_once(schema, SHELL + "extensions/dash2dock-lite/", TAHOE_DOCK_SETTINGS)
    schema.rename(schema.with_name(f"{TAHOE_DOCK_SCHEMA}.gschema.xml"))
    replace_once(extension / "preferences/keys.js", original_schema, TAHOE_DOCK_SCHEMA)
    # Upstream uses Clutter in extension.js without importing it.
    replace_once(extension / "extension.js", "import St from 'gi://St';\n",
                 "import St from 'gi://St';\nimport Clutter from 'gi://Clutter';\n")
    replace_once(extension / "extension.js", TAHOE_MONITORS_CHANGED, TAHOE_MONITORS_REBUILD)
    replace_once(extension / "dock.js", TAHOE_FIND_ICONS, TAHOE_FIND_ICONS_SAFE)
    extras.stage_tahoe_dock_effects(extension, ROOT, effect, reduced_motion, replace_once)
    stage_dock_preferences(extension, replace_once)
    stage_unified_dock(extension, ROOT, effect, reduced_motion, replace_once)


def build_user_themes(checkout, target):
    upstream = checkout / "extensions/user-theme"
    schema = "org.gnome.shell.extensions.user-theme"
    (target / "schemas").mkdir(parents=True)
    metadata = (upstream / "metadata.json.in").read_text()
    for key, value in {
        "uuid": extras.USER_THEME,
        "gettext_domain": "gnome-shell-extensions",
        "gschemaname": schema,
        "shell_current": "51",
        "version": "51.0",
        "url": "https://gitlab.gnome.org/GNOME/gnome-shell-extensions",
    }.items():
        metadata = metadata.replace(f"@{key}@", value)
    (target / "metadata.json").write_text(metadata)
    for name in ("extension.js", "prefs.js", "util.js"):
        shutil.copy2(upstream / name, target / name)
    shutil.copy2(upstream / f"{schema}.gschema.xml", target / "schemas")
    shutil.copy2(checkout / "COPYING", target / "COPYING")


def replace_once(path, before, after):
    source_text = path.read_text()
    if source_text.count(before) != 1:
        raise RuntimeError(f"Unexpected upstream code in {path.name}.")
    path.write_text(source_text.replace(before, after, 1))


def _inject_widget_gtypes(text, prefix="DarwinGlassWidgets"):
    """Give every GObject.registerClass in `text` an explicit GTypeName.

    macos-control-center vendors the same LiquidGlass / DesktopWidget / widget
    classes as our widgets extension; the module-path-derived GType names
    collide and put that extension in ERROR. Inserting ``GTypeName`` into each
    registration on our side lets both coexist.
    """
    out = []
    i = 0
    while True:
        match = re.search(r"GObject\.registerClass\(", text[i:])
        if not match:
            out.append(text[i:])
            break
        start = i + match.end()
        out.append(text[i:start])
        depth = 0
        j = start
        seen_object = False
        object_end = None
        class_match = None
        while j < len(text):
            char = text[j]
            if char in "({":
                if char == "{" and depth == 0:
                    seen_object = True
                depth += 1
            elif char in ")}":
                depth -= 1
                if seen_object and char == "}" and depth == 0:
                    object_end = j + 1
            elif char == "c" and text[j:j + 5] == "class" and depth == 0:
                class_match = re.match(r"class\s+(\w+)\s+extends", text[j:])
                if class_match:
                    break
            j += 1
        if not class_match:
            out.append(text[start:])
            break
        gtype = f"{prefix}{class_match.group(1)}"
        if seen_object and object_end is not None:
            object_start = text.find("{", start)
            out.append(text[start:object_start + 1])
            out.append(f"\n    GTypeName: '{gtype}',")
            out.append(text[object_start + 1:object_end])
            out.append(text[object_end:j])
        else:
            out.append(f"{{GTypeName: '{gtype}',}}, ")
        out.append(text[j:j + class_match.end()])
        i = j + class_match.end()
    return "".join(out)


def rename_widget_glass_gtypes(widgets_dir, _replace_once=None):
    """Rename every GObject class in the Darwin Glass widgets extension.

    Walks the staged extension tree and rewrites each ``*.js`` so every
    ``GObject.registerClass`` gets a ``DarwinGlassWidgets*`` GTypeName. This
    avoids collisions with the separately-vendored macos-control-center.
    """
    for js in widgets_dir.rglob("*.js"):
        text = js.read_text()
        if "GObject.registerClass" in text:
            js.write_text(_inject_widget_gtypes(text))


def integrate_panel(extension):
    path = extension / "modules/topbar.js"
    replace_once(path, "title: 'AirDrop',\n            subtitle: 'Everyone',",
                 "title: 'Sharing',\n            subtitle: 'GNOME Settings',")
    replace_once(path, """                Main.overview.toggle();
            } catch (e) {
                this._logger?.warn(`Topbar search failed: ${e}`);""",
                 """                const spotlight = Main.extensionManager.lookup('spotlight@nin')?.stateObj;
                if (!spotlight?.toggleDarwinGlassSpotlight?.())
                    Main.overview.toggle();
            } catch (e) {
                this._logger?.warn(`Topbar search failed: ${e}`);""")
    extras.polish_quick_settings(extension, ROOT, replace_once)
    extras.translate_panel_labels(path)


def integrate_spotlight(path):
    replace_once(path, "import {KeybindingManager} from './lib/core/keybinding.js';",
                 """import {KeybindingManager} from './lib/core/keybinding.js';
import {registerSpotlightActions} from './darwin-glass-actions.js';""")
    replace_once(path, "        this._popup.stealOverviewSearch();", """        this._popup.stealOverviewSearch();
        this._removeDarwinGlassActions = registerSpotlightActions(this._popup, this._popup._stealer.searchResults);""")
    replace_once(path, "        this._popup.returnOverviewSearch();", """        this._removeDarwinGlassActions?.();
        this._removeDarwinGlassActions = null;
        this._popup.returnOverviewSearch();""")
    replace_once(path, """    _grabShortcut(accelerator) {
        this._keybindingManager.listenFor(accelerator, () => {
            if (this._popup.visible)
                this._popup.close();
            else
                this._popup.open();
        });
    }""", """    toggleDarwinGlassSpotlight() {
        if (!this._popup)
            return false;
        if (this._popup.visible)
            this._popup.close();
        else
            this._popup.open();
        return true;
    }

    _grabShortcut(accelerator) {
        this._keybindingManager.listenFor(accelerator, () => this.toggleDarwinGlassSpotlight());
    }""")
    shutil.copy2(ROOT / "integrations" / "spotlight-actions.js", path.with_name("darwin-glass-actions.js"))


def stage_spotlight_effect(extension, effect):
    popup = extension / "lib/popup/widget/spotlightPopup.js"
    replace_once(popup, "style_class: 'spotlight-container',",
                 f"style_class: 'spotlight-container {extras.effect_classes(effect)}',")
    extras.append_surface_styles(extension, ROOT)


def settings(args, theme, icon, wallpaper, tahoe_dock=False):
    gentle = args.reduced_motion
    glass_opacity = 0.72 if gentle else 0.45
    dock_opacity = 0.72 if gentle else 0.56
    values = {
        DESKTOP + "interface/gtk-theme": theme,
        DESKTOP + "interface/icon-theme": icon,
        DESKTOP + "interface/color-scheme": "prefer-light" if args.light else "prefer-dark",
        DESKTOP + "interface/accent-color": GNOME_ACCENTS[args.accent],
        DESKTOP + "wm/preferences/button-layout": (
            "close,minimize,maximize:" if args.window_buttons == "left" else ":minimize,maximize,close"
        ),
    }
    if not args.keep_wallpaper:
        for key in BACKGROUND_URIS:
            values[key] = wallpaper.as_uri()
        values[DESKTOP + "background/picture-options"] = "zoom"
    modules = ["topbar"] if tahoe_dock else ["topbar", "dock"]
    if not gentle and not args.expanded:
        modules.append("shell-blur")
    values.update({GG_SETTINGS + key: value for key, value in {
        "enabled-modules": modules,
        "topbar-opacity": glass_opacity,
        "topbar-blur-sigma": 0 if gentle else 30,
        "topbar-idle-label": "Desktop",
        "dock-position": "bottom",
        "dock-icon-size": 48,
        "dock-padding": 6,
        "dock-edge-margin": 14,
        "dock-radius": 22,
        "dock-magnification": 1.0 if gentle else 1.45,
        "dock-dodge": True,
        "dock-autohide": False,
        "dock-indicator-style": "dot",
        "dock-liquid-glass": True,
        "dock-liquid-glass-color": extras.ACCENTS[args.accent][2 if args.light else 1],
        "dock-liquid-glass-alpha": dock_opacity,
        "dock-liquid-glass-highlight": 0.38 if gentle else 0.60,
        "dock-liquid-glass-bounce": not gentle,
        "dock-blur-sigma": 0 if gentle else 16,
        "dock-launch-animation": not gentle,
        "dock-minimize-effect": "none" if gentle or getattr(args, "genie", False) else "genie",
        "dock-minimize-genie-duration": 430.0,
        "hide-native-dash": False,
        "animation-profile": "none" if gentle else "dynamic",
        "shell-blur-panel": False,
        "shell-blur-dock": False,
    }.items()})
    if tahoe_dock:
        channels = rgb(extras.ACCENTS[args.accent][2 if args.light else 1])
        tint = (*(channel / 255 for channel in channels), dock_opacity)
        values.update({TAHOE_DOCK_SETTINGS + key: value for key, value in {
            # Hands Magic Lamp the dock icon, so the genie lands on the right app.
            "lamp-app-animation": bool(getattr(args, "genie", False)),
            "dock-location": 0,
            "panel-mode": False,
            "autohide-dash": False,
            "autohide-dodge": False,
            "apps-icon": True,
            "apps-icon-front": True,
            "trash-icon": True,
            "downloads-icon": True,
            "icon-size": 0.07575757575757576,
            "icon-spacing": 0.18,
            "icon-background-color": extras.RawVariant("(0.0, 0.0, 0.0, 0.0)"),
            "border-radius": 5.0,
            "dock-padding": 1.0,
            "edge-distance": 0.63636363636363646,
            "background-color": extras.RawVariant(str(tint)),
            "border-thickness": 1,
            "border-color": extras.RawVariant("(1.0, 1.0, 1.0, 0.38)"),
            "running-indicator-style": 1,
            "hide-labels": False,
            "customize-label": True,
            "label-border-radius": 6.0,
            "label-border-thickness": 1,
            "label-background-color": extras.RawVariant("(0.10, 0.12, 0.18, 0.94)"),
            "label-border-color": extras.RawVariant("(1.0, 1.0, 1.0, 0.24)"),
            "blur-background": not gentle,
            "animate-icons-unmute": not gentle,
            "open-app-animation": not gentle,
            "animation-magnify": 0.48,
            "animation-rise": 0.50,
            "animation-spread": 0.46,
            "lamp-app-animation": not gentle,
            "customize-topbar": False,
        }.items()})
        # The Golden Gate backend is part of this same dock extension. Its
        # settings live in this schema (dock-padding was renamed dock-padding-px
        # because the Tahoe dock owns that key as a double), and the backend is
        # selectable at runtime/auto without installing Golden Gate's dock twice.
        values.update({TAHOE_DOCK_SETTINGS + key: value for key, value in {
            "dock-icon-size": 48,
            "dock-spacing": 6,
            "dock-padding-px": 6,
            "dock-edge-margin": 14,
            "dock-radius": 22,
            "dock-magnification": 1.0 if gentle else 1.45,
            "dock-dodge": True,
            "dock-autohide": False,
            "dock-autohide-speed": 0.25,
            "dock-indicator-style": "dot",
            "dock-running-indicator": True,
            "dock-liquid-glass": True,
            "dock-liquid-glass-color": extras.ACCENTS[args.accent][2 if args.light else 1],
            "dock-liquid-glass-alpha": dock_opacity,
            "dock-liquid-glass-highlight": 0.38 if gentle else 0.60,
            "dock-liquid-glass-bounce": not gentle,
            "dock-blur-sigma": 0 if gentle else 16,
            "dock-launch-animation": not gentle,
            "dock-launch-scale": 1.35,
            "dock-launch-bounce": 0.55,
            "dock-launch-duration": 260,
            "dock-show-trash": True,
            "dock-show-minimized-windows": True,
            "dock-minimize-to-app-icon": False,
            "dock-stack-folders": ["Downloads"],
            "dock-stack-display": "grid",
            "dock-minimize-effect": "none" if gentle or getattr(args, "genie", False) else "genie",
            "dock-minimize-genie-effect": "genie" if getattr(args, "genie", False) else "scale",
            "dock-minimize-genie-duration": 430.0,
            "dock-minimize-genie-x-tiles": 4.0,
            "dock-minimize-genie-y-tiles": 4.0,
            "dock-minimize-genie-split": 1.0,
            "dock-minimize-scale-duration": 240.0,
            "hide-native-dash": False,
            "dock-backend": getattr(args, "dock", "auto"),
            "dock-recent-apps": ["org.gnome.Calculator.desktop"],
        }.items()})

        # Keep the user's existing dock tweaks when upgrading or updating. The
        # new choices (palette, reduced motion, genie, backend) stay in control
        # of the appearance/effect keys; icon sizes, padding, labels, stacks and
        # positions keep their previous values.
        def preserve(old_prefix, mapping):
            for old_key, new_key in mapping.items():
                old = read_key(old_prefix + old_key)
                if old is not None:
                    values[TAHOE_DOCK_SETTINGS + new_key] = old

        preserve(TAHOE_DOCK_SETTINGS, {
            "icon-size": "icon-size",
            "icon-spacing": "icon-spacing",
            "border-radius": "border-radius",
            "dock-padding": "dock-padding",
            "dock-location": "dock-location",
            "panel-mode": "panel-mode",
            "autohide-dash": "autohide-dash",
            "autohide-dodge": "autohide-dodge",
            "apps-icon": "apps-icon",
            "apps-icon-front": "apps-icon-front",
            "trash-icon": "trash-icon",
            "downloads-icon": "downloads-icon",
            "hide-labels": "hide-labels",
            "customize-label": "customize-label",
            "label-border-radius": "label-border-radius",
            "label-border-thickness": "label-border-thickness",
            "running-indicator-style": "running-indicator-style",
            "edge-distance": "edge-distance",
        })
        preserve(GG_SETTINGS, {
            "dock-padding": "dock-padding-px",
            "dock-icon-size": "dock-icon-size",
            "dock-spacing": "dock-spacing",
            "dock-edge-margin": "dock-edge-margin",
            "dock-radius": "dock-radius",
            "dock-dodge": "dock-dodge",
            "dock-autohide": "dock-autohide",
            "dock-autohide-speed": "dock-autohide-speed",
            "dock-indicator-style": "dock-indicator-style",
            "dock-running-indicator": "dock-running-indicator",
            "dock-liquid-glass-color": "dock-liquid-glass-color",
            "dock-liquid-glass-alpha": "dock-liquid-glass-alpha",
            "dock-liquid-glass-highlight": "dock-liquid-glass-highlight",
            "dock-launch-scale": "dock-launch-scale",
            "dock-launch-bounce": "dock-launch-bounce",
            "dock-launch-duration": "dock-launch-duration",
            "dock-show-trash": "dock-show-trash",
            "dock-show-minimized-windows": "dock-show-minimized-windows",
            "dock-minimize-to-app-icon": "dock-minimize-to-app-icon",
            "dock-stack-folders": "dock-stack-folders",
            "dock-stack-display": "dock-stack-display",
            "dock-minimize-genie-duration": "dock-minimize-genie-duration",
            "dock-minimize-genie-x-tiles": "dock-minimize-genie-x-tiles",
            "dock-minimize-genie-y-tiles": "dock-minimize-genie-y-tiles",
            "dock-minimize-genie-split": "dock-minimize-genie-split",
            "dock-minimize-scale-duration": "dock-minimize-scale-duration",
            "hide-native-dash": "hide-native-dash",
            "dock-opacity": "dock-opacity",
            "dock-brightness": "dock-brightness",
        })
    if args.spotlight:
        values[SHELL + "extensions/spotlight/theme-preference"] = "default"
    if args.widgets:
        for widget in ("clock", "calendar"):
            values[WIDGET_SETTINGS + "show-" + widget] = args.widgets in (widget, "both")
    return values


def macos_cc_panel_values(args):
    """Values that stop the CC extension duplicating Darwin Glass's panel.

    The extension's own panel defaults all include status icons. Darwin Glass
    owns Wi-Fi/Bluetooth/Battery, and with --spotlight it owns Spotlight too.
    Keep the CC button and (when Tahoe Spotlight is off) the extension's
    Spotlight; leave everything else to the extension's preferences.
    """
    base = "/" + MACOS_CC_SCHEMA.replace(".", "/") + "/"
    values = {
        base + "show-panel-spotlight": "false" if bool(getattr(args, "spotlight", False)) else "true",
    }
    for key in MACOS_CC_DUPLICATE_PANEL_KEYS:
        values[base + key] = "false"
    return values


def extension_lists(args, additions, reuse=()):
    activate = [GG]
    suspend = list(CONFLICTS)
    if args.spotlight:
        activate.append(SPOTLIGHT)
        suspend.append("search-light@icedman.github.com")
    if args.widgets:
        activate.append(WIDGETS)
    if args.edge_glow:
        activate.append(EDGE_GLOW)
    if args.disable_widgets:
        suspend.extend((WIDGETS, extras.GLASS_WIDGETS))
    if args.widgets or extras.GLASS_WIDGETS in additions:
        suspend.append("ding@rastersoft.com")
    if MACOS_CC in additions:
        suspend.append("search-light@icedman.github.com")
    activate.extend((*additions, *reuse))
    if args.tray and any(item in extras.TRAY_EXTENSIONS for item in activate):
        suspend.extend(extras.TRAY_EXTENSIONS)
    suspend = [uuid for uuid in suspend if uuid not in activate]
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


def local_wallpaper_path(raw):
    if not raw:
        return None
    try:
        value = ast.literal_eval(raw)
        if not isinstance(value, str):
            return None
        uri = urlsplit(value)
        path = unquote(uri.path)
    except (SyntaxError, ValueError):
        return None
    if uri.scheme == "file" and uri.netloc in ("", "localhost") and path.startswith("/") and "\x00" not in path:
        return Path(os.path.normpath(path))
    return None


def repair_wallpapers(removing=()):
    removing = tuple(path.absolute() for path in removing)
    themes = tuple((DATA / name).absolute() for name in ("darwin-glass", "coastal-glass"))
    reset = False
    for key in WALLPAPER_URIS:
        path = local_wallpaper_path(read_key(key))
        if path is None:
            continue
        stale = any(path.is_relative_to(root) for root in removing) or (
            any(path.is_relative_to(root) for root in themes) and not path.exists()
        )
        if stale:
            write_key(key, None)
            reset = True
    return reset


def write_diagnostics(output=None):
    from darwin_diagnostics import capture, report, save_report

    installation = {"record": "not found"}
    for journal in (JOURNAL, LEGACY_JOURNAL):
        try:
            state = json.loads(journal.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            installation["record"] = "unreadable"
            break
        if not isinstance(state, dict):
            installation["record"] = "invalid"
            break
        installation = {
            "record": "found",
            **{key: state[key] for key, allowed in {
                "phase": ("installing", "installed"),
                "dock": ("tahoe", "golden-gate"),
                "palette": tuple(PALETTES),
                "effect": EFFECTS,
                "greeter": (True, False),
            }.items() if key in state and state[key] in allowed},
        }
        break

    wallpapers = {}
    theme_dirs = tuple((DATA / name).absolute() for name in ("darwin-glass", "coastal-glass"))
    for label, key in zip(("Desktop (light)", "Desktop (dark)", "Legacy lock screen"), WALLPAPER_URIS):
        raw = capture("dconf", "read", key)
        path = local_wallpaper_path(raw)
        if path is not None:
            kind = "Darwin Glass" if any(path.is_relative_to(folder) for folder in theme_dirs) else "other"
            wallpapers[label] = f"{kind} file ({'present' if path.is_file() else 'missing'})"
        else:
            wallpapers[label] = "unavailable" if raw is None else "other URI" if raw else "session default"

    extensions = (TAHOE_DOCK, TAHOE_DOCK_SOURCE, GG, SPOTLIGHT, extras.LOCK,
                  "ubuntu-dock@ubuntu.com", "dash-to-dock@micxgx.gmail.com", "ding@rastersoft.com")
    saved = save_report(report(ROOT, installation, wallpapers, extensions), output)
    print(f"Diagnostics saved to {saved}")
    return saved


def rollback(state, journal=JOURNAL, interrupted=False):
    if state.get("pending_preferences"):
        from darwin_preferences import recover
        recover(state, journal, read_key, write_key, save)
    firefox = state.get("firefox")
    if firefox:
        extras.require_closed_firefox(Path(firefox["profile"]))
    if state.get("greeter") and (not interrupted or system.greeter_status(run, state["owner"]) == "owned"):
        system.change_greeter("remove", state["owner"])
    files = state.get("files", ())
    fonts = DATA / "fonts"
    font_records = [record for record in files if Path(record["path"]).parent == fonts]
    extras.restore_files([record for record in files if Path(record["path"]).parent != fonts])
    if firefox and not interrupted:
        extras.restore_firefox_preference(firefox)
    for key, record in reversed(list(state["keys"].items())):
        if record.get("pending"):
            # Never applied, so the current value is still the original one.
            continue
        current = read_key(key)
        if key.startswith(OWNED_EXTENSION_KEYS) and not interrupted and current != record["before"]:
            write_key(key, record["before"])
            continue
        if interrupted or current == record["applied"]:
            if current != record["before"]:
                write_key(key, record["before"])
        elif "members" in record:
            schema = "org.gnome.desktop.app-folders" if key == extras.APP_FOLDER_LIST else "org.gnome.shell"
            effective = run("gsettings", "get", schema, key.rsplit("/", 1)[1], capture=True).strip()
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
    # A running terminal must receive its original font setting before theme fonts disappear.
    extras.restore_files(font_records)
    if font_records and shutil.which("fc-cache"):
        try:
            run("fc-cache", "-f", str(fonts))
        except subprocess.CalledProcessError:
            print("Could not refresh the font cache. Reopen the terminal after logging in again.")
    owned_paths = []
    for name in reversed(state["paths"]):
        target = Path(name)
        marker = target / f".{journal.parent.name}-owner"
        if not target.is_symlink() and marker.is_file() and marker.read_text() == state["owner"]:
            owned_paths.append(target)
    if repair_wallpapers(owned_paths):
        print("Cleared wallpaper settings that pointed to missing or removed Darwin Glass files.")
    for target in owned_paths:
        shutil.rmtree(target)
    PENDING.unlink(missing_ok=True)
    journal.unlink()


def publish_directory(staged, target):
    try:
        staged.rename(target)
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
        # A Flatpak's app data can live on a different filesystem than XDG_DATA_HOME.
        with tempfile.TemporaryDirectory(prefix=".darwin-glass-", dir=target.parent) as work:
            local = Path(work) / "theme"
            shutil.copytree(staged, local, symlinks=True)
            if os.path.lexists(target):
                raise RuntimeError(f"Destination appeared during installation: {target}")
            local.rename(target)


def validate_environment(args, checks, missing_tools=False):
    for name, ok, detail, critical in checks:
        if ok or not critical:
            continue
        # Local checkouts replace downloads, and a dry run never fetches.
        if name == "network" and (args.sources or args.dry_run):
            continue
        if missing_tools and (name == "required commands" or
                              (name == "extensions enabled" and not shutil.which("gsettings"))):
            continue
        raise RuntimeError(detail)


def recoverable_paths():
    extensions = DATA / "gnome-shell/extensions"
    icon_names = ("Darwin-Glass-WhiteSur", "Darwin-Glass-WhiteSur-dark", "Darwin-Glass-WhiteSur-light")
    known = [
        DATA / "darwin-glass", extensions / extras.LOCK, extensions / WIDGETS, extensions / TAHOE_DOCK,
        *(DATA / "icons" / name for name in icon_names),
        *(DATA / "themes" / f"Darwin-Glass-{theme}-{color}"
          for theme in ("WhiteSur", "Tahoe") for color in ("Dark", "Light")),
    ]
    candidates = [
        *(path for parent in (DATA / "icons", DATA / "themes", extensions) for path in parent.glob("*")),
        CONFIG / "Kvantum/MacTahoe",
        *(HOME / ".var/app").glob(f"*/config/{extras.FLATPAK_THEME_DIR}"),
    ]
    marked = [
        path for path in candidates
        if not path.is_symlink() and any(
            (path / marker).is_file() and not (path / marker).is_symlink()
            for marker in (".darwin-glass-owner", ".coastal-glass-owner")
        )
    ]
    return [path for path in dict.fromkeys([*known, *marked]) if os.path.lexists(path)]


def occupied_error(target, replace_old):
    """Explain a folder that blocks the install, naming it and giving the command to move it aside."""
    name = target.name
    try:
        name = json.loads((target / "metadata.json").read_text()).get("name") or name
    except (OSError, ValueError, AttributeError):
        pass
    leftovers = HOME / "darwin-glass-leftovers"
    move = f"mkdir -p {shlex.quote(str(leftovers))} && mv {shlex.quote(str(target))} {shlex.quote(str(leftovers))}/"
    if replace_old:
        # --replace-old already moved every folder an earlier Darwin Glass install left behind.
        cause = (f"{name} is already installed at {target}, and Darwin Glass did not install it. "
                 "Darwin Glass needs to put its own copy there.")
    else:
        cause = (f"Something is already installed at {target}. If an earlier Darwin Glass install "
                 "left it, run the install again with --replace-old.")
    return RuntimeError(
        f"{cause}\nTo move it aside and keep it, run:\n  {move}\n"
        f"Then install again. After you remove Darwin Glass, you can move it back from {leftovers}."
    )


@contextmanager
def back_up_old_files(paths, dry_run):
    if dry_run:
        for path in paths:
            print(f"Would back up: {path}")
        yield
        return
    if not paths:
        yield
        return
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    backup = Path(tempfile.mkdtemp(prefix="backup-", dir=STATE))
    print(f"Backing up old Darwin Glass files to {backup}", flush=True)
    moved = []
    try:
        for path in paths:
            if not os.path.lexists(path):
                continue
            destination = backup / path.absolute().relative_to("/")
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(path, destination)
            moved.append((path, destination))
        yield
    except (Exception, KeyboardInterrupt):
        for path, destination in reversed(moved):
            if os.path.lexists(path):
                print(f"Could not restore {path}. The backup remains at {destination}.")
                continue
            try:
                shutil.move(destination, path)
            except OSError as error:
                print(f"Could not restore {path}: {error}. The backup remains at {destination}.")
        raise


INSTALL_OPTIONS = DATA / "darwin-glass" / "install-options.json"


def collapse_options(options):
    """Keep one copy of each option; a later value replaces an earlier one.

    install.sh update appends your new choices after the saved ones, so without this
    every changed choice (such as --effect) would be saved again on top of the old one.
    """
    pairs = []
    index = 0
    while index < len(options):
        option = options[index]
        value = None
        if (option.startswith("--") and "=" not in option and index + 1 < len(options)
                and not options[index + 1].startswith("--")):
            value = options[index + 1]
            index += 1
        index += 1
        pairs = [pair for pair in pairs if pair[0] != option] + [(option, value)]
    return [item for option, value in pairs for item in ((option,) if value is None else (option, value))]


def save_install_options(options):
    """Remember the flags of the last successful install, so an update reinstalls the same way."""
    kept = collapse_options([option for option in options if option not in ("--replace-old", "--dry-run")])
    INSTALL_OPTIONS.parent.mkdir(parents=True, exist_ok=True)
    temporary = INSTALL_OPTIONS.with_suffix(".tmp")
    temporary.write_text(json.dumps(kept), encoding="utf-8")
    os.replace(temporary, INSTALL_OPTIONS)


def apply(args):
    configure_system = args.system and system.is_ubuntu()
    if args.system and not configure_system:
        print("Automatic package and login theme setup is available on Ubuntu.")
    checks = check_environment()
    tools_missing = any(name == "required commands" and not ok for name, ok, _, _ in checks)
    validate_environment(args, checks, missing_tools=configure_system)
    match = re.search(r"GNOME Shell\s+(\d+)", run("gnome-shell", "--version", capture=True))

    install_greeter = False
    if configure_system:
        packages, needs_kvantum = system.package_plan(args, match[1], run)
        if args.dry_run:
            if packages or needs_kvantum:
                planned = packages + (["Kvantum"] if needs_kvantum else [])
                print("Would install Ubuntu packages: " + ", ".join(planned))
        else:
            system.install_packages(packages, needs_kvantum)
            if tools_missing:
                validate_environment(args, check_environment())
        if args.greeter:
            greeter = system.greeter_status(run)
            install_greeter = greeter == "available"
            if install_greeter and args.dry_run:
                print("Would install the Ubuntu GDM login theme.")
            elif install_greeter:
                require(("sudo", "gresource", "glib-compile-resources"))
            elif greeter == "existing":
                print("Preserving the existing Darwin Glass greeter.")
            else:
                print("The Ubuntu GDM theme alternative is unavailable on this system.")
        if args.dry_run and tools_missing:
            print("The desktop plan requires the Ubuntu utilities listed above.")
            return

    old_files = recoverable_paths() if args.replace_old else []
    with back_up_old_files(old_files, args.dry_run):
        apply_desktop(args, match[1], install_greeter, old_files)


def apply_desktop(args, shell_version, install_greeter, old_files):
    color = "Light" if args.light else "Dark"
    palette = PALETTES[args.palette]
    wallpaper = DATA / "darwin-glass" / palette.wallpaper
    accent = extras.ACCENTS[args.accent][0]
    base_theme = f"{'Tahoe' if args.app_theme == 'tahoe' else 'WhiteSur'}-{color}"
    if args.app_theme != "tahoe" and args.solid:
        # --solid selects WhiteSur's solid variant, which is less see-through.
        base_theme += "-solid"
    if args.font_dir and not args.font_name:
        raise RuntimeError('--font-dir also needs --font-name, for example "SF Pro Display 11".')
    fonts_user = sorted(path for path in args.font_dir.iterdir() if path.suffix.lower() in (".otf", ".ttf")) if args.font_dir else []
    if args.font_dir and not fonts_user:
        raise RuntimeError(f"No .otf or .ttf fonts found in {args.font_dir}.")
    font_target = DATA / "fonts" / "darwin-glass" if fonts_user else None

    theme = f"Darwin-Glass-{base_theme}"
    icon_base = "Darwin-Glass-WhiteSur"
    icon = f"{icon_base}-{color.lower()}"
    icons = [icon_base, f"{icon_base}-light", f"{icon_base}-dark"]
    extensions = DATA / "gnome-shell/extensions"
    additions = [extras.LOCK]
    reuse = []
    search_dirs = extras.extension_dirs(DATA)
    # The Tahoe dock extension is the one Darwin Glass dock extension. Its
    # backend is selected at runtime (auto/tahoe/golden-gate), so Golden Gate's
    # dock module is never installed as a second, competing dock.
    tahoe_dock = True
    if args.dock == "golden-gate":
        print("Using the Darwin Glass Dock with the Golden Gate backend.")
    else:
        print("Using the Darwin Glass Dock with automatic backend selection.")
    additions.append(TAHOE_DOCK)
    if args.tray:
        existing = extras.compatible_extension(search_dirs, extras.TRAY_EXTENSIONS, shell_version)
        if existing:
            reuse.append(existing)
        elif not any((folder / extras.APPINDICATOR).exists() for folder in search_dirs):
            additions.append(extras.APPINDICATOR)
        else:
            print("The installed AppIndicator extension does not declare support for this GNOME version.")
    if args.expanded:
        additions.extend((extras.ORBIT, extras.JUST_PERFECTION))
        if not args.reduced_motion:
            additions.append(extras.BLUR)
            if not args.disable_widgets:
                if shell_version in {"48", "49", "50"}:
                    additions.append(extras.GLASS_WIDGETS)
                else:
                    print("The enhanced widget bundle declares GNOME 48–50. Darwin Glass widgets remain available.")
    if args.control_center:
        additions.append(MACOS_CC)
        print("Including the macOS Control Center + Notification Center extension.")
    if args.rounded_corners:
        if shell_version in {"48", "49", "50"}:
            additions.append(extras.ROUNDED)
        else:
            print("Rounded corners declare GNOME 48–50; skipped on this Shell.")
    if args.genie:
        additions.append(extras.MAGIC_LAMP)
    if args.wobbly:
        if shell_version in {"49", "50", "51"}:
            additions.append(extras.WOBBLY)
        else:
            print("Wobbly windows declare GNOME 49–51; skipped on this Shell.")
    if args.shell_theme:
        existing = extras.compatible_extension(search_dirs, (extras.USER_THEME,), shell_version)
        if existing:
            reuse.append(existing)
        elif shell_version in {"50", "51"} and not any((folder / extras.USER_THEME).exists() for folder in search_dirs):
            additions.append(extras.USER_THEME)
        else:
            print("Install the User Themes extension for this GNOME version to enable the optional Shell theme.")
    use_shell_theme = extras.USER_THEME in (*additions, *reuse)
    build_user_themes_51 = shell_version == "51" and extras.USER_THEME in additions
    tahoe_extensions = [uuid for uuid in additions if uuid not in (extras.LOCK, extras.WOBBLY, MACOS_CC)
                        and (uuid != extras.USER_THEME or not build_user_themes_51)]
    flatpak_configs = extras.flatpak_configs(HOME, run) if args.flatpak_gtk else []
    use_mactahoe = args.app_theme == "tahoe" or args.expanded or use_shell_theme or bool(flatpak_configs)
    qt_theme = CONFIG / "Kvantum/MacTahoe"
    install_qt_theme = False
    if args.qt_theme:
        if not shutil.which("kvantummanager"):
            print("Kvantum Manager is required for the optional Qt app theme.")
        elif qt_theme.parent.is_symlink() or os.path.lexists(qt_theme):
            print(f"Preserving the existing Kvantum theme at {qt_theme}.")
        else:
            install_qt_theme = True
    dirs = [DATA / "themes" / theme, *(DATA / "icons" / name for name in icons),
            DATA / "darwin-glass", extensions / GG]
    if args.spotlight:
        dirs.append(extensions / SPOTLIGHT)
    if args.widgets:
        dirs.append(extensions / WIDGETS)
    if args.edge_glow:
        dirs.append(extensions / EDGE_GLOW)
    dirs.extend(extensions / uuid for uuid in additions)
    if args.cursor:
        dirs.append(DATA / "icons" / extras.CURSOR_THEME)
    if use_shell_theme:
        dirs.append(DATA / "themes" / f"Tahoe-{color}")
    dirs.extend(config / extras.FLATPAK_THEME_DIR for config in flatpak_configs)
    if install_qt_theme:
        dirs.append(qt_theme)
    for target in dirs:
        if os.path.lexists(target) and args.replace_old and not args.dry_run and target in old_files:
            # Leftovers from an earlier Darwin Glass install are moved aside, not deleted.
            backup = DATA / "darwin-glass-backup" / time.strftime("%Y%m%d-%H%M%S") / target.name
            backup.parent.mkdir(parents=True, exist_ok=True)
            target.rename(backup)
            print(f"Moved the old {target.name} to {backup}")
            continue
        if os.path.lexists(target) and not (args.dry_run and target in old_files):
            raise occupied_error(target, args.replace_old)

    if font_target and os.path.lexists(font_target):
        raise occupied_error(font_target, args.replace_old)

    if args.dry_run:
        print("Darwin Glass dry run — no changes will be made.\n")
        print(f"Surface effect: {args.effect}")
        print(f"Color palette: {args.palette}")
        planned = {name for name in SOURCES}
        if not (args.wallpapers_extra or args.spotlight or tahoe_extensions):
            planned.discard("tahoe")
        if not build_user_themes_51:
            planned.discard("user-themes")
        if not use_mactahoe:
            planned.discard("mactahoe")
        if not install_qt_theme:
            planned.discard("mactahoe-qt")
        if args.app_theme == "tahoe":
            planned.discard("whitesur")
        if not args.cursor:
            planned.discard("cursors")
        if not args.fonts:
            planned.discard("fonts")
        if extras.WOBBLY not in additions:
            planned.discard("wobbly")
        if args.sources:
            print(f"Would use local sources: {args.sources}")
        else:
            print("Would fetch: " + ", ".join(
                f"{SOURCES[name][0]}@{SOURCES[name][1][:9]}" for name in sorted(planned)))
        print("\nWould install:")
        for target in dirs:
            print(f"  {target}")
        if args.fonts:
            print(f"  {DATA}/fonts/ (Inter + JetBrains Mono, user-space)")
        if font_target:
            print(f"  {font_target}/ (your fonts, for this user account)")
        values = settings(args, theme, icon, wallpaper, tahoe_dock)
        if MACOS_CC in additions:
            values.update(macos_cc_panel_values(args))
        if args.expanded:
            print("\nExpanded modules configure GTK4, Firefox, the lock screen, icon overrides, blur and widgets during staging.")
        if extras.ROUNDED in additions:
            values.update(extras.rounded_settings())
        if args.cursor:
            values[DESKTOP + "interface/cursor-theme"] = extras.CURSOR_THEME
        if args.fonts:
            values.update(extras.FONT_SETTINGS)
        if font_target:
            values[DESKTOP + "interface/font-name"] = args.font_name
            values[DESKTOP + "interface/document-font-name"] = args.font_name
            values[DESKTOP + "wm/preferences/titlebar-font"] = args.font_name
        if args.edge_glow:
            values[EDGE_GLOW_SETTINGS + "glow-enabled"] = True
        lists = extension_lists(args, additions, reuse)
        if args.expanded or args.app_grid:
            grid, folders = extras.app_grid_settings(run, DATA, with_folders=args.app_grid)
            values.update(grid)
            lists.update(folders)
        for key, (_, after) in lists.items():
            values[key] = after
        print("\nWould apply settings:")
        for key, value in values.items():
            before = read_key(key)
            print(f"  {key}\n    before: {before or '(unset)'}\n    after:  {variant(value)}")
        print("\nRe-run without --dry-run to apply.")
        return

    DATA.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".darwin-glass-", dir=DATA) as work:
        staging = Path(work)
        staged_icons = staging / "staged-icons"
        staged_icons.mkdir()
        staged_theme = staging / base_theme
        if use_mactahoe:
            mactahoe = source("mactahoe", staging, args.sources)
            releases = staging / "mactahoe-releases"
            releases.mkdir()
            variants = ("Light", "Dark") if args.expanded or flatpak_configs else (color,)
            for variant_name in variants:
                run("tar", "-xJf", mactahoe / "release" / f"MacTahoe-{variant_name}.tar.xz",
                    "--no-same-owner", "--no-same-permissions", "-C", releases)
            selected_theme = releases / f"MacTahoe-{color}"
            license_file = mactahoe / "COPYING"
        if args.app_theme == "tahoe":
            extras.stage_tahoe_gtk3(selected_theme, staged_theme, theme, license_file)
        else:
            whitesur = source("whitesur", staging, args.sources)
            run("tar", "-xJf", whitesur / "release" / f"{base_theme}.tar.xz",
                "--no-same-owner", "--no-same-permissions", "-C", staging)
            index = staged_theme / "index.theme"
            index.write_text(index.read_text().replace(base_theme, theme))
            shutil.copy2(whitesur / "COPYING", staged_theme / "COPYING")
        if not (staged_theme / "gtk-3.0/gtk.css").is_file():
            raise RuntimeError("The selected GTK theme is missing its GTK3 stylesheet.")
        extras.apply_gtk_palette(staged_theme / "gtk-3.0", palette, args.light, accent, "gtk-3.0")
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
        for name in icons:
            if not (staged_icons / name / "index.theme").is_file():
                raise RuntimeError(f"WhiteSur did not build the expected icon theme {name}.")
        assets = staging / "wallpaper"
        shutil.copytree(ROOT / "assets", assets)
        if args.wallpaper:
            shutil.copy2(args.wallpaper, assets / wallpaper_name)
        golden = source("golden-gate", staging, args.sources)
        stage_extension(golden / "core/extension", staging / GG, shell_version, GG)
        integrate_panel(staging / GG)
        extras.stage_battery_percentage(staging / GG, replace_once)
        extras.stage_safe_panel_restore(staging / GG, replace_once)
        extras.stage_surface_effect(staging / GG, ROOT, args.effect, args.reduced_motion, replace_once)
        extras.stage_golden_dock_interactions(staging / GG, ROOT, replace_once)
        extras.stage_panel_palette(staging / GG, palette, replace_once)
        extras.expand_dock(staging / GG, ROOT / "appearance", replace_once)
        if args.expanded:
            extras.expand_panel(staging / GG, replace_once)
        if args.tray:
            extras.keep_panel_tray(staging / GG, replace_once, expanded=args.expanded)
        for notice in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
            shutil.copy2(golden / notice, staging / GG / notice)
        staged_paths = [staged_theme, *(staged_icons / name for name in icons), assets, staging / GG]
        tahoe_paths = [f"/extensions/{TAHOE_DOCK_SOURCE if uuid == TAHOE_DOCK else uuid}/"
                       for uuid in tahoe_extensions]
        if args.spotlight:
            tahoe_paths.append(f"/extensions/{SPOTLIGHT}/")
        if args.wallpapers_extra:
            tahoe_paths.extend(f"/wallpapers/{name}" for name in extras.WALLPAPER_EXTRAS)
        if args.expanded:
            tahoe_paths.append("/icons/MacOS-Like-Dark/apps/scalable/Liner.svg")
        if extras.BLUR in additions:
            tahoe_paths.append("/configs/extensions.dconf")
        tahoe = source("tahoe", staging, args.sources, tahoe_paths) if tahoe_paths else None
        if args.spotlight:
            stage_extension(tahoe / "extensions" / SPOTLIGHT, staging / SPOTLIGHT, shell_version, SPOTLIGHT)
            integrate_spotlight(staging / SPOTLIGHT / "extension.js")
            stage_spotlight_effect(staging / SPOTLIGHT, args.effect)
            extras.stage_shell_palette(staging / SPOTLIGHT, palette, "spotlight")
            staged_paths.append(staging / SPOTLIGHT)
        if args.widgets:
            stage_extension(ROOT / "extensions" / WIDGETS, staging / WIDGETS, shell_version, WIDGETS)
            if args.effect != "glass":
                replace_once(staging / WIDGETS / "extension.js", "style_class: 'darwin-glass-widgets',",
                             f"style_class: 'darwin-glass-widgets {extras.effect_classes(args.effect)}',")
                extras.append_surface_styles(staging / WIDGETS, ROOT)
            extras.stage_shell_palette(staging / WIDGETS, palette, "widgets")
            staged_paths.append(staging / WIDGETS)
        if args.edge_glow:
            stage_extension(ROOT / "extensions" / EDGE_GLOW, staging / EDGE_GLOW, shell_version, EDGE_GLOW)
            staged_paths.append(staging / EDGE_GLOW)
        for extension_id in additions:
            if extension_id == TAHOE_DOCK:
                stage_extension(tahoe / "extensions" / TAHOE_DOCK_SOURCE,
                                staging / TAHOE_DOCK, shell_version, TAHOE_DOCK_SOURCE,
                                configure=lambda dock: configure_tahoe_dock(dock, args.effect, args.reduced_motion))
                # The Tahoe dock is the only dock. No Golden Gate backup dock is added:
                # the watchdog used to turn Golden Gate's dock on when Tahoe failed, which
                # showed two docks at once.
                staged_paths.append(staging / TAHOE_DOCK)
                continue
            if extension_id == extras.USER_THEME and build_user_themes_51:
                checkout = source("user-themes", staging, args.sources)
                extension_source = staging / "built-user-themes"
                build_user_themes(checkout, extension_source)
            elif extension_id == extras.WOBBLY:
                extension_source = source("wobbly", staging, args.sources)
            else:
                if extension_id == MACOS_CC:
                    extension_source = ROOT / "vendor" / MACOS_CC
                else:
                    root = ROOT if extension_id == extras.LOCK else tahoe
                    extension_source = root / "extensions" / extension_id
            stage_extension(extension_source, staging / extension_id, shell_version, extension_id)
            if extension_id == extras.LOCK:
                shutil.copy2(assets / palette.wallpaper, staging / extension_id / palette.wallpaper)
                extras.stage_shell_palette(staging / extension_id, palette, "lock")
            if extension_id == extras.ORBIT:
                # Darwin Glass manages this actor and its cleanup.
                replace_once(staging / extension_id / "extension.js", "        _applyMacKeyboardIcon();\n", "")
            if extension_id == extras.GLASS_WIDGETS:
                rename_widget_glass_gtypes(staging / extension_id, replace_once)
            staged_paths.append(staging / extension_id)
        if args.cursor:
            cursors = source("cursors", staging, args.sources)
            staged_cursors = staging / "staged-cursors"
            shutil.copytree(cursors / "cursors/dist-dark", staged_cursors)
            shutil.copy2(cursors / "cursors/LICENSE", staged_cursors / "LICENSE")
            staged_paths.append(staged_cursors)
        if args.wallpapers_extra:
            for name in extras.WALLPAPER_EXTRAS:
                shutil.copy2(tahoe / "wallpapers" / name, assets / name)
        if use_shell_theme:
            staged_theme_dir = staging / "staged-shell-theme"
            if not (selected_theme / "gnome-shell/gnome-shell.css").is_file():
                raise RuntimeError("MacTahoe is missing its GNOME Shell stylesheet.")
            shutil.copytree(selected_theme / "gnome-shell", staged_theme_dir / "gnome-shell", symlinks=True)
            shutil.copy2(license_file, staged_theme_dir / "COPYING")
            staged_paths.append(staged_theme_dir)

        if font_target:
            # Fonts are copied into their own folder so removal can delete them.
            staged_fonts = staging / "fonts"
            staged_fonts.mkdir()
            for font in fonts_user:
                shutil.copy2(font, staged_fonts / font.name)
            dirs.append(font_target)
            staged_paths.append(staged_fonts)

        files = []
        if flatpak_configs:
            flatpak_theme = staging / "flatpak-theme"
            extras.stage_flatpak_gtk(flatpak_theme, releases, ROOT / "appearance", license_file, args)
            for index, config in enumerate(flatpak_configs):
                destination = staging / f"flatpak-theme-{index}"
                shutil.copytree(flatpak_theme, destination, symlinks=True)
                staged_paths.append(destination)
                extras.prepare_flatpak_gtk(files, config, args.light)
        if install_qt_theme:
            qt_source = source("mactahoe-qt", staging, args.sources)
            staged_qt = staging / "staged-kvantum"
            shutil.copytree(qt_source / "Kvantum/MacTahoe", staged_qt)
            shutil.copy2(qt_source / "LICENSE", staged_qt / "LICENSE")
            extras.apply_qt_palette(staged_qt, palette)
            staged_paths.append(staged_qt)
            extras.prepare_qt_theme(files, CONFIG, args.light)
        if args.fonts:
            fonts_source = source("fonts", staging, args.sources)
            for relative in extras.FONT_FILES + extras.FONT_LICENSES:
                font_file = fonts_source / relative
                if not font_file.is_file():
                    raise RuntimeError(f"google/fonts is missing {relative}.")
                name = f"{font_file.parent.name}-{font_file.name}" if relative in extras.FONT_LICENSES else font_file.name
                extras.owned_file(files, DATA / "fonts" / name,
                                  font_file.read_bytes())
        firefox = None
        if args.expanded or args.firefox_profile:
            profile = extras.firefox_profile(HOME, args.firefox_profile)
            if profile:
                firefox = extras.prepare_firefox(files, profile, ROOT / "appearance", args.effect, palette)

        values = settings(args, theme, icon, wallpaper, tahoe_dock)
        if MACOS_CC in additions:
            values.update(macos_cc_panel_values(args))
        if args.cursor:
            values[DESKTOP + "interface/cursor-theme"] = extras.CURSOR_THEME
        if args.fonts:
            values.update(extras.FONT_SETTINGS)
        if extras.ROUNDED in additions:
            values.update(extras.rounded_settings())
        if use_shell_theme:
            values[SHELL + "extensions/user-theme/name"] = f"Tahoe-{color}"
        if font_target:
            values[DESKTOP + "interface/font-name"] = args.font_name
            values[DESKTOP + "interface/document-font-name"] = args.font_name
            values[DESKTOP + "wm/preferences/titlebar-font"] = args.font_name
        if args.expanded:
            extras.copy_gtk(releases, assets / "mactahoe-gtk4", license_file, palette, accent)
            liner = tahoe / "icons/MacOS-Like-Dark/apps/scalable/Liner.svg"
            if liner.is_file():
                shutil.copy2(liner, staged_icons / icon_base / "apps/scalable/Liner.svg")
                run("gtk-update-icon-cache", "-f", staged_icons / icon_base)
            extras.prepare_gtk(files, CONFIG, ROOT / "appearance", DATA / "darwin-glass/mactahoe-gtk4", args)
            extras.icon_overrides(files, DATA, extras.desktop_dirs(DATA),
                                  staged_icons / icon_base, DATA / "icons" / icon_base)
            values.update(extras.desktop_settings(run, DATA))
            values[SHELL + "extensions/global-menu/hide-app-name"] = True
            values[SHELL + "extensions/global-menu/hide-workspace-indicator"] = False
            # macOS has no Activities button, so hide GNOME's.
            values[SHELL + "extensions/just-perfection/activities-button"] = False
            # Golden Gate's top bar shows its own Wi-Fi/battery/spotlight/CC
            # gear, so hide GNOME's native status menu, a11y and keyboard
            # indicators that otherwise duplicate them on the right side.
            values[SHELL + "extensions/just-perfection/quick-settings"] = False
            values[SHELL + "extensions/just-perfection/accessibility-menu"] = False
            values[SHELL + "extensions/just-perfection/keyboard-layout"] = False
            if extras.BLUR in additions:
                values.update(extras.blur_settings(tahoe / "configs/extensions.dconf", expanded=args.expanded))
            if extras.GLASS_WIDGETS in additions:
                schema = staging / extras.GLASS_WIDGETS / "schemas" / "org.gnome.shell.extensions.liquidglass-widgets.gschema.xml"
                values.update(extras.widget_settings(schema, getattr(args, "weather", None)))
        if args.edge_glow:
            values[EDGE_GLOW_SETTINGS + "glow-enabled"] = True
        lists = extension_lists(args, additions, reuse)
        if args.expanded or args.app_grid:
            grid, folders = extras.app_grid_settings(run, DATA, with_folders=args.app_grid)
            values.update(grid)
            lists.update(folders)
        for key, (_, after) in lists.items():
            values[key] = after
        check_staged_extensions([path for path in staged_paths if "@" in path.name])
        owner = uuid.uuid4().hex
        state = {"phase": "installing", "owner": owner, "effect": args.effect, "palette": args.palette,
                 "dock": "tahoe" if tahoe_dock else "golden-gate",
                 "paths": [], "keys": {}, "files": [],
                 "firefox": firefox}
        save(state)
        try:
            for staged, target in zip(staged_paths, dirs, strict=True):
                (staged / ".darwin-glass-owner").write_text(owner)
                target.parent.mkdir(parents=True, exist_ok=True)
                state["paths"].append(str(target))
                save(state)
                if os.path.lexists(target):
                    raise RuntimeError(f"Destination appeared during installation: {target}")
                publish_directory(staged, target)
            pending = {"keys": {}, "files": []}
            for change in files:
                target = Path(change["path"])
                current, _ = extras.capture_file(target)
                expected = change["before"]
                if expected != extras.encode(current):
                    raise RuntimeError(f"Configuration changed while staging {target}.")
                # Saved now, written at the next sign-in, so the current desktop does not change.
                pending["files"].append({"path": change["path"], "mode": change["mode"],
                                         "data": extras.encode(change["data"])})
                state["files"].append({**{key: value for key, value in change.items() if key != "data"},
                                       "pending": True})
                save(state)
            for key, value in values.items():
                change = {"before": read_key(key), "applied": None, "pending": True}
                if key in lists:
                    before, after = lists[key]
                    change["members"] = {
                        item: item in before for item in sorted(set(before) ^ set(after))
                    }
                state["keys"][key] = change
                pending["keys"][key] = variant(value)
                save(state)
            write_pending(pending)
            launcher = launcher_text().encode()
            extras.atomic_write(LAUNCHER, launcher, 0o755)
            state["files"].append({"path": str(LAUNCHER), "before": None,
                                   "applied": extras.digest(launcher), "mode": 0o755})
            for path, content in ((AUTOSTART, autostart_entry().encode()),
                                  (EARLY_APPLY, early_apply_unit().encode()),
                                  (EARLY_APPLY_HOOK, early_apply_hook().encode())):
                path.parent.mkdir(parents=True, exist_ok=True)
                extras.atomic_write(path, content, 0o644)
                state["files"].append({"path": str(path), "before": None,
                                       "applied": extras.digest(content), "mode": 0o644})
                save(state)
            # Runs at every sign-in while Darwin Glass is installed; remove deletes both files.
            for path, content, mode in ((CRASH_CHECK, crash_check_text().encode(), 0o755),
                                        (CRASH_AUTOSTART, crash_check_entry().encode(), 0o644)):
                path.parent.mkdir(parents=True, exist_ok=True)
                extras.atomic_write(path, content, mode)
                state["files"].append({"path": str(path), "before": None,
                                       "applied": extras.digest(content), "mode": mode})
                save(state)
            if install_greeter:
                state["greeter"] = True
                save(state)
                system.change_greeter("install", owner, palette=args.palette)
            state["phase"] = "installed"
            save(state)
        except (Exception, KeyboardInterrupt) as failure:
            try:
                rollback(state, interrupted=True)
            except Exception as cleanup:
                # Rollback can refuse to run (for example, Firefox is open). Report both
                # errors so the original cause is not hidden. The journal is kept, so
                # `setup` -> restore can finish the cleanup later.
                raise RuntimeError(
                    f"Install failed ({type(failure).__name__}: {failure}). "
                    f"Automatic cleanup also failed: {cleanup}. "
                    "Fix the problem above, then run setup and choose restore."
                ) from failure
            raise
    if font_target and shutil.which("fc-cache"):
        subprocess.run(["fc-cache", "-f", str(font_target)], check=False)
    print("Darwin Glass installed. Restart to finish: the desktop applies at your next sign-in.")
    if install_greeter:
        print("Reboot to load the new Ubuntu sign-in theme.")
    if args.spotlight:
        print("Open Spotlight from the top-bar search button or with Ctrl+Space.")
        print("Type > in Spotlight for actions, or >wifi to open Wi-Fi settings.")
    if flatpak_configs:
        print(f"GTK themes staged for {len(flatpak_configs)} Flatpak apps. Reopen the apps to apply them.")
    if firefox:
        print("Restart Firefox to load its Darwin Glass toolbar.")
    if args.widgets:
        print("Toggle each widget in GNOME Extensions → Darwin Glass Widgets → Preferences.")


def write_pending(pending):
    PENDING.parent.mkdir(parents=True, exist_ok=True)
    extras.atomic_write(PENDING, json.dumps(pending).encode(), 0o600)


# Extensions Darwin Glass builds or edits. A problem in one of these stops the install;
# a problem in an untouched third-party extension is only reported.
PATCHED_EXTENSIONS = {GG, TAHOE_DOCK, SPOTLIGHT, WIDGETS, EDGE_GLOW, extras.LOCK, extras.ORBIT}


def check_staged_extensions(folders):
    """Stop before anything changes if patched extension code would fail in GNOME Shell."""
    import darwin_checks
    print("Checking the extension code before installing it...", flush=True)
    results = darwin_checks.check_extensions(folders)
    blocking = {name: problems for name, problems in results.items() if name in PATCHED_EXTENSIONS}
    for name, problems in results.items():
        if name not in blocking:
            print(f"Note: {name} may not work fully on this GNOME Shell:")
            print("\n".join(f"  {problem}" for problem in problems))
    if blocking:
        lines = "\n".join(f"  {problem}" for problems in blocking.values() for problem in problems)
        raise RuntimeError(
            "Stopped before changing anything: extension code Darwin Glass prepared would fail "
            "in this GNOME Shell and could crash it at sign-in.\n"
            f"{lines}\n"
            "Run git pull for a fixed version, or report this at "
            "https://github.com/R316N-BD/DarwinGlass/issues with the lines above."
        )


def launcher_text():
    """Runs at sign-in. If this folder was moved or deleted, it says so instead of failing silently."""
    script = shlex.quote(str(ROOT / "darwin-glass.py"))
    python = shlex.quote(sys.executable)
    return (
        "#!/bin/sh\n"
        "# Applies the Darwin Glass desktop at sign-in. Written by darwin-glass.py install.\n"
        f"if [ -f {script} ]; then\n"
        f"    exec {python} {script} apply-pending\n"
        "fi\n"
        "command -v notify-send >/dev/null 2>&1 && notify-send 'Darwin Glass' "
        "'Reinstall Darwin Glass to finish the desktop setup.'\n"
        "exit 1\n"
    )


def autostart_entry():
    """A sign-in entry that runs the launcher once after you sign in."""
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Darwin Glass\n"
        "Comment=Applies the Darwin Glass desktop after you sign in\n"
        f'Exec="{LAUNCHER}"\n'
        "NoDisplay=true\n"
        "X-GNOME-Autostart-enabled=true\n"
    )


def early_apply_unit():
    """A user service that applies the saved changes before GNOME Shell starts."""
    return (
        "[Unit]\n"
        "Description=Apply the Darwin Glass desktop before GNOME Shell starts\n"
        f"ConditionPathExists={PENDING}\n"
        "Before=graphical-session-pre.target\n"
        "\n"
        "[Service]\n"
        "Type=oneshot\n"
        f'ExecStart="{LAUNCHER}"\n'
        "TimeoutStartSec=90\n"
    )


def early_apply_hook():
    """Makes the session's early target start the service. A plain file, so remove deletes it."""
    return "[Unit]\nWants=darwin-glass-apply.service\n"


def crash_check_text():
    """Runs at sign-in. Does nothing if this folder was moved or deleted."""
    script = shlex.quote(str(ROOT / "darwin-glass.py"))
    python = shlex.quote(sys.executable)
    return (
        "#!/bin/sh\n"
        "# Tells you if GNOME turns extensions off. Written by darwin-glass.py install.\n"
        f"[ -f {script} ] && exec {python} {script} crash-check\n"
        "exit 0\n"
    )


def crash_check_entry():
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Darwin Glass crash check\n"
        "Comment=Tells you if GNOME Shell crashes and turns extensions off\n"
        f'Exec="{CRASH_CHECK}"\n'
        "NoDisplay=true\n"
        "X-GNOME-Autostart-enabled=true\n"
    )


def notify(title, body, actions=(), wait=3600):
    """Show a desktop notification. With actions, returns the chosen action's name, or None.

    Talks to GNOME's notification service over D-Bus directly: notify-send can lose the
    buttons when it is routed through a desktop portal.
    """
    try:
        import gi
        from gi.repository import Gio, GLib
    except ImportError:
        if shutil.which("notify-send"):
            subprocess.run(["notify-send", "--app-name=Darwin Glass", "--icon=dialog-warning", title, body],
                           check=False)
        else:
            print(f"{title}: {body}")
        return None
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    flat = [part for action in actions for part in action]
    hints = {"urgency": GLib.Variant("y", 2)}  # critical: stays until you act on it
    loop, chosen, notification = GLib.MainLoop(), [], []

    def on_signal(_connection, _sender, _path, _interface, signal, parameters, _data):
        values = parameters.unpack()
        if not notification or values[0] != notification[0]:
            return
        if signal == "ActionInvoked":
            chosen.append(values[1])
        loop.quit()

    subscription = bus.signal_subscribe(None, "org.freedesktop.Notifications", None,
                                        "/org/freedesktop/Notifications", None,
                                        Gio.DBusSignalFlags.NONE, on_signal, None)
    try:
        notification.append(bus.call_sync(
            "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
            "org.freedesktop.Notifications", "Notify",
            GLib.Variant("(susssasa{sv}i)", ("Darwin Glass", 0, "dialog-warning", title, body, flat, hints, -1)),
            GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, -1, None).unpack()[0])
        if actions:
            GLib.timeout_add_seconds(wait, loop.quit)
            loop.run()
    except GLib.Error as error:
        print(f"{title}: {body} ({error.message})")
    finally:
        bus.signal_unsubscribe(subscription)
    return chosen[0] if chosen else None


def crash_check(journal, wait=120, interval=5, sleep=time.sleep):
    """At sign-in: if GNOME turns extensions off, say why the desktop changed and offer fixes."""
    from darwin_diagnostics import crash_marker, extensions_switched_off, shell_crashes
    try:
        if json.loads(journal.read_text()).get("phase") != "installed":
            return 0
    except (OSError, ValueError, AttributeError):
        return 0
    # Extensions load a few seconds after sign-in, and a crash can follow, so keep watching briefly.
    checks = max(0, wait // interval)
    for attempt in range(checks + 1):
        if extensions_switched_off():
            break
        if attempt == checks:
            return 0
        sleep(interval)
    crashes = shell_crashes()
    if crashes or crash_marker():
        named = ", ".join(crashes[-1]["extensions"]) if crashes else ""
        body = ("GNOME Shell crashed, so GNOME turned all extensions off. That is why the dock "
                "and top bar are missing." + (f" The crash happened in {named}." if named else ""))
    else:
        body = "Extensions are turned off, so the Darwin Glass dock and top bar are not running."
    choice = notify("Darwin Glass: extensions are off", body,
                    (("on", "Turn extensions back on"), ("report", "Save a report")))
    if choice == "on":
        run("gsettings", "set", "org.gnome.shell", "disable-user-extensions", "false")
    elif choice == "report":
        saved = write_diagnostics()
        notify("Darwin Glass report saved", f"{saved}\nAttach it when you report the problem.")
    return 0


def remove_boot_splash():
    """Put back the boot splash that install set up. It needs root, so sudo asks for the password."""
    if not SPLASH_MANIFEST.exists():
        return
    script = ROOT / "system" / "darwin-splash.py"
    if subprocess.run(["sudo", sys.executable, str(script), "remove"], check=False).returncode:
        print(f"Could not restore the boot splash. Run: sudo {sys.executable} {script} remove")


def apply_pending(journal):
    """Write the desktop changes saved by install. Runs at sign-in, or by hand."""
    if not PENDING.exists():
        AUTOSTART.unlink(missing_ok=True)
        if journal.exists() and any(record.get("pending") for record in
                                    json.loads(journal.read_text()).get("keys", {}).values()):
            # The list of changes is gone but the install still waits for it: say so,
            # instead of leaving a plain Ubuntu desktop with no explanation.
            notify("Darwin Glass: desktop not applied",
                   "The saved desktop changes are missing. Run: bash install.sh update")
            return 1
        return 0
    pending = json.loads(PENDING.read_text())
    if not journal.exists():
        PENDING.unlink(missing_ok=True)
        AUTOSTART.unlink(missing_ok=True)
        return 0
    state = json.loads(journal.read_text())
    records = {record["path"]: record for record in state["files"]}
    for item in pending["files"]:
        target = Path(item["path"])
        current, _ = extras.capture_file(target)
        record = records.get(item["path"])
        if record is not None and record["before"] != extras.encode(current):
            print(f"Kept later change to {target}")
            continue
        extras.atomic_write(target, base64.b64decode(item["data"]), item["mode"])
        if record is not None:
            record["pending"] = False
    for key, value in pending["keys"].items():
        write_key(key, value)
        state["keys"][key]["applied"] = read_key(key)
        state["keys"][key]["pending"] = False
    if shutil.which("fc-cache"):
        subprocess.run(["fc-cache", "-f"], check=False)
    save(state, journal)
    PENDING.unlink(missing_ok=True)
    AUTOSTART.unlink(missing_ok=True)
    return 0


def choose(prompt, choices, default):
    options = "/".join(choices)
    while True:
        answer = input(f"{prompt} ({options}) [{default}]: ").strip().lower()
        if not answer:
            return default
        if answer in choices:
            return answer
        print(f"Choose one of: {options}")


def show_status(state):
    print(f"Darwin Glass state: {state['phase']}")
    print(f"Surface effect: {state.get('effect', 'glass')}")
    print(f"Color palette: {state.get('palette', 'previous preset')}")
    if state.get("dock"):
        print(f"Dock preset: {state['dock']}")
    from darwin_diagnostics import greeter_summary

    print(f"Ubuntu sign-in theme selected: {greeter_summary()}")
    if PENDING.exists():
        print("Desktop changes apply at your next sign-in.")
    for path in state["paths"]:
        print(f"  {path}")


def restore(journal, state):
    require(("gsettings", "dconf"))
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        raise RuntimeError("Run this from a terminal in your logged-in GNOME session.")
    rollback(state, journal, interrupted=state["phase"] != "installed")
    remove_boot_splash()
    print("Previous settings restored. Log out and back in to unload the extensions.")
    if state.get("greeter"):
        print("Reboot to reload the restored Ubuntu sign-in theme.")


def sync_greeter(journal, state):
    if state.get("phase") != "installed":
        raise RuntimeError("Complete the Darwin Glass desktop installation before syncing its sign-in theme.")
    if not system.is_ubuntu():
        raise RuntimeError("Sign-in theme setup requires Ubuntu GDM.")
    require(("sudo",))
    tools = {"gresource": "libglib2.0-bin", "glib-compile-resources": "libglib2.0-dev-bin"}
    missing = [package for command, package in tools.items() if not shutil.which(command)]
    if missing:
        system.install_packages(missing, False)
    require(tuple(tools))
    palette = state.get("palette", "iphone")
    print(f"Applying the {palette} palette to the Ubuntu sign-in screen.", flush=True)
    system.change_greeter("sync", state["owner"], palette=palette)
    state["greeter"] = True
    save(state, journal)
    print("Reboot to load the updated Ubuntu sign-in theme.")


def setup(journal, install_parser):
    print("Darwin Glass setup")
    if journal.exists():
        action = choose("Existing installation", ("status", "restore", "exit"), "exit")
        if action == "exit":
            return
        state = json.loads(journal.read_text())
        if action == "status":
            show_status(state)
        elif choose("Restore previous desktop?", ("yes", "no"), "no") == "yes":
            restore(journal, state)
        return

    print("  1. Full install — desktop, Ubuntu packages, and login theme (uses sudo when needed)")
    print("  2. Desktop only — apply the desktop theme with your existing packages (no sudo)")
    mode = choose("Install type", ("1", "2", "q"), "2")
    if mode == "q":
        return
    options = ["--full"]
    if mode == "2":
        options.append("--no-system")
    if recoverable_paths() and choose("Back up and replace old Darwin Glass files?", ("yes", "no"), "yes") == "yes":
        options.append("--replace-old")
    if choose("Appearance", ("dark", "light"), "dark") == "light":
        options.append("--light")
    print("  Glass adds a soft edge glow. 3D Tilt adds pointer-responsive depth. Holographic adds shifting color.")
    options.extend(("--effect", choose("Effects", EFFECTS, extras.COMBINED_EFFECT)))
    if choose("Screen-edge glow", ("off", "on"), "off") == "on":
        options.append("--edge-glow")
    print("  iPhone pairs a Tahoe lake with cool blue. Ubuntu uses aubergine and orange. Cyber uses midnight tones and green.")
    options.extend(("--palette", choose("Colors", tuple(PALETTES), "iphone")))
    if choose("Glass opacity", ("normal", "solid"), "normal") == "solid":
        options.append("--solid")
    apply(install_options(install_parser.parse_args(options)))


@contextmanager
def locked_journal():
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with ExitStack() as locks:
        lock = locks.enter_context((STATE / "lock").open("a"))
        fcntl.flock(lock, fcntl.LOCK_EX)
        if LEGACY_JOURNAL.parent.is_dir():
            legacy_lock = locks.enter_context((LEGACY_JOURNAL.parent / "lock").open("a"))
            fcntl.flock(legacy_lock, fcntl.LOCK_EX)
        yield JOURNAL if JOURNAL.exists() else LEGACY_JOURNAL


def open_settings():
    require(("dconf",))
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        raise RuntimeError("Open settings from a terminal in your logged-in GNOME session.")
    from darwin_preferences import Preferences
    from darwin_settings import launch
    with locked_journal() as journal:
        name = json.loads(journal.read_text()).get("palette") if journal.is_file() else None
    palette = PALETTES.get(name, PALETTES["iphone"])
    wallpaper = DATA / "darwin-glass" / palette.wallpaper
    if not wallpaper.is_file():
        # Older installations staged the chosen artwork at the same SVG path.
        legacy = DATA / "darwin-glass/darwin-glass.svg"
        wallpaper = legacy if legacy.is_file() else ROOT / "assets" / palette.wallpaper
    return launch(Preferences(locked_journal, read_key, write_key, save, variant),
                  wallpaper)


def open_setup_gui(start="setup"):
    from darwin_setup_gui import launch_setup

    def read_state():
        with locked_journal() as journal:
            return json.loads(journal.read_text()) if journal.is_file() else None

    return launch_setup(ROOT / "darwin-glass.py", read_state, recoverable_paths, start=start)


def install_options(args):
    if args.full:
        if args.widgets is None:
            args.widgets = "both"
        args.expanded = True
        args.rounded_corners = True
        args.cursor = True
        args.fonts = True
        args.wallpapers_extra = True
        args.shell_theme = True
        args.tray = True
        args.app_grid = True
    if args.control_center is None:
        args.control_center = bool(args.full or args.expanded)
    if args.font_dir is None and (ROOT / "fonts").is_dir() and any(
            path.suffix.lower() in (".otf", ".ttf") for path in (ROOT / "fonts").iterdir()):
        # Fonts committed in this repo's fonts/ folder are used unless --font-dir names another folder.
        args.font_dir = ROOT / "fonts"
        if args.font_name is None:
            args.font_name = REPO_FONT_NAME
    if args.spotlight is None:
        args.spotlight = args.full
    args.disable_widgets = args.widgets == "none"
    if args.disable_widgets:
        args.widgets = None
    if args.app_theme is None:
        args.app_theme = "tahoe" if args.full else "whitesur"
    if args.accent is None:
        args.accent = args.palette
    if args.flatpak_gtk is None:
        args.flatpak_gtk = args.full
    if args.qt_theme is None:
        args.qt_theme = args.full
    if args.system is None:
        args.system = args.full
    for motion in ("genie", "wobbly"):
        if args.reduced_motion:
            setattr(args, motion, False)
        elif getattr(args, motion) is None:
            setattr(args, motion, args.full)
    return args


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action")
    install = actions.add_parser("install", help="install the theme in the current user account")
    install.add_argument("--light", action="store_true", help="apply the light app theme and dock variants")
    install.add_argument("--reduced-motion", action="store_true",
                         help="reduce blur and dock animation, and turn off the genie and wobbly windows")
    install.add_argument("--genie", action=argparse.BooleanOptionalAction, default=None,
                         help="windows pour into the dock when minimized (on in Full)")
    install.add_argument("--wobbly", action=argparse.BooleanOptionalAction, default=None,
                         help="windows wobble while you drag them, GNOME 49-51 (on in Full)")
    install.add_argument("--dock", choices=("auto", "golden-gate"), default="auto",
                         help="use the compatible Tahoe dock or select the original Golden Gate dock")
    install.add_argument("--effect", choices=EFFECTS, default=extras.COMBINED_EFFECT,
                         help="choose 3D Holographic (the default: holographic colours with 3D tilt), "
                              "Glass, 3D Tilt, or Holographic surfaces")
    install.add_argument("--palette", choices=tuple(PALETTES), default="iphone",
                         help="choose iPhone-inspired, Ubuntu, or Cyber colors")
    install.add_argument("--keep-wallpaper", action="store_true", help="keep the current desktop wallpaper")
    install.add_argument("--wallpaper", type=Path, default=None, metavar="PATH",
                         help="use your own image (png, jpg, jpeg, webp or svg) as the wallpaper")
    install.add_argument("--spotlight", action=argparse.BooleanOptionalAction, default=None,
                         help="use Tahoe's Spotlight instead of overview search")
    install.add_argument("--control-center", action=argparse.BooleanOptionalAction, default=None,
                         help="also install/enable the macOS Control Center + Notification Center extension "
                              "(Keyunge/MacOs-CC-Gnome, vendored); on with --expanded/--full. "
                              "UxPlay/scrcpy are needed only for the mirroring card")
    install.add_argument("--edge-glow", action="store_true",
                         help="glow around the screen edges when the Overview opens (Ctrl+Alt+G plays it too)")
    install.add_argument("--widgets", choices=("clock", "calendar", "both", "none"),
                         help="add optional desktop widgets with independent toggles")
    install.add_argument("--weather", metavar="PLACE", default=None,
                         help="show a weather card for PLACE (e.g. 'Paris, France'). Needs --expanded or --full. "
                              "The place name is sent to Open-Meteo to look up its coordinates.")
    install.add_argument("--expanded", action="store_true",
                         help="add GTK4, browser, launcher, menu, lock screen, and desktop extras")
    install.add_argument("--accent", choices=tuple(extras.ACCENTS),
                         help="override the chosen palette's dock tint and GTK accent")
    install.add_argument("--window-buttons", choices=("left", "right"), default="left",
                         help="choose which side the window buttons appear on")
    install.add_argument("--controls", choices=("traffic", "standard"), default="traffic",
                         help="choose the expanded GTK4 button style")
    install.add_argument("--firefox-profile", type=Path,
                         help="exact Firefox profile directory to style")
    install.add_argument("--sources", type=lambda path: Path(path).resolve(),
                         help="use existing checkouts at the pinned commits")
    install.add_argument("--rounded-corners", action="store_true",
                         help="round application window corners (GNOME 48-50)")
    install.add_argument("--cursor", action="store_true",
                         help="install the macOS Tahoe-style dark cursor theme")
    install.add_argument("--fonts", action="store_true",
                         help="install Inter and JetBrains Mono fonts (user-space, no sudo)")
    install.add_argument("--wallpapers-extra", action="store_true",
                         help="add the MacOS-26 abstract wallpaper set to the wallpaper folder")
    install.add_argument("--shell-theme", action="store_true",
                         help="apply the upstream MacTahoe shell theme (overview, menus, OSD)")
    install.add_argument("--app-theme", choices=("tahoe", "whitesur"),
                         help="choose the GTK application style")
    install.add_argument("--flatpak-gtk", action=argparse.BooleanOptionalAction, default=None,
                         help="apply MacTahoe GTK styling to installed Flatpak apps")
    install.add_argument("--qt-theme", action=argparse.BooleanOptionalAction, default=None,
                         help="stage the MacTahoe Qt Widgets theme when Kvantum Manager is installed")
    install.add_argument("--tray", action="store_true", help="show app status icons in the Darwin Glass panel")
    install.add_argument("--app-grid", action="store_true", help="organize a default GNOME app grid")
    install.add_argument("--full", action="store_true",
                         help="use the complete Tahoe preset with optional appearance modules")
    install.add_argument("--no-system", dest="system", action="store_false", default=None,
                         help="keep installation in the user account and skip APT and GDM")
    install.add_argument("--no-greeter", dest="greeter", action="store_false",
                         help="skip the Ubuntu GDM login theme")
    install.add_argument("--replace-old", action="store_true",
                         help="back up orphaned Darwin Glass files before installing")
    install.add_argument("--dry-run", action="store_true",
                         help="show the planned changes without applying them")
    actions.add_parser("doctor", help="check this system for Darwin Glass compatibility")
    diagnose = actions.add_parser("diagnose", help="save a local troubleshooting report")
    diagnose.add_argument("--output", type=Path, help="save to a new file at this path")
    actions.add_parser("settings", help="open the graphical appearance settings")
    actions.add_parser("sync-greeter", help="apply the installed palette to the Ubuntu sign-in screen")
    setup_parser = actions.add_parser("setup", help="choose a preset or restore your desktop")
    setup_parser.add_argument("--terminal", action="store_true", help="open the text setup menu")
    actions.add_parser("gui", help="open the graphical installer")
    check_updates = actions.add_parser("check-updates", help="check GitHub for a newer Darwin Glass (never installs)")
    check_updates.add_argument("--notify", action="store_true", help="show a desktop notification when an update is ready")
    automatic = actions.add_parser("auto-updates", help="turn the daily update check on or off")
    automatic.add_argument("state", choices=("on", "off", "status"))
    actions.add_parser("guide", help="open the step-by-step guide for packages, desktop, login screen, splash and restart")
    install.add_argument("--solid", action="store_true",
                         help="use WhiteSur's solid variant for a more opaque dock and panel")
    install.add_argument("--font-dir", type=Path,
                         help="install the .otf or .ttf fonts in this folder for your user account")
    install.add_argument("--font-name",
                         help='interface font, for example "SF Pro Display 11" (needs --font-dir)')
    actions.add_parser("remove", help="restore previous settings and remove installed assets")
    actions.add_parser("apply-pending", help=argparse.SUPPRESS)
    actions.add_parser("crash-check", help=argparse.SUPPRESS)
    actions.add_parser("status", help="show the installation state")
    args = parser.parse_args(argv)
    if args.action is None:
        args.action = "setup"
        args.terminal = False
    elif args.action == "install":
        install_options(args)
        if args.weather and not args.expanded:
            parser.error("--weather needs the enhanced widgets: add --expanded or --full.")
        if args.wallpaper is not None:
            if args.keep_wallpaper:
                parser.error("--wallpaper can't be combined with --keep-wallpaper.")
            if not args.wallpaper.is_file() or args.wallpaper.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".svg"):
                parser.error(f"--wallpaper needs an existing png, jpg, jpeg, webp or svg file: {args.wallpaper}")
    if os.geteuid() == 0:
        parser.error("Run as your desktop user without sudo.")
    try:
        if args.action == "diagnose":
            write_diagnostics(args.output)
            return 0
        if args.action == "crash-check":
            # Not under the installation lock: it waits at sign-in and must not block install or remove.
            return crash_check(JOURNAL)
        if args.action == "settings":
            return open_settings()
        if args.action == "check-updates":
            from darwin_updates import check
            return check(ROOT, notify=args.notify)
        if args.action == "auto-updates":
            from darwin_updates import disable, enable, status
            if args.state == "on":
                enable(ROOT, sys.executable)
            elif args.state == "off":
                disable()
            else:
                status()
            return 0
        if args.action == "guide":
            from darwin_setup_gui import GuiUnavailable
            try:
                return open_setup_gui(start="guide")
            except GuiUnavailable as error:
                print(error)
                return 1
        if args.action == "gui" or (args.action == "setup" and not args.terminal and sys.stdin.isatty()):
            from darwin_setup_gui import GuiUnavailable
            try:
                return open_setup_gui()
            except GuiUnavailable as error:
                if args.action == "gui":
                    raise
                print(error)
        if args.action == "install" and args.dry_run:
            apply(args)
            return 0
        with locked_journal() as journal:
            if args.action == "doctor":
                failures = 0
                for name, ok, detail, _ in check_environment():
                    print(f"[{'ok' if ok else 'FAIL'}] {name}: {detail}")
                    failures += not ok
                print("Ready to install." if not failures
                      else f"{failures} check(s) failed — see above.")
                return 0 if not failures else 1
            if args.action == "apply-pending":
                return apply_pending(journal)
            if args.action == "setup":
                setup(journal, install)
            elif args.action == "install":
                if journal.exists():
                    raise RuntimeError("An installation already exists. Run remove before reinstalling Darwin Glass.")
                apply(args)
                save_install_options(sys.argv[sys.argv.index("install") + 1:])
            elif not journal.exists():
                if args.action == "sync-greeter":
                    raise RuntimeError("Install the Darwin Glass desktop before syncing its sign-in theme.")
                if args.action == "remove" and os.environ.get("DBUS_SESSION_BUS_ADDRESS") and shutil.which("dconf"):
                    if repair_wallpapers():
                        print("Cleared stale Darwin Glass wallpaper settings. Lock the screen again to check.")
                print("Darwin Glass is not installed for this account.")
            else:
                state = json.loads(journal.read_text())
                if args.action == "status":
                    show_status(state)
                elif args.action == "sync-greeter":
                    sync_greeter(journal, state)
                else:
                    # Check Firefox before anything is restored. Otherwise the check
                    # fails midway through removal and leaves the desktop half-removed.
                    if state.get("firefox"):
                        extras.require_closed_firefox(Path(state["firefox"]["profile"]))
                    restore(journal, state)
    except EOFError:
        print("Darwin Glass setup cancelled.")
        return 1
    except (RuntimeError, subprocess.CalledProcessError, OSError, ValueError, KeyboardInterrupt) as error:
        print(f"Darwin Glass: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
