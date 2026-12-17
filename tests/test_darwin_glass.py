#!/usr/bin/env python3
"""Offline + online smoke tests for darwin-glass.py.

Covers what the README claims was verified manually:
  * the installer compiles and its CLI matches the documented options
  * every Golden Gate setting the installer writes exists in the pinned
    upstream schema with a compatible GVariant type
  * pinned upstream revisions are well-formed and resolvable
  * the dconf variant helpers round-trip

Run: python3 tests/test_darwin_glass.py
Network tests are skipped automatically when GitHub is unreachable.
"""
import ast
import contextlib
import io
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALLER = ROOT / "darwin-glass.py"
README = ROOT / "README.md"
GG_SCHEMA_URL = (
    "https://raw.githubusercontent.com/CarmiMbantu/golden-gate-gnome/"
    "a3a40adef4248c96531d536d0f4a4415de767c2f/core/extension/schemas/"
    "org.gnome.shell.extensions.golden-gate-gnome.gschema.xml"
)

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "lib"))
import importlib.util
from darwin_preferences import GG, GLASS_OPACITY_KEYS, Preferences, WIDGETS, recover
from darwin_setup_gui import install_arguments, terminal_command
spec = importlib.util.spec_from_file_location("darwin_glass", INSTALLER)
cg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cg)

import sys as _sys
_sys.path.insert(0, str(Path(__file__).resolve().parent))
import home_guard  # noqa: E402


def setUpModule():
    # Never touch the real installation in your home folder.
    home_guard.guard(*filter(None, (cg, _sys.modules.get('darwin_updates'), _sys.modules.get('darwin_extras'), _sys.modules.get('darwin_diagnostics'))))


def tearDownModule():
    home_guard.release()


def gg_settings_node():
    """Find the dict literal passed to GG_SETTINGS in settings()."""
    tree = ast.parse(INSTALLER.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict) and any(
            isinstance(k, ast.Constant) and k.value == "enabled-modules"
            for k in node.keys
        ):
            return node
    raise AssertionError("GG settings dict not found in installer")


def static_types(node):
    """Infer the possible Python types of an expression node, statically."""
    if isinstance(node, ast.Constant):
        return {type(node.value)}
    if isinstance(node, ast.List):
        return {list}
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return {bool}
    if isinstance(node, ast.IfExp):
        return static_types(node.body) | static_types(node.orelse)
    if isinstance(node, ast.JoinedStr):  # f-string
        return {str}
    if isinstance(node, ast.Attribute):  # e.g. wallpaper.as_uri()
        return {str}
    return {object}  # unknown — treated as compatible with anything


GVARIANT_TYPES = {"s": str, "b": bool, "i": int, "d": (int, float),
                  "u": int, "as": list, "ad": list}


class TestStatic(unittest.TestCase):
    def test_installer_compiles(self):
        subprocess.run([sys.executable, "-m", "py_compile", str(INSTALLER)],
                       check=True, cwd=ROOT)

    def test_cli_options_match_readme(self):
        readme = README.read_text()
        documented = set(re.findall(r"`(--[a-z-]+)", readme))
        tree = ast.parse(INSTALLER.read_text())
        implemented = {
            arg.value for node in ast.walk(tree) if isinstance(node, ast.Call)
            for arg in node.args if isinstance(arg, ast.Constant)
            and isinstance(arg.value, str) and arg.value.startswith("--")
        }
        for flag in ("--light", "--reduced-motion", "--keep-wallpaper",
                     "--spotlight", "--widgets", "--expanded", "--accent",
                     "--window-buttons", "--controls", "--firefox-profile",
                     "--sources", "--dry-run", "--rounded-corners", "--cursor",
                     "--fonts", "--wallpapers-extra", "--shell-theme", "--full"):
            self.assertIn(flag, implemented, f"{flag} missing from installer")
            self.assertIn(flag, documented, f"{flag} missing from README")
        self.assertIn("doctor", readme.lower())
        actions = {
            arg.value for node in ast.walk(tree) if isinstance(node, ast.Call)
            for arg in node.args if isinstance(arg, ast.Constant)
            and isinstance(arg.value, str) and arg.value in
            ("install", "remove", "status", "doctor", "setup")
        }
        self.assertEqual(actions, {"install", "remove", "status", "doctor", "setup"})

    def test_pinned_revisions_are_full_shas(self):
        for name, (slug, revision, patterns) in cg.SOURCES.items():
            self.assertRegex(revision, r"^[0-9a-f]{40}$", name)
            self.assertTrue(patterns, f"{name} has no sparse patterns")

    def test_conflict_list_targets_real_docks(self):
        self.assertIn("ubuntu-dock@ubuntu.com", cg.CONFLICTS)
        self.assertIn("dash-to-dock@micxgx.gmail.com", cg.CONFLICTS)


class TestHelpers(unittest.TestCase):
    def test_variant_and_strings_round_trip(self):
        self.assertEqual(cg.strings(cg.variant(["a", "b"])), ["a", "b"])
        self.assertEqual(cg.variant(True), "true")
        self.assertEqual(cg.variant("x"), '"x"')
        self.assertEqual(cg.strings("@as []"), [])

    def test_occupied_error_names_the_folder_and_gives_the_move_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            target = home / "ext" / "just-perfection-desktop@just-perfection"
            target.mkdir(parents=True)
            (target / "metadata.json").write_text('{"name": "Just Perfection"}')
            with mock.patch.object(cg, "HOME", home):
                message = str(cg.occupied_error(target, replace_old=True))
                self.assertIn("Just Perfection is already installed", message)
                self.assertIn("Darwin Glass did not install it", message)
                self.assertIn(f"mv {target} {home / 'darwin-glass-leftovers'}/", message)
                plain = str(cg.occupied_error(home / "ext", replace_old=False))
                self.assertIn("--replace-old", plain)
                self.assertIn("Something is already installed", plain)

    def test_state_dir_is_user_scoped(self):
        self.assertNotEqual(str(cg.STATE), "/")
        self.assertIn(".local/state", str(cg.STATE))


class TestPinnedSchema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            with urllib.request.urlopen(GG_SCHEMA_URL, timeout=20) as resp:
                cls.schema = resp.read().decode()
        except Exception as exc:
            raise unittest.SkipTest(f"GitHub unreachable: {exc}")
        cls.types = dict(re.findall(
            r'<key name="([^"]+)" type="([^"]+)"', cls.schema))

    def test_every_written_key_exists_with_compatible_type(self):
        node = gg_settings_node()
        self.assertGreaterEqual(len(node.keys), 20)
        for key_node, value_node in zip(node.keys, node.values):
            key = key_node.value
            self.assertIn(key, self.types,
                          f"{key} not in pinned Golden Gate schema")
            gtype = self.types[key]
            expected = GVARIANT_TYPES.get(gtype)
            found = static_types(value_node)
            compatible = object in found or any(
                issubclass(f, expected) for f in found
            ) if expected else True
            # int is valid where a double is expected
            if not compatible and gtype == "d":
                compatible = any(f is int for f in found)
            self.assertTrue(
                compatible,
                f"{key}: schema type {gtype}, installer writes {found}")


class TestVisualCompleteness(unittest.TestCase):
    """Source pins and wiring for the Full preset."""

    def test_new_sources_pinned(self):
        for name in ("cursors", "fonts", "mactahoe", "mactahoe-qt", "user-themes"):
            self.assertIn(name, cg.SOURCES)
            slug, revision, patterns = cg.SOURCES[name]
            self.assertRegex(revision, r"^[0-9a-f]{40}$", name)
            self.assertTrue(patterns, name)

    def test_rounded_settings_keys_match_schema_vocabulary(self):
        values = cg.extras.rounded_settings()
        path = "/org/gnome/shell/extensions/rounded-windows/"
        self.assertEqual(values[path + "corner-radius"], 25)
        self.assertIs(values[path + "skip-libadwaita-app"], False)
        self.assertIs(values[path + "skip-libhandy-app"], False)

    def test_rounded_not_in_conflicts(self):
        self.assertNotIn(cg.extras.ROUNDED, cg.CONFLICTS)
        self.assertIn(cg.extras.USER_THEME, cg.CONFLICTS)  # suspended unless activated

    def test_no_apple_wallpapers_vendored(self):
        """The Tahoe bundle's Apple wallpapers must not enter the repo."""
        banned = ("WWDC", "MacBook", "16InchPro", "Tahoe-5k", "(76)")
        for path in ROOT.rglob("*"):
            if path.is_file() and path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                self.assertFalse(any(b in path.name for b in banned),
                                 f"possible Apple asset: {path}")

    def test_full_flag_expands_everything(self):
        with mock.patch.object(cg, "apply") as apply:
            self.assertEqual(cg.main(["install", "--full", "--dry-run"]), 0)
        args = apply.call_args.args[0]
        self.assertEqual(args.effect, "3d-holographic")
        self.assertEqual(args.palette, "iphone")
        self.assertEqual(args.accent, "iphone")
        for field in ("spotlight", "widgets", "expanded", "rounded_corners",
                      "cursor", "fonts", "wallpapers_extra", "shell_theme",
                      "flatpak_gtk", "qt_theme", "system", "greeter"):
            self.assertTrue(getattr(args, field), field)

    def test_startup_menu_uses_full_preset_with_system_option_explicit(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / "installation.json"
            for argv, choice, changes_system, effect, color, palette in (
                ([], "1", True, "tilt", "", "iphone"),
                (["setup"], "", False, "holographic", "ubuntu", "ubuntu"),
            ):
                # An installed copy on the test machine would add a "replace old files?" question.
                with self.subTest(choice=choice), \
                     mock.patch.object(cg, "recoverable_paths", return_value=[]), \
                     mock.patch.object(cg, "locked_journal", return_value=contextlib.nullcontext(journal)), \
                     mock.patch.object(cg, "apply") as apply, \
                     mock.patch("builtins.input", side_effect=[choice, "light", effect, "off", color, "normal"]), \
                     contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(cg.main(argv), 0)
                    args = apply.call_args.args[0]
                    self.assertEqual(args.system, changes_system)
                    self.assertEqual(args.app_theme, "tahoe")
                    self.assertEqual(args.effect, effect)
                    self.assertEqual(args.palette, palette)
                    self.assertEqual(args.accent, palette)
                    self.assertTrue(args.light)
                    self.assertIn("1. Full install", output.getvalue())
                    self.assertIn("2. Desktop only", output.getvalue())

    def test_startup_menu_quits_before_installing(self):
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(cg, "locked_journal",
                               return_value=contextlib.nullcontext(Path(directory) / "installation.json")), \
             mock.patch.object(cg, "apply") as apply, mock.patch("builtins.input", return_value="q"), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cg.main([]), 0)
            apply.assert_not_called()

    def test_weather_is_opt_in_and_uses_name_lookup(self):
        schema = ROOT / "vendor/tahoe/extensions/liquidglass-widgets@local/schemas/org.gnome.shell.extensions.liquidglass-widgets.gschema.xml"
        off = cg.extras.widget_settings(schema)
        self.assertFalse(off[cg.SHELL + "extensions/liquidglass-widgets/weather-enabled"])
        on = cg.extras.widget_settings(schema, "Paris, France")
        base = cg.SHELL + "extensions/liquidglass-widgets/"
        self.assertTrue(on[base + "weather-enabled"])
        self.assertEqual(on[base + "weather-location"], "Paris, France")
        self.assertEqual((on[base + "weather-latitude"], on[base + "weather-longitude"]), (0.0, 0.0))

    def test_weather_flag_requires_expanded_widgets(self):
        with mock.patch.object(cg, "apply") as apply, \
                mock.patch("sys.stderr", new=io.StringIO()), \
                self.assertRaises(SystemExit):
            cg.main(["install", "--weather", "Paris, France", "--dry-run"])
        apply.assert_not_called()

    def test_repo_fonts_are_default_and_font_dir_overrides(self):
        with mock.patch.object(cg, "apply") as apply:
            cg.main(["install", "--dry-run", "--full"])
        args = apply.call_args.args[0]
        self.assertEqual(args.font_dir, cg.ROOT / "fonts")
        self.assertEqual(args.font_name, cg.REPO_FONT_NAME)
        with mock.patch.object(cg, "apply") as apply:
            cg.main(["install", "--dry-run", "--full", "--font-dir", "/tmp", "--font-name", "Custom 11"])
        args = apply.call_args.args[0]
        self.assertEqual((str(args.font_dir), args.font_name), ("/tmp", "Custom 11"))

    def test_wallpaper_option_defaults_to_none_and_rejects_missing_files(self):
        with mock.patch.object(cg, "apply") as apply:
            cg.main(["install", "--dry-run", "--full"])
        self.assertIsNone(apply.call_args.args[0].wallpaper)
        with mock.patch.object(cg, "apply") as apply, \
                mock.patch("sys.stderr", new=io.StringIO()), \
                self.assertRaises(SystemExit):
            cg.main(["install", "--dry-run", "--full", "--wallpaper", "/nonexistent/wall.png"])
        apply.assert_not_called()

    def test_gui_edge_glow_switch_maps_to_cli_flag(self):
        base = dict(spotlight=True, keep_wallpaper=False, reduced_motion=False,
                    flatpak=True, qt=True, greeter=True)
        self.assertNotIn("--solid", install_arguments("desktop", "dark", "cyber", "glass", "none", **base))
        self.assertIn("--solid", install_arguments("desktop", "dark", "cyber", "glass", "none", solid=True, **base))
        self.assertNotIn("--edge-glow", install_arguments("desktop", "dark", "cyber", "glass", "none", **base))
        self.assertIn("--edge-glow", install_arguments("desktop", "dark", "cyber", "glass", "none",
                                                       edge_glow=True, **base))

    def test_graphical_choices_keep_disabled_components_disabled(self):
        cli = install_arguments("desktop", "light", "cyber", "tilt", "none",
                                spotlight=False, keep_wallpaper=True, reduced_motion=True,
                                flatpak=False, qt=False, greeter=False, replace_old=True,
                                dock="golden-gate")
        with mock.patch.object(cg, "apply") as apply:
            self.assertEqual(cg.main([*cli, "--dry-run"]), 0)
        args = apply.call_args.args[0]
        self.assertFalse(args.system)
        self.assertFalse(args.spotlight)
        self.assertFalse(args.flatpak_gtk)
        self.assertFalse(args.qt_theme)
        self.assertFalse(args.greeter)
        self.assertTrue(args.replace_old)
        self.assertEqual(args.dock, "golden-gate")
        self.assertIsNone(args.widgets)
        self.assertTrue(args.keep_wallpaper)
        self.assertTrue(args.reduced_motion)
        self.assertTrue(args.light)
        self.assertEqual(args.palette, "cyber")
        self.assertEqual(args.effect, "tilt")

    def test_graphical_setup_launches_without_taking_installer_lock(self):
        with mock.patch.object(cg, "open_setup_gui", return_value=0) as launch, \
             mock.patch.object(cg, "locked_journal") as lock:
            self.assertEqual(cg.main(["gui"]), 0)
        launch.assert_called_once_with()
        lock.assert_not_called()

    def test_replace_old_backs_up_only_darwin_assets_and_restores_on_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / "data"
            state = root / "state"
            icon = data / "icons/Darwin-Glass-WhiteSur"
            extensions = data / "gnome-shell/extensions"
            owned = extensions / cg.GG
            unrelated = extensions / "another-extension@example.com"
            for path in (icon, owned, unrelated):
                path.mkdir(parents=True)
            (owned / ".darwin-glass-owner").touch()
            with mock.patch.multiple(cg, DATA=data, STATE=state, CONFIG=root / "config", HOME=root), \
                 contextlib.redirect_stdout(io.StringIO()):
                files = cg.recoverable_paths()
                self.assertEqual(set(files), {icon, owned})
                with cg.back_up_old_files(files, dry_run=True):
                    self.assertTrue(icon.is_dir())
                self.assertFalse(state.exists())
                with self.assertRaisesRegex(RuntimeError, "test failure"):
                    with cg.back_up_old_files(files, dry_run=False):
                        self.assertFalse(icon.exists())
                        self.assertTrue(unrelated.is_dir())
                        raise RuntimeError("test failure")
                self.assertTrue(icon.is_dir())
                self.assertTrue(owned.is_dir())
                with cg.back_up_old_files(files, dry_run=False):
                    self.assertFalse(owned.exists())
                self.assertFalse(icon.exists())
                self.assertTrue(unrelated.is_dir())
                self.assertEqual(len(list(state.glob("backup-*/**/icons/Darwin-Glass-WhiteSur"))), 1)

    def test_graphical_launch_keeps_paths_as_terminal_arguments(self):
        script = Path("/some folder/darwin-glass.py")
        with mock.patch("darwin_setup_gui.shutil.which",
                        side_effect=lambda name: "/usr/bin/ptyxis" if name == "ptyxis" else None):
            command = terminal_command(script, ["install", "--full"])
        self.assertEqual(command[:3], ["/usr/bin/ptyxis", "--new-window", "--"])
        self.assertEqual(command[-3:], [str(script), "install", "--full"])

    def test_tahoe_dock_replaces_the_golden_gate_dock_and_pauses_ubuntu_desktop_icons(self):
        with mock.patch.object(cg, "apply") as apply:
            self.assertEqual(cg.main(["install", "--full", "--dry-run"]), 0)
        args = apply.call_args.args[0]
        self.assertEqual(args.dock, "auto")
        with mock.patch.object(cg, "read_key", return_value=None):
            values = cg.settings(args, "theme", "icon", Path("/wallpaper"), tahoe_dock=True)
        self.assertEqual(values[cg.GG_SETTINGS + "enabled-modules"], ["topbar"])
        self.assertEqual(values[cg.TAHOE_DOCK_SETTINGS + "dock-location"], 0)
        self.assertFalse(values[cg.TAHOE_DOCK_SETTINGS + "autohide-dash"])
        self.assertEqual(values[cg.GG_SETTINGS + "dock-position"], "bottom")
        self.assertEqual(values[cg.GG_SETTINGS + "dock-icon-size"], 48)
        self.assertEqual(values[cg.GG_SETTINGS + "dock-magnification"], 1.45)
        self.assertEqual(values[cg.TAHOE_DOCK_SETTINGS + "dock-backend"], "auto")
        self.assertEqual(values[cg.TAHOE_DOCK_SETTINGS + "dock-padding-px"], 6)
        self.assertEqual(values[cg.TAHOE_DOCK_SETTINGS + "dock-icon-size"], 48)
        self.assertEqual(values[cg.TAHOE_DOCK_SETTINGS + "dock-liquid-glass"], True)
        self.assertFalse(values[cg.TAHOE_DOCK_SETTINGS + "hide-labels"])
        with mock.patch.object(cg, "run", return_value="@as []"):
            lists = cg.extension_lists(args, [cg.TAHOE_DOCK, cg.extras.GLASS_WIDGETS])
        self.assertIn(cg.TAHOE_DOCK, lists[cg.SHELL + "enabled-extensions"][1])
        self.assertNotIn(cg.TAHOE_DOCK, lists[cg.SHELL + "disabled-extensions"][1])
        self.assertIn(cg.TAHOE_DOCK_SOURCE, lists[cg.SHELL + "disabled-extensions"][1])
        self.assertIn("ding@rastersoft.com", lists[cg.SHELL + "disabled-extensions"][1])

    def test_full_install_with_no_widgets_suspends_preexisting_widget_extensions(self):
        with mock.patch.object(cg, "apply") as apply:
            self.assertEqual(cg.main(["install", "--full", "--widgets", "none", "--dry-run"]), 0)
        args = apply.call_args.args[0]
        self.assertTrue(args.disable_widgets)
        self.assertIsNone(args.widgets)
        active = cg.variant([cg.WIDGETS, cg.extras.GLASS_WIDGETS, "ding@rastersoft.com"])
        with mock.patch.object(cg, "run", side_effect=[active, "@as []"]):
            lists = cg.extension_lists(args, [cg.TAHOE_DOCK])
        enabled = lists[cg.SHELL + "enabled-extensions"][1]
        disabled = lists[cg.SHELL + "disabled-extensions"][1]
        self.assertNotIn(cg.WIDGETS, enabled)
        self.assertNotIn(cg.extras.GLASS_WIDGETS, enabled)
        self.assertIn(cg.extras.GLASS_WIDGETS, disabled)
        self.assertIn("ding@rastersoft.com", enabled)

    def test_golden_gate_panel_labels_use_english(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "topbar.js"
            path.write_text("add('Réglages Wi-Fi'); add('Verrouiller'); add(`À propos de ${name}`);")
            cg.extras.translate_panel_labels(path)
            self.assertEqual(path.read_text(), "add('Wi-Fi Settings'); add('Lock Screen'); add(`About ${name}`);")


class TestNewFeatures(unittest.TestCase):
    def test_doctor_is_read_only(self):
        """check_environment must never write: no mutating calls inside."""
        tree = ast.parse(INSTALLER.read_text())
        fn = next(n for n in ast.walk(tree)
                  if isinstance(n, ast.FunctionDef) and n.name == "check_environment")
        banned = {"write_key", "save", "rollback", "stage_extension"}
        for node in ast.walk(fn):
            if isinstance(node, ast.Call):
                name = ""
                if isinstance(node.func, ast.Name):
                    name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    name = node.func.attr
                self.assertNotIn(name, banned | {"rename", "copytree", "unlink"},
                                 f"check_environment calls mutating {name}")

    def test_dry_run_returns_before_staging(self):
        """--dry-run must bail out before any tempdir/staging/download."""
        apply_src = inspect.getsource(cg.apply_desktop)
        self.assertLess(apply_src.index("args.dry_run"),
                        apply_src.index("TemporaryDirectory"),
                        "dry-run check happens after staging has begun")

    def test_save_cleans_stale_journals(self):
        import tempfile as tf
        from unittest import mock
        with tf.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            journal = state_dir / "installation.json"
            stale = state_dir / "journal-deadbeef"
            stale.write_text("{}")
            with mock.patch.object(cg, "STATE", state_dir), \
                 mock.patch.object(cg, "JOURNAL", journal):
                cg.save({"phase": "installed"})
            self.assertTrue(journal.is_file())
            self.assertFalse(stale.exists(), "stale journal temp file survived save()")


class TestRollbackMerge(unittest.TestCase):
    """The rollback's list-merge must keep changes the user made after install."""

    def test_later_user_additions_survive(self):
        import tempfile as tf
        from unittest import mock
        current = "['a', 'gg', 'user-ext']"   # user added user-ext post-install
        written = {}

        def fake_run(*args, capture=False, cwd=None):
            if args[:3] == ("gsettings", "get", "org.gnome.shell"):
                return current + "\n"
            return ""

        key = "/org/gnome/shell/enabled-extensions"
        state = {"paths": [], "keys": {key: {
            "before": "['a']",
            "applied": "['a', 'gg']",
            "members": {"gg": False},
        }}}
        with tf.TemporaryDirectory() as tmp:
            journal = Path(tmp) / "installation.json"
            journal.write_text("{}")
            with mock.patch.object(cg, "run", fake_run), \
                 mock.patch.object(cg, "read_key", lambda k: current), \
                 mock.patch.object(cg, "write_key",
                                   lambda k, v: written.__setitem__(k, v)):
                cg.rollback(state, journal=journal)
        self.assertEqual(cg.strings(written[key]), ["a", "user-ext"])
        self.assertFalse(journal.exists())

    def test_untouched_key_restores_before_value(self):
        import tempfile as tf
        from unittest import mock
        written = {}
        key = "/org/gnome/desktop/interface/gtk-theme"
        state = {"paths": [], "keys": {key: {
            "before": "'Yaru'", "applied": "'Darwin-Glass-WhiteSur-Dark'"}}}
        with tf.TemporaryDirectory() as tmp:
            journal = Path(tmp) / "installation.json"
            journal.write_text("{}")
            with mock.patch.object(cg, "read_key",
                                   lambda k: "'Darwin-Glass-WhiteSur-Dark'"), \
                 mock.patch.object(cg, "write_key",
                                   lambda k, v: written.__setitem__(k, v)):
                cg.rollback(state, journal=journal)
        self.assertEqual(written[key], "'Yaru'")

    def test_rollback_restores_font_settings_before_removing_fonts_and_refreshing_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            journal = root / "installation.json"
            journal.write_text("{}")
            key = cg.DESKTOP + "interface/monospace-font-name"
            record = {"path": str(root / "fonts" / "JetBrainsMono[wght].ttf")}
            state = {"paths": [], "files": [record], "keys": {
                key: {"before": "'Monospace 11'", "applied": "'JetBrains Mono 11'"},
            }}
            events = []
            with mock.patch.object(cg, "DATA", root), \
                 mock.patch.object(cg, "read_key", side_effect=lambda setting: state["keys"].get(setting, {}).get("applied")), \
                 mock.patch.object(cg, "write_key", side_effect=lambda *args: events.append(args)), \
                 mock.patch.object(cg.extras, "restore_files", side_effect=lambda files: events.extend(files)), \
                 mock.patch.object(cg.shutil, "which", return_value="/usr/bin/fc-cache"), \
                 mock.patch.object(cg, "run", side_effect=lambda *args: events.append(args)):
                cg.rollback(state, journal=journal)
            self.assertEqual(events, [(key, "'Monospace 11'"), record, ("fc-cache", "-f", str(root / "fonts"))])
            self.assertNotIn(key, cg.extras.FONT_SETTINGS)

    def test_wallpaper_rollback_clears_owned_uris_and_keeps_a_personal_wallpaper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            owned = root / "darwin-glass"
            owned.mkdir()
            (owned / ".darwin-glass-owner").write_text("owner")
            state_dir = root / "state" / "darwin-glass"
            state_dir.mkdir(parents=True)
            journal = state_dir / "installation.json"
            journal.write_text("{}")
            light, dark, lock = cg.WALLPAPER_URIS
            preset = cg.variant((owned / "installed wallpaper.jpg").as_uri())
            older = cg.variant((owned / "an old preset.jpg").as_uri())
            personal = cg.variant((root / "Personal.jpg").as_uri())
            current = {light: preset, dark: personal, lock: older}
            state = {"owner": "owner", "paths": [str(owned)], "keys": {
                light: {"before": older, "applied": preset},
                dark: {"before": None, "applied": preset},
            }}
            with mock.patch.object(cg, "read_key", side_effect=current.get), \
                 mock.patch.object(cg, "write_key", side_effect=current.__setitem__):
                cg.rollback(state, journal=journal)
            self.assertEqual(current, {light: None, dark: personal, lock: None})
            self.assertFalse(owned.exists())

    def test_remove_without_journal_repairs_only_missing_theme_wallpapers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            existing = root / "darwin-glass" / "existing.jpg"
            existing.parent.mkdir()
            existing.touch()
            light, dark, lock = cg.WALLPAPER_URIS
            current = {
                light: cg.variant(existing.as_uri()),
                dark: cg.variant((root / "missing personal.jpg").as_uri()),
                lock: cg.variant((root / "coastal-glass" / "old lock.jpg").as_uri()),
            }
            before = current.copy()
            with mock.patch.object(cg, "locked_journal",
                                   return_value=contextlib.nullcontext(root / "missing.json")), \
                 mock.patch.object(cg, "DATA", root), \
                 mock.patch.object(cg.shutil, "which", return_value="/usr/bin/dconf"), \
                 mock.patch.object(cg, "read_key", side_effect=current.get), \
                 mock.patch.object(cg, "write_key", side_effect=current.__setitem__), \
                 mock.patch.dict(os.environ, {"DBUS_SESSION_BUS_ADDRESS": "test"}):
                self.assertEqual(cg.main(["remove"]), 0)
            self.assertEqual(current, {**before, lock: None})


class TestDoctorWiring(unittest.TestCase):
    def test_diagnose_records_states_and_event_counts_without_private_paths_or_raw_logs(self):
        import darwin_diagnostics

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            journal = root / "installation.json"
            journal.write_text(json.dumps({"phase": "installed", "dock": "tahoe", "owner": "secret-owner"}))
            output = root / "report.txt"
            image = (root / "private-file.jpg").as_uri()

            def capture(*args, **kwargs):
                return {
                    "gnome-shell": "GNOME Shell 50.2",
                    "gnome-extensions": "State: ACTIVE\nEnabled: Yes\nPath: /home/private-account",
                    "dconf": repr(image),
                    "update-alternatives": "Value: /usr/local/share/darwin-glass/gdm/gdm-theme.gresource",
                    "journalctl": "Tahoe dock animation failed /home/private-account/private log payload",
                }.get(args[0])

            with mock.patch.object(cg, "JOURNAL", journal), \
                 mock.patch.object(darwin_diagnostics, "capture", side_effect=capture), \
                 mock.patch.object(cg, "locked_journal") as lock:
                self.assertEqual(cg.main(["diagnose", "--output", str(output)]), 0)
                lock.assert_not_called()
            report = output.read_text()
            for item in ("GNOME Shell: 50.2", "dock: tahoe", "ACTIVE (enabled: yes)",
                         "other file (missing)", "Ubuntu sign-in theme: Darwin Glass",
                         "Tahoe dock animation error: 1"):
                self.assertIn(item, report)
            for private in ("secret-owner", "private-account", "private log payload", "private-file.jpg"):
                self.assertNotIn(private, report)
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                darwin_diagnostics.save_report("duplicate", output)

    def test_environment_checks_cover_original_guards(self):
        names = {name for name, *_ in cg.check_environment.__defaults__} if False else None
        src = INSTALLER.read_text()
        for guard in ("DBUS_SESSION_BUS_ADDRESS", "XDG_CURRENT_DESKTOP",
                      "disable-user-extensions", "gnome-shell"):
            self.assertIn(guard, src, f"environment check lost guard: {guard}")
        self.assertIn("SUPPORTED_SHELLS", src)


SIZE = GG + "dock-icon-size"
BLUR = GG + "dock-blur-sigma"
CLOCK = WIDGETS + "show-clock"


class AppearanceTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.journal = Path(temp) / "installation.json"
        self.raw = {SIZE: "44", BLUR: "16", CLOCK: "false"}
        self.fail_key = None
        self.save({
            "phase": "installed",
            "owner": "test-install",
            "keys": {SIZE: {"before": "32", "applied": "44"},
                     BLUR: {"before": None, "applied": "16"},
                     CLOCK: {"before": None, "applied": "false"}},
        }, self.journal)
        self.preferences = Preferences(self.lock_held, self.raw.get, self.write, self.save, json.dumps)

    @contextlib.contextmanager
    def lock_held(self):
        yield self.journal

    def save(self, state, journal):
        journal.write_text(json.dumps(state))

    def write(self, key, value):
        if key == self.fail_key:
            raise OSError("simulated dconf failure")
        if value is None:
            self.raw.pop(key, None)
        else:
            self.raw[key] = value

    def inspect(self):
        return json.loads(self.journal.read_text())

    def test_apply_preserves_preinstall_value_and_preset_defaults(self):
        snapshot = self.preferences.load()
        updated = self.preferences.apply(snapshot, {SIZE: 58, CLOCK: True})
        self.assertEqual(updated.current[SIZE], 58)
        self.assertTrue(updated.current[CLOCK])
        self.assertEqual(updated.defaults[SIZE], 44)
        self.assertEqual(self.inspect()["keys"][SIZE]["before"], "32")
        self.assertNotIn("pending_preferences", self.inspect())

        current = self.preferences.apply(updated, updated.defaults)
        self.assertEqual(current.current, snapshot.current)

    def test_failed_write_recovers_only_completed_changes(self):
        snapshot = self.preferences.load()
        self.fail_key = BLUR
        with self.assertRaises(OSError):
            self.preferences.apply(snapshot, {SIZE: 61, BLUR: 20})
        self.assertEqual(self.raw[SIZE], "44")
        self.assertEqual(self.raw[BLUR], "16")
        self.assertNotIn("pending_preferences", self.inspect())

    def test_linked_opacity_edits_keep_independent_restore_values(self):
        state = self.inspect()
        for key, default, original in zip(GLASS_OPACITY_KEYS, ("0.48", "0.42", "0.39"), ("0.4", "0.35", "0.3"), strict=True):
            state["keys"][key] = {"before": original, "applied": default}
            self.raw[key] = default
        self.save(state, self.journal)

        snapshot = self.preferences.load()
        updated = self.preferences.apply(snapshot, dict.fromkeys(GLASS_OPACITY_KEYS, 0.85))
        self.assertEqual([updated.current[key] for key in GLASS_OPACITY_KEYS], [0.85] * 3)
        self.assertEqual([updated.defaults[key] for key in GLASS_OPACITY_KEYS], [0.48, 0.42, 0.39])
        self.assertEqual([self.inspect()["keys"][key]["before"] for key in GLASS_OPACITY_KEYS], ["0.4", "0.35", "0.3"])

    def test_reload_rejects_stale_window_and_preserves_external_changes(self):
        snapshot = self.preferences.load()
        self.raw[SIZE] = "41"
        with self.assertRaisesRegex(RuntimeError, "changed outside"):
            self.preferences.apply(snapshot, {SIZE: 51})
        self.assertEqual(self.preferences.load().current[SIZE], 41)

    def test_recovers_an_interrupted_transaction(self):
        state = self.inspect()
        state["pending_preferences"] = {
            SIZE: {"prior": "44", "target": 52},
            BLUR: {"prior": "16", "target": 30},
        }
        self.raw.update({SIZE: "52", BLUR: "29"})
        recover(state, self.journal, self.raw.get, self.write, self.save)
        self.assertEqual(self.raw[SIZE], "44")
        self.assertEqual(self.raw[BLUR], "29")
        self.assertNotIn("pending_preferences", self.inspect())


class TestLauncherIcons(unittest.TestCase):
    def test_reports_launchers_whose_icon_no_theme_provides(self):
        import darwin_diagnostics
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            apps = home / ".local/share/applications"
            theme = home / ".local/share/icons/Theme/apps/scalable"
            apps.mkdir(parents=True)
            theme.mkdir(parents=True)
            (theme / "snap-store.svg").write_text("<svg/>")
            entries = {"good": "snap-store", "old-theme": "apple-app-store",
                       "gone-file": str(home / "removed.png"), "no-icon": ""}
            for name, icon in entries.items():
                (apps / f"{name}.desktop").write_text(f"[Desktop Entry]\nName={name}\nIcon={icon}\n")
            self.assertEqual(darwin_diagnostics.missing_launcher_icons(home, data_dirs=[]), [
                f"gone-file.desktop: {home / 'removed.png'}",
                "old-theme.desktop: apple-app-store",
            ])

    def test_icon_overrides_match_launcher_ids_with_underscores(self):
        self.assertTrue(cg.extras.icon_id_matches("github-desktop", "github_desktop"))
        self.assertFalse(cg.extras.icon_id_matches("github-desktop", "github_desktopx"))


class TestPatchedExtensionCode(unittest.TestCase):
    """Build the patched extensions from the pinned sources, as install does, and check them."""

    def stage(self, root):
        import darwin_extras as ex
        from darwin_palette import PALETTES
        palette = PALETTES["iphone"]
        golden = root / cg.GG
        shutil.copytree(ROOT / "vendor/golden-gate/core/extension", golden)
        cg.integrate_panel(golden)
        ex.stage_battery_percentage(golden, cg.replace_once)
        ex.stage_safe_panel_restore(golden, cg.replace_once)
        ex.stage_surface_effect(golden, ROOT, "glass", False, cg.replace_once)
        ex.stage_golden_dock_interactions(golden, ROOT, cg.replace_once)
        ex.stage_panel_palette(golden, palette, cg.replace_once)
        ex.expand_dock(golden, ROOT / "appearance", cg.replace_once)
        dock = root / cg.TAHOE_DOCK
        shutil.copytree(ROOT / "vendor/tahoe/extensions" / cg.TAHOE_DOCK_SOURCE, dock)
        with mock.patch.object(cg, "run"):
            cg.configure_tahoe_dock(dock, "glass", False)
        spotlight = root / cg.SPOTLIGHT
        shutil.copytree(ROOT / "vendor/tahoe/extensions" / cg.SPOTLIGHT, spotlight)
        cg.integrate_spotlight(spotlight / "extension.js")
        cg.stage_spotlight_effect(spotlight, "glass")
        ex.stage_shell_palette(spotlight, palette, "spotlight")
        own = [root / name for name in (cg.WIDGETS, cg.EDGE_GLOW, ex.LOCK)]
        for folder in own:
            shutil.copytree(ROOT / "extensions" / folder.name, folder)
        return [golden, dock, spotlight, *own]

    def test_patched_extensions_pass_the_install_checks(self):
        import darwin_checks
        gjs = shutil.which("gjs")
        with tempfile.TemporaryDirectory() as directory:
            folders = self.stage(Path(directory))
            # The options every supported GNOME Shell accepts, so GNOME 50 is covered.
            results = darwin_checks.check_extensions(folders, darwin_checks.COMMON_CHROME_OPTIONS,
                                                     gjs=gjs or "")
        self.assertEqual(results, {})
        if not gjs:
            self.skipTest("gjs is not installed, so syntax was not checked")

    def test_checks_catch_the_mistakes_that_crashed_gnome_50(self):
        import darwin_checks
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / "broken@example"
            folder.mkdir()
            (folder / "extension.js").write_text(
                "import St from 'gi://St';\n"
                "// GLib.timeout_add is mentioned only in a comment\n"
                "const where = GLib.get_home_dir();\n"
                "Main.layoutManager.addChrome(actor, {\n"
                "    affectsStruts: false,\n"
                "    ...(old ? {affectsInputRegion: true} : {}),\n"
                "    affectsInputRegion: true,\n"
                "});\n"
                "export const read = (Shell, file) => Shell.get_file_contents_utf8_sync(file);\n")
            (folder / "prefs.js").write_text("const broken = ;\n")
            problems = darwin_checks.check_extension(folder, darwin_checks.COMMON_CHROME_OPTIONS)
        self.assertEqual(problems, [
            "broken@example/extension.js:7: uses the window option 'affectsInputRegion', "
            "which this GNOME Shell does not accept",
            "broken@example/extension.js:3: uses GLib without importing it",
        ])

    @unittest.skipUnless(shutil.which("gjs"), "gjs is not installed")
    def test_syntax_check_reports_errors_without_running_the_code(self):
        import darwin_checks
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            marker = folder / "ran"
            good = folder / "good.js"
            good.write_text(f"import GLib from 'gi://GLib';\nGLib.file_set_contents('{marker}', 'x');\n")
            bad = folder / "bad.js"
            bad.write_text("export const x = 1;\nconst broken = ;\n")
            self.assertIsNone(darwin_checks.syntax_error(good))
            self.assertFalse(marker.exists())
            self.assertIn("SyntaxError", darwin_checks.syntax_error(bad))

    def test_install_stops_only_for_extensions_darwin_glass_patches(self):
        results = {cg.GG: ["golden.js:1: uses GLib without importing it"],
                   "other@example": ["other.js:2: uses St without importing it"]}
        with mock.patch("darwin_checks.check_extensions", return_value=results), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            with self.assertRaisesRegex(RuntimeError, "Stopped before changing anything(.|\\n)*golden.js:1"):
                cg.check_staged_extensions([])
        self.assertIn("Note: other@example", output.getvalue())
        with mock.patch("darwin_checks.check_extensions", return_value={"other@example": ["x"]}), \
             contextlib.redirect_stdout(io.StringIO()):
            cg.check_staged_extensions([])


class TestCrashNotice(unittest.TestCase):
    JOURNAL_LINES = (
        "Darwin Glass: Tahoe dock failed to become usable. Switching to the backup dock.\n"
        "GNOME Shell crashed with signal 11\n"
        "== Stack trace for context 0x1 ==\n"
        "#0   7ffc b   file:///home/q/.local/share/gnome-shell/extensions/golden-gate-gnome@artdustudiolinux.dev/modules/topbar.js:1916 (x @ 291)\n"
        "#1   7ffc b   file:///home/q/.local/share/gnome-shell/extensions/golden-gate-gnome@artdustudiolinux.dev/modules/topbar.js:2071 (x @ 28)\n"
        "#5   63a7 i   resource:///org/gnome/shell/ui/init.js:20 (x @ 48)\n"
        "GNOME Shell crashed with signal 6\n"
    )

    def test_reads_each_crash_and_the_extensions_in_its_trace(self):
        import darwin_diagnostics
        self.assertEqual(darwin_diagnostics.shell_crashes(self.JOURNAL_LINES), [
            {"signal": 11, "extensions": ["golden-gate-gnome@artdustudiolinux.dev"]},
            {"signal": 6, "extensions": []},
        ])

    def run_check(self, switch_states, choice=None, phase="installed", crashes=()):
        import darwin_diagnostics
        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / "installation.json"
            journal.write_text(json.dumps({"phase": phase}))
            sleeps = []
            with mock.patch.object(darwin_diagnostics, "extensions_switched_off", side_effect=switch_states), \
                 mock.patch.object(darwin_diagnostics, "shell_crashes", return_value=list(crashes)), \
                 mock.patch.object(darwin_diagnostics, "crash_marker", return_value=bool(crashes)), \
                 mock.patch.object(cg, "notify", return_value=choice) as notify, \
                 mock.patch.object(cg, "run") as run, \
                 mock.patch.object(cg, "write_diagnostics", return_value=Path("/tmp/report.txt")):
                self.assertEqual(cg.crash_check(journal, wait=10, interval=5, sleep=sleeps.append), 0)
            return notify, run, sleeps

    def test_offers_to_turn_extensions_back_on_after_a_crash(self):
        crash = {"signal": 11, "extensions": ["golden-gate-gnome@artdustudiolinux.dev"]}
        notify, run, sleeps = self.run_check([False, True], choice="on", crashes=[crash])
        self.assertEqual(sleeps, [5])
        title, body, actions = notify.call_args.args
        self.assertIn("GNOME Shell crashed", body)
        self.assertIn("golden-gate-gnome@artdustudiolinux.dev", body)
        self.assertEqual([name for name, _ in actions], ["on", "report"])
        run.assert_called_once_with("gsettings", "set", "org.gnome.shell", "disable-user-extensions", "false")

    def test_saving_a_report_says_where_it_is(self):
        notify, run, _ = self.run_check([True], choice="report")
        run.assert_not_called()
        self.assertIn("/tmp/report.txt", notify.call_args_list[-1].args[1])

    def test_stays_quiet_while_extensions_stay_on(self):
        notify, run, sleeps = self.run_check([False, False, False])
        notify.assert_not_called()
        self.assertEqual(sleeps, [5, 5])

    def test_does_nothing_unless_darwin_glass_is_installed(self):
        notify, _, sleeps = self.run_check([True], phase="installing")
        notify.assert_not_called()
        self.assertEqual(sleeps, [])

    def test_sign_in_entry_runs_the_check_and_survives_a_moved_folder(self):
        script = cg.crash_check_text()
        self.assertIn("crash-check", script)
        self.assertTrue(script.rstrip().endswith("exit 0"))
        self.assertIn(f'Exec="{cg.CRASH_CHECK}"', cg.crash_check_entry())
        install = inspect.getsource(cg.apply_desktop)
        self.assertIn("(CRASH_AUTOSTART, crash_check_entry().encode(), 0o644)", install)


class TestUpdateSafety(unittest.TestCase):
    def test_desktop_applies_before_gnome_shell_starts(self):
        # Applied by the autostart entry alone, the Ubuntu dock showed for a moment first.
        unit = cg.early_apply_unit()
        self.assertIn("Before=graphical-session-pre.target", unit)
        self.assertIn(f"ConditionPathExists={cg.PENDING}", unit)
        self.assertIn(f'ExecStart="{cg.LAUNCHER}"', unit)
        self.assertEqual(cg.early_apply_hook(), "[Unit]\nWants=darwin-glass-apply.service\n")
        self.assertEqual(cg.EARLY_APPLY.name, "darwin-glass-apply.service")
        self.assertEqual(cg.EARLY_APPLY_HOOK.parent.name, "graphical-session-pre.target.d")
        install = inspect.getsource(cg.apply_desktop)
        self.assertIn("(EARLY_APPLY, early_apply_unit().encode())", install)
        self.assertIn("(EARLY_APPLY_HOOK, early_apply_hook().encode())", install)

    def test_tests_never_point_at_the_real_installation(self):
        # Four rollback tests once deleted the real pending-login.json.
        home = Path.home()
        for name in ("PENDING", "JOURNAL", "AUTOSTART", "CRASH_AUTOSTART", "INSTALL_OPTIONS"):
            self.assertNotIn(home / ".local", getattr(cg, name).parents, name)

    def test_missing_change_list_is_reported_at_sign_in(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / "installation.json"
            journal.write_text(json.dumps({"keys": {"/k": {"pending": True}}, "files": []}))
            with mock.patch.object(cg, "notify") as notify:
                self.assertEqual(cg.apply_pending(journal), 1)
            notify.assert_called_once()

    def test_staged_extensions_are_pinned_above_published_versions(self):
        # GNOME Shell's own updater once replaced Darwin Glass's Just Perfection (37 -> 38).
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "staged"
            with mock.patch.object(cg, "run"):
                cg.stage_extension(ROOT / "vendor/tahoe/extensions/just-perfection-desktop@just-perfection",
                                   target, "50", "just-perfection-desktop@just-perfection")
            values = json.loads((target / "metadata.json").read_text())
        self.assertEqual(values["version"], cg.PINNED_EXTENSION_VERSION)
        self.assertEqual(values["version-name"], "37 (Darwin Glass)")

    def test_update_puts_the_boot_splash_back(self):
        # remove restores the original splash, so update must reinstall it.
        script = (ROOT / "install.sh").read_text()
        update = script[script.index('if [ "$action" = "apply-update" ]'):]
        update = update[:update.index("\nfi\n\nif ")]
        self.assertLess(update.index("darwin-splash.py status"), update.index("darwin-glass.py remove"))
        self.assertLess(update.index("darwin-glass.py install"), update.index("sudo python3 system/darwin-splash.py install"))

    def test_update_reads_saved_options_before_removing(self):
        script = (ROOT / "install.sh").read_text()
        update = script[script.index('if [ "$action" = "apply-update" ]'):]
        self.assertLess(update.index("install-options.json"), update.index("darwin-glass.py remove"))
        self.assertIn("if ! python3 darwin-glass.py remove; then", update)


class TestGnome50Compatibility(unittest.TestCase):
    def test_staged_tahoe_dock_imports_glib_wherever_it_is_used(self):
        # A missing import made the dock fail, then GNOME Shell crashed while switching docks.
        with tempfile.TemporaryDirectory() as directory:
            extension = Path(directory) / "dock"
            shutil.copytree(ROOT / "vendor/tahoe/extensions/dash2dock-lite@icedman.github.com", extension)
            with mock.patch.object(cg, "run"):
                cg.configure_tahoe_dock(extension, "glass", False)
            for script in extension.rglob("*.js"):
                text = script.read_text()
                if re.search(r"\bGLib\.", text):
                    self.assertRegex(text, r"import GLib from 'gi://GLib';", script.name)

    def test_golden_top_bar_shows_gnome_battery_percentage(self):
        # Golden Gate hides GNOME's indicators, where the percentage text lives.
        source = inspect.getsource(cg.extras.stage_battery_percentage)
        self.assertIn("quick._system?._percentageLabel", source)
        self.assertIn("this._batteryButton.add_child(this._darwinBatteryBox);", source)
        self.assertIn("extras.stage_battery_percentage(staging / GG, replace_once)",
                      inspect.getsource(cg.apply_desktop))

    def test_golden_dock_patch_drops_the_option_gnome_50_rejects(self):
        source = inspect.getsource(cg.extras.stage_golden_dock_interactions)
        self.assertIn("affectsInputRegion: true,\\n            trackFullscreen: false,", source)
        self.assertIn("addChrome(popup, {trackFullscreen: true});", source)


class TestSavedOptions(unittest.TestCase):
    def test_a_new_choice_replaces_the_saved_one(self):
        saved = ["--full", "--widgets", "both", "--solid", "--edge-glow", "--effect", "tilt",
                 "--effect", "3d-holographic", "--solid"]
        self.assertEqual(cg.collapse_options(saved),
                         ["--full", "--widgets", "both", "--edge-glow", "--effect", "3d-holographic", "--solid"])

    def test_values_that_look_like_flags_stay_with_their_option(self):
        self.assertEqual(cg.collapse_options(["--font-name", "SF Pro 11", "--full"]),
                         ["--font-name", "SF Pro 11", "--full"])


class TestWindowMotion(unittest.TestCase):
    def options(self, *extra):
        with mock.patch.object(cg, "apply") as apply:
            self.assertEqual(cg.main(["install", *extra, "--dry-run"]), 0)
        return apply.call_args.args[0]

    def test_full_turns_on_the_genie_and_wobbly_windows(self):
        args = self.options("--full")
        self.assertTrue(args.genie)
        self.assertTrue(args.wobbly)

    def test_reduced_motion_and_no_flags_turn_them_off(self):
        self.assertFalse(self.options("--full", "--reduced-motion").genie)
        self.assertFalse(self.options("--full", "--reduced-motion", "--wobbly").wobbly)
        self.assertFalse(self.options("--full", "--no-wobbly").wobbly)
        self.assertFalse(self.options().genie)

    def test_full_preset_includes_downloads_stack(self):
        args = self.options("--full")
        with mock.patch.object(cg, "run", return_value=""):
            values = cg.settings(args, "Theme", "icon", Path("/tmp/wall.jpg"), tahoe_dock=True)
        self.assertIn("Downloads", values[cg.TAHOE_DOCK_SETTINGS + "dock-stack-folders"])

    def test_genie_hands_off_from_golden_gate_to_magic_lamp(self):
        # Golden Gate's own genie would play on top of Magic Lamp when the backup dock runs.
        args = self.options("--full")
        with mock.patch.object(cg, "run", return_value=""):
            values = cg.settings(args, "Theme", "icon", Path("/tmp/wall.jpg"), tahoe_dock=True)
        self.assertEqual(values[cg.SHELL + "extensions/golden-gate-gnome/dock-minimize-effect"], "none")
        self.assertIs(values[cg.TAHOE_DOCK_SETTINGS + "lamp-app-animation"], True)

    def test_wobbly_windows_are_vendored_at_the_pin_and_stage(self):
        with tempfile.TemporaryDirectory() as directory:
            staged = Path(directory) / cg.extras.WOBBLY
            with mock.patch.object(cg, "run"):
                cg.stage_extension(cg.source("wobbly", Path(directory), None), staged, "50", cg.extras.WOBBLY)
            self.assertTrue((staged / "src/effects/wobbly.js").is_file())
            self.assertEqual(json.loads((staged / "metadata.json").read_text())["version"],
                             cg.PINNED_EXTENSION_VERSION)

    def test_setup_window_only_passes_switches_that_are_off(self):
        base = dict(spotlight=True, keep_wallpaper=False, reduced_motion=False,
                    flatpak=True, qt=True, greeter=True)
        on = install_arguments("full", "dark", "iphone", "glass", "both", **base)
        self.assertNotIn("--no-genie", on)
        off = install_arguments("full", "dark", "iphone", "glass", "both", genie=False, wobbly=False, **base)
        self.assertIn("--no-genie", off)
        self.assertIn("--no-wobbly", off)


class TestDisplayAndDisableSafety(unittest.TestCase):
    def test_dock_rebuilds_when_the_display_changes(self):
        # Changing the scale with fractional scaling only emits monitors-changed.
        with tempfile.TemporaryDirectory() as directory:
            dock = Path(directory) / "dock"
            shutil.copytree(ROOT / "vendor/tahoe/extensions" / cg.TAHOE_DOCK_SOURCE, dock)
            with mock.patch.object(cg, "run"):
                cg.configure_tahoe_dock(dock, "glass", False)
            text = (dock / "tahoe-extension.js").read_text()
            root = (dock / "extension.js").read_text()
            dock_code = (dock / "dock.js").read_text()
        self.assertIn(cg.TAHOE_MONITORS_REBUILD, text)
        self.assertIn("this.recreateAllDocks();\n        this.animate({ refresh: true });", text)
        # The root selects the backend; the Tahoe class keeps the upstream fixes.
        self.assertIn("import TahoeDock from './tahoe-extension.js'", root)
        self.assertIn("import * as Main from 'resource:///org/gnome/shell/ui/main.js'", root)
        self.assertIn("GGDockModule", root)
        self.assertIn("dock-backend", root)
        # The old dock's bounce animation can outlive the rebuild; it must not fail.
        self.assertIn("_findIcons() {\n      if (!this.dash) {\n        return [];", dock_code)

    def test_unified_dock_schema_has_gg_backend_and_padding(self):
        # One extension, two backends: the Tahoe schema carries Golden Gate's
        # dock keys (padding renamed because the Tahoe dock owns the double).
        with tempfile.TemporaryDirectory() as directory:
            dock = Path(directory) / "dock"
            shutil.copytree(ROOT / "vendor/tahoe/extensions" / cg.TAHOE_DOCK_SOURCE, dock)
            with mock.patch.object(cg, "run"):
                cg.configure_tahoe_dock(dock, "glass", False)
            schema = dock / "schemas" / f"{cg.TAHOE_DOCK_SCHEMA}.gschema.xml"
            text = schema.read_text()
            for key in ("dock-padding-px", "dock-backend", "dock-icon-size",
                        "dock-liquid-glass", "dock-minimize-effect", "dock-recent-apps"):
                self.assertIn(f'name="{key}"', text)
            gg_dock = (dock / "golden-gate/modules/dock.js").read_text()
            self.assertIn("dock-padding-px", gg_dock)
            self.assertNotIn("'dock-padding'", gg_dock)
            self.assertIn("recentDockApps", gg_dock)
            self.assertIn("dock-recent-apps", gg_dock)
            self.assertTrue((dock / "golden-gate/modules/darwin-dock-recent-apps.js").is_file())
            metadata = json.loads((dock / "metadata.json").read_text())
            self.assertIn("51", metadata["shell-version"])
            root = (dock / "extension.js").read_text()
            tahoe = (dock / "tahoe-extension.js").read_text()
            self.assertIn("GGDockModule", root)
            self.assertIn("export default class Dash2DockLiteExt", tahoe)
            if shutil.which("glib-compile-schemas"):
                result = subprocess.run(["glib-compile-schemas", "--strict", str(schema.parent)],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_unified_golden_gate_dock_stages_favorite_drag_and_drop(self):
        with tempfile.TemporaryDirectory() as directory:
            staged = Path(directory) / "dock.js"
            shutil.copy2(ROOT / "vendor/golden-gate/core/extension/modules/dock.js", staged)
            cg.extras.stage_golden_dock_interactions(staged.parent, ROOT, cg.replace_once, dock_path=staged)
            text = staged.read_text()
            self.assertTrue((staged.parent / "darwin-dock-favorites.js").is_file())
        for expected in ("DND.makeDraggable", "handleDragOver(source, actor, x, y, time)",
                         "acceptDrop(source, actor, x, y, time)", "favoriteDropPosition",
                         "addFavoriteAtPos", "moveFavoriteToPos"):
            self.assertIn(expected, text)

    def test_dock_preferences_page_is_staged(self):
        # The Golden Gate dock keys are invisible in the Tahoe prefs window;
        # staging adds a programmatic "Darwin Glass Dock" page wired to them.
        with tempfile.TemporaryDirectory() as directory:
            dock = Path(directory) / "dock"
            shutil.copytree(ROOT / "vendor/tahoe/extensions" / cg.TAHOE_DOCK_SOURCE, dock)
            with mock.patch.object(cg, "run"):
                cg.configure_tahoe_dock(dock, "glass", False)
            prefs = (dock / "prefs.js").read_text()
        self.assertIn("function _darwinDockPrefs(window, settings)", prefs)
        self.assertIn("_darwinDockPrefs(window, settings);", prefs)
        for key in ("dock-backend", "dock-position", "dock-minimize-effect",
                    "dock-liquid-glass", "dock-icon-size", "dock-padding-px"):
            self.assertIn(f"'{key}'", prefs)

    def test_golden_gate_app_click_restores_instead_of_minimizing(self):
        with tempfile.TemporaryDirectory() as directory:
            staged = Path(directory) / "dock.js"
            shutil.copy2(ROOT / "vendor/golden-gate/core/extension/modules/dock.js", staged)
            cg.extras.stage_golden_dock_interactions(staged.parent, ROOT, cg.replace_once, dock_path=staged)
            text = staged.read_text()
            method = text.split("    _activateApp(app) {", 1)[1].split("    _applyBlur() {", 1)[0]
        self.assertNotIn(".minimize()", method)
        self.assertIn(".unminimize()", method)

    def test_golden_gate_backend_receives_extension_path(self):
        # The bundled dock uses core._extension.path for its app-grid icon.
        root = cg.UNIFIED_DOCK_ROOT
        self.assertIn("_extension: this,", root)
        self.assertIn("settings: this.getSettings(DOCK_SCHEMA)", root)

    def test_auto_backend_reads_gnome_shell_package_version(self):
        root = cg.UNIFIED_DOCK_ROOT
        self.assertIn('Config.PACKAGE_VERSION', root)
        self.assertIn('>= 50', root)
        self.assertNotIn('Shell.Version', root)

    def test_runtime_backend_switch_has_enable_lifecycle(self):
        # A settings callback gated on _enabled otherwise never runs: the
        # Tahoe superclass does not maintain that field.
        root = cg.UNIFIED_DOCK_ROOT
        self.assertIn("this._enabled = true;", root)
        self.assertIn("this._enabled = false;", root)

    def test_unified_dock_genie_has_distinct_gobject_type(self):
        # Both extensions import their own copy of minimizeEffects.js at Shell
        # startup; an inferred GType name collides before the dock can load.
        with tempfile.TemporaryDirectory() as directory:
            dock = Path(directory) / "dock"
            shutil.copytree(ROOT / "vendor/tahoe/extensions" / cg.TAHOE_DOCK_SOURCE, dock)
            with mock.patch.object(cg, "run"):
                cg.configure_tahoe_dock(dock, "glass", False)
            staged = (dock / "golden-gate/lib/minimizeEffects.js").read_text()
            original = (ROOT / "vendor/golden-gate/core/extension/lib/minimizeEffects.js").read_text()
        self.assertIn("GTypeName: 'DarwinGlassDockGenieEffect'", staged)
        self.assertNotIn("GTypeName: 'DarwinGlassDockGenieEffect'", original)

    def test_widgets_glass_has_distinct_gobject_types(self):
        # macos-control-center vendors the same GObject classes as our widgets
        # extension; the inferred GType names collide and put that extension in
        # ERROR. Every registerClass on our side gets an explicit GTypeName.
        with tempfile.TemporaryDirectory() as directory:
            widgets = Path(directory) / cg.extras.GLASS_WIDGETS
            shutil.copytree(ROOT / "vendor/tahoe/extensions" / cg.extras.GLASS_WIDGETS, widgets)
            cg.rename_widget_glass_gtypes(widgets)
            # Every registerClass in the staged tree now carries a GTypeName, and
            # every staged .js is still valid JavaScript.
            staged_files = [p for p in widgets.rglob("*.js")
                             if "GObject.registerClass" in p.read_text()]
            self.assertTrue(staged_files)
            for js in staged_files:
                self.assertIn("GTypeName: 'DarwinGlassWidgets", js.read_text())
                if shutil.which("node"):
                    result = subprocess.run(["node", "--check", str(js)],
                                            capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, (js.name, result.stderr))
            # The vendored source is untouched.
            for js in (ROOT / "vendor/tahoe/extensions" / cg.extras.GLASS_WIDGETS).rglob("*.js"):
                if "GObject.registerClass" in js.read_text():
                    self.assertNotIn("DarwinGlassWidgets", js.read_text())

    def test_top_bar_skips_destroyed_items_when_turned_off(self):
        # Re-adding a destroyed item crashed GNOME Shell with signal 11.
        with tempfile.TemporaryDirectory() as directory:
            golden = Path(directory) / "gg"
            shutil.copytree(ROOT / "vendor/golden-gate/core/extension", golden)
            cg.extras.stage_safe_panel_restore(golden, cg.replace_once)
            text = (golden / "modules/topbar.js").read_text()
        self.assertIn("actor.connect('destroy'", text)
        self.assertIn("if (entry.gone)\n                continue;", text)
        install = inspect.getsource(cg.apply_desktop)
        self.assertIn("extras.stage_safe_panel_restore(staging / GG, replace_once)", install)


class TestCompletePreset(unittest.TestCase):
    def test_wallpaper_assets_match_the_greeter_for_each_palette(self):
        greeter_spec = importlib.util.spec_from_file_location("darwin_greeter", ROOT / "system" / "darwin-greeter.py")
        greeter = importlib.util.module_from_spec(greeter_spec)
        greeter_spec.loader.exec_module(greeter)
        for name, palette in cg.PALETTES.items():
            with self.subTest(palette=name):
                greeter_wallpaper = greeter.GREETER_PALETTES[name][0]
                self.assertTrue((ROOT / "assets" / greeter_wallpaper).is_file())
                if name != "iphone":
                    # iphone's sign-in picture is intentionally different (the penguin).
                    self.assertEqual(greeter_wallpaper, palette.wallpaper)
        self.assertEqual(cg.PALETTES["iphone"].wallpaper, "darwin-glass-tahoe.jpg")
        self.assertEqual(greeter.GREETER_PALETTES["iphone"][0], "darwin-glass-greeter-penguin.jpg")

    def test_palette_preserves_an_explicit_accent_override(self):
        with mock.patch.object(cg, "apply") as apply:
            self.assertEqual(cg.main(["install", "--full", "--palette", "ubuntu",
                                      "--accent", "rose", "--dry-run"]), 0)
        args = apply.call_args.args[0]
        self.assertEqual(args.palette, "ubuntu")
        self.assertEqual(args.accent, "rose")

    def test_native_and_flatpak_palette_roles_keep_both_color_variants(self):
        with tempfile.TemporaryDirectory() as directory:
            theme = Path(directory)
            light, dark = theme / "gtk.css", theme / "gtk-dark.css"
            light.write_text("/* original light */\n")
            dark.write_text("/* original dark */\n")
            palette = cg.PALETTES["ubuntu"]
            cg.extras.apply_gtk_palette(theme, palette, True, palette.accent, "gtk-4.0")
            self.assertTrue(light.read_text().startswith("/* original light */"))
            self.assertTrue(dark.read_text().startswith("/* original dark */"))
            self.assertIn(f"--window-bg-color: {palette.light}", light.read_text())
            self.assertIn(f"--window-bg-color: {palette.dark}", dark.read_text())

    def test_gtk_effect_layers_on_top_of_base_styles(self):
        appearance = ROOT / "appearance"
        base = cg.extras.gtk_style(appearance, "ocean", "traffic")
        for effect in ("tilt", "holographic"):
            with self.subTest(effect=effect):
                stylesheet = cg.extras.gtk_style(appearance, "ocean", "traffic", effect)
                self.assertEqual(stylesheet, base + b"\n" + (appearance / f"{effect}-gtk4.css").read_bytes())

    def test_3d_holographic_combines_both_finishes(self):
        appearance = ROOT / "appearance"
        base = cg.extras.gtk_style(appearance, "ocean", "traffic")
        combined = cg.extras.gtk_style(appearance, "ocean", "traffic", "3d-holographic")
        self.assertEqual(combined, base + b"\n" + (appearance / "tilt-gtk4.css").read_bytes()
                         + b"\n" + (appearance / "holographic-gtk4.css").read_bytes())
        self.assertEqual(cg.extras.effect_classes("3d-holographic"),
                         "darwin-effect-tilt darwin-effect-holographic")
        self.assertTrue(cg.extras.tilts("3d-holographic"))
        self.assertEqual(cg.extras.dock_finish("3d-holographic"), "holographic")
        with tempfile.TemporaryDirectory() as directory:
            dock = Path(directory) / "dock"
            shutil.copytree(ROOT / "vendor/tahoe/extensions" / cg.TAHOE_DOCK_SOURCE, dock)
            with mock.patch.object(cg, "run"):
                cg.configure_tahoe_dock(dock, "3d-holographic", False)
            animator = (dock / "animator.js").read_text()
            self.assertIn("tiltDockIcon(renderer", animator)
            tahoe = (dock / "tahoe-extension.js").read_text()
            root = (dock / "extension.js").read_text()
            self.assertIn("dockFinish('holographic'", tahoe)
            self.assertIn("GGDockModule", root)
            self.assertIn("tahoe-extension.js", root)
            self.assertIn("dock-padding-px", (dock / "golden-gate/modules/dock.js").read_text())
        # The tilt moves the pivot to the icon's centre; the placement must account for
        # it, or every icon sinks below the glass bar after the first hover.
        tilt = animator.index("tiltDockIcon(renderer")
        placed = animator.index(cg.extras.TAHOE_RENDERER_POSITION_PIVOTED)
        self.assertLess(tilt, placed)
        self.assertIn("renderer.get_pivot_point()", animator[placed:placed + 600])

    def test_untilted_dock_keeps_upstream_icon_placement(self):
        with tempfile.TemporaryDirectory() as directory:
            dock = Path(directory) / "dock"
            shutil.copytree(ROOT / "vendor/tahoe/extensions" / cg.TAHOE_DOCK_SOURCE, dock)
            with mock.patch.object(cg, "run"):
                cg.configure_tahoe_dock(dock, "glass", False)
            animator = (dock / "animator.js").read_text()
        self.assertNotIn("tiltDockIcon", animator)
        self.assertNotIn("get_pivot_point", animator)

    def test_firefox_effect_preserves_profile_styles(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory)
            chrome = profile / "chrome"
            chrome.mkdir()
            styles = chrome / "userChrome.css"
            styles.write_bytes(b'@charset "UTF-8";\n/* Existing stylesheet */\n')
            (profile / "prefs.js").touch()
            changes = []
            cg.extras.prepare_firefox(changes, profile, ROOT / "appearance", "holographic")
            planned = {Path(record["path"]): record["data"] for record in changes}
            self.assertIn(b"linear-gradient", planned[chrome / "darwin-glass.css"])
            self.assertTrue(planned[styles].startswith(b'@charset "UTF-8";\n'))
            self.assertTrue(planned[styles].endswith(b"/* Existing stylesheet */\n"))

    def test_ubuntu_dependencies_keep_existing_packages(self):
        args = SimpleNamespace(app_theme="tahoe", flatpak_gtk=True, qt_theme=True, shell_theme=True)
        with mock.patch.object(cg.system.shutil, "which", return_value=None):
            packages, kvantum = cg.system.package_plan(
                args, "49", lambda *args, **kwargs: "git:amd64\tinstalled\ndconf-cli\tconfig-files\n")
        self.assertNotIn("git", packages)
        self.assertIn("dconf-cli", packages)
        self.assertIn("flatpak", packages)
        self.assertIn("gnome-shell-extension-user-theme", packages)
        self.assertTrue(kvantum)

    def test_ubuntu_kvantum_package_fallback_installs_both_available_plugins(self):
        result = SimpleNamespace(returncode=0, stdout="Package: qt-style-kvantum\n")
        missing = SimpleNamespace(returncode=100, stdout="")
        with mock.patch.object(cg.system, "sudo") as sudo, \
             mock.patch.object(cg.system.subprocess, "run", side_effect=[missing, result, result]):
            cg.system.install_packages(["dconf-cli"], True)
        self.assertEqual(sudo.call_args_list, [
            mock.call("/usr/bin/apt-get", "update"),
            mock.call("/usr/bin/apt-get", "install", "--yes", "--no-remove",
                      "dconf-cli", "qt6-style-kvantum", "qt5-style-kvantum"),
        ])

    def test_standalone_greeter_remove_is_a_no_op_when_nothing_is_staged(self):
        greeter_spec = importlib.util.spec_from_file_location("darwin_greeter", ROOT / "system" / "darwin-greeter.py")
        greeter = importlib.util.module_from_spec(greeter_spec)
        greeter_spec.loader.exec_module(greeter)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with mock.patch.multiple(greeter, STATE=root / "previous.json", DESTINATION=root / "gdm-theme.gresource"), \
                 mock.patch.object(greeter, "run") as run, \
                 mock.patch("builtins.print") as printed:
                greeter.remove()
                run.assert_not_called()
                printed.assert_called_once_with("No Darwin Glass greeter is installed. Nothing to remove.")

    def test_standalone_greeter_remove_still_refuses_an_orphaned_resource(self):
        greeter_spec = importlib.util.spec_from_file_location("darwin_greeter", ROOT / "system" / "darwin-greeter.py")
        greeter = importlib.util.module_from_spec(greeter_spec)
        greeter_spec.loader.exec_module(greeter)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            resource = root / "gdm-theme.gresource"
            resource.write_bytes(b"theme")
            with mock.patch.multiple(greeter, STATE=root / "previous.json", DESTINATION=resource), \
                 mock.patch.object(greeter, "run") as run:
                with self.assertRaisesRegex(RuntimeError, "rollback record is missing"):
                    greeter.remove()
                run.assert_not_called()

    def test_greeter_settings_set_accent_hide_logo_and_are_removed(self):
        greeter_spec = importlib.util.spec_from_file_location("darwin_greeter", ROOT / "system" / "darwin-greeter.py")
        greeter = importlib.util.module_from_spec(greeter_spec)
        greeter_spec.loader.exec_module(greeter)
        self.assertEqual(set(greeter.GREETER_ACCENTS), set(greeter.GREETER_PALETTES))
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            settings = folder / "95-darwin-glass"
            with mock.patch.multiple(greeter, GDM_DCONF=folder, SETTINGS=settings):
                greeter.write_settings("iphone")
                text = settings.read_text()
                self.assertIn("[org/gnome/desktop/interface]\naccent-color='blue'", text)
                self.assertIn("[org/gnome/login-screen]\nlogo=''", text)
                self.assertEqual(settings.stat().st_mode & 0o777, 0o644)
                greeter.write_settings("cyber")
                self.assertIn("accent-color='green'", settings.read_text())
                self.assertEqual([path.name for path in folder.iterdir()], [settings.name])
                greeter.remove_settings()
                self.assertFalse(settings.exists())
                # A file Darwin Glass did not write is never overwritten or deleted.
                settings.write_text("[org/gnome/login-screen]\nlogo='/mine.png'\n")
                with self.assertRaisesRegex(RuntimeError, "did not write it"):
                    greeter.write_settings("iphone")
                with mock.patch("builtins.print"):
                    greeter.remove_settings()
                self.assertIn("/mine.png", settings.read_text())

    def test_automatic_greeter_removal_respects_installation_owner(self):
        greeter_spec = importlib.util.spec_from_file_location("darwin_greeter", ROOT / "system" / "darwin-greeter.py")
        greeter = importlib.util.module_from_spec(greeter_spec)
        greeter_spec.loader.exec_module(greeter)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state, resource = root / "previous.json", root / "gdm-theme.gresource"
            resource.write_bytes(b"theme")
            state.write_text(json.dumps({"owner": "same", "value": "/theme.gresource", "status": "auto"}))
            settings = root / "95-darwin-glass"
            settings.write_text(greeter.settings_text("iphone"))
            with mock.patch.multiple(greeter, STATE=state, DESTINATION=resource,
                                     GDM_DCONF=root, SETTINGS=settings), \
                 mock.patch.object(greeter, "alternative", return_value=(resource, "manual")), \
                 mock.patch.object(greeter, "run") as run:
                greeter.remove("other")
                self.assertTrue(settings.is_file())
                run.assert_not_called()
                self.assertTrue(state.is_file())
                greeter.remove("same")
                self.assertEqual(run.call_args_list, [
                    mock.call("update-alternatives", "--auto", greeter.GROUP),
                    mock.call("update-alternatives", "--remove", greeter.GROUP, resource),
                ])
                self.assertFalse(settings.exists())
            self.assertFalse(state.exists())
            self.assertFalse(resource.exists())

    def test_sync_greeter_rebuilds_from_original_theme_and_preserves_rollback(self):
        spec = importlib.util.spec_from_file_location("darwin_greeter", ROOT / "system" / "darwin-greeter.py")
        greeter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(greeter)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state, resource, original = (root / name for name in ("previous.json", "active", "original"))
            resource.write_bytes(b"old Darwin Glass")
            original.touch()
            previous = {"owner": "same", "value": str(original), "status": "auto"}
            state.write_text(json.dumps(previous))
            with mock.patch.multiple(greeter, STATE=state, DESTINATION=resource,
                                     GDM_DCONF=root, SETTINGS=root / "95-darwin-glass"), \
                 mock.patch.object(greeter, "alternative", return_value=(resource, "manual")), \
                 mock.patch.object(greeter, "build") as build, \
                 mock.patch.object(greeter, "run") as run:
                with self.assertRaisesRegex(RuntimeError, "another installation"):
                    greeter.sync("other", "cyber")
                build.assert_not_called()
                run.assert_not_called()
                greeter.sync("same", "cyber")
                build.assert_called_once_with(original, resource, "cyber")
                self.assertIn("accent-color='green'", (root / "95-darwin-glass").read_text())
                self.assertEqual(run.call_args_list[-1], mock.call(
                    "update-alternatives", "--set", greeter.GROUP, resource))
            self.assertEqual(json.loads(state.read_text()), previous)

    def test_sync_sign_in_records_ownership_for_later_removal(self):
        state = {"phase": "installed", "owner": "same", "palette": "ubuntu"}
        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory) / "installation.json"
            with mock.patch.object(cg.system, "is_ubuntu", return_value=True), \
                 mock.patch.object(cg.shutil, "which", return_value="/usr/bin/tool"), \
                 mock.patch.object(cg, "require"), mock.patch.object(cg.system, "change_greeter") as change:
                cg.sync_greeter(journal, state)
            change.assert_called_once_with("sync", "same", palette="ubuntu")
            self.assertTrue(json.loads(journal.read_text())["greeter"])

    def test_flatpak_config_uses_sandbox_relative_imports_and_restores_user_css(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / ".var/app/org.example.Drawing/config"
            existing = config / "gtk-4.0/gtk.css"
            existing.parent.mkdir(parents=True)
            existing.write_bytes(b"/* user preferences */\n")
            linked = home / ".var/app/org.example.Linked"
            linked.symlink_to(config.parent, target_is_directory=True)
            with mock.patch.object(cg.extras.shutil, "which", return_value="/usr/bin/flatpak"):
                configs = cg.extras.flatpak_configs(home, lambda *args, **kwargs:
                    "org.example.Drawing\norg.example.Drawing\norg.example.Linked\n../invalid\n")
            self.assertEqual(configs, [config])

            changes = []
            cg.extras.prepare_flatpak_gtk(changes, config, light=True)
            self.assertEqual(len(changes), 4)
            self.assertFalse((config / "gtk-3.0").exists())
            for record in changes:
                cg.extras.atomic_write(Path(record["path"]), record["data"], record["mode"])
            self.assertIn(b'../darwin-glass-theme/gtk-4.0/Light/gtk.css', existing.read_bytes())
            self.assertIn(b'../darwin-glass-theme/gtk-3.0/Dark/gtk.css',
                          (config / "gtk-3.0/gtk-dark.css").read_bytes())
            with existing.open("ab") as stream:
                stream.write(b"/* changed after install */\n")
            cg.extras.restore_files(changes)
            self.assertEqual(existing.read_bytes(), b"/* user preferences */\n/* changed after install */\n")
            self.assertFalse((config / "gtk-3.0/gtk-dark.css").exists())

    def test_qt_theme_preserves_existing_kvantum_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory)
            settings = config / "Kvantum/kvantum.kvconfig"
            with mock.patch.dict(os.environ, {"QT_STYLE_OVERRIDE": ""}):
                changes = []
                cg.extras.prepare_qt_theme(changes, config, light=False)
                self.assertEqual([record["data"] for record in changes],
                                 [b"[General]\ntheme=MacTahoeDark\n", b"QT_STYLE_OVERRIDE=kvantum\n"])

                settings.parent.mkdir()
                settings.write_bytes(b"[General]\ntheme=MyTheme\n")
                changes = []
                cg.extras.prepare_qt_theme(changes, config, light=True)
                self.assertEqual(changes, [])
                self.assertEqual(settings.read_bytes(), b"[General]\ntheme=MyTheme\n")

    def test_mactahoe_staging_keeps_variant_assets_and_license(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            license_file = root / "COPYING"
            license_file.write_text("MacTahoe license")
            for color in ("Light", "Dark"):
                release = root / f"MacTahoe-{color}"
                for version in ("gtk-3.0", "gtk-4.0"):
                    gtk = release / version
                    (gtk / "assets").mkdir(parents=True)
                    (gtk / "gtk.css").write_text('@import url("assets/palette.css");')
                    (gtk / "assets" / "palette.css").write_text(color)

            theme = root / "theme"
            cg.extras.stage_tahoe_gtk3(root / "MacTahoe-Light", theme, "Darwin-Glass-Tahoe", license_file)
            self.assertEqual((theme / "gtk-3.0/assets/palette.css").read_text(), "Light")
            self.assertIn("GtkTheme=Darwin-Glass-Tahoe", (theme / "index.theme").read_text())
            self.assertEqual((theme / "COPYING").read_text(), license_file.read_text())

            gtk4 = root / "staged-gtk4"
            cg.extras.copy_gtk(root, gtk4, license_file)
            for color in ("Light", "Dark"):
                self.assertEqual((gtk4 / color / "assets/palette.css").read_text(), color)
            self.assertEqual((gtk4 / "COPYING").read_text(), license_file.read_text())

    def test_existing_app_grid_is_preserved(self):
        def run(*args, **kwargs):
            self.assertIn("app-picker-layout", args)
            return "[{'org.gnome.Nautilus.desktop': <{'position': <0>}>}]"
        self.assertEqual(cg.extras.app_grid_settings(run, Path("/unused"), with_folders=True), ({}, {}))

    def test_unreadable_app_folder_is_skipped_not_fatal(self):
        from unittest.mock import patch
        class Locked(Path):
            def glob(self, pattern):
                raise PermissionError(13, "Permission denied")
        self.assertEqual(cg.extras.desktop_files(Locked("/unused-locked-folder")), [])
        with tempfile.TemporaryDirectory() as temporary:
            apps = Path(temporary)
            (apps / "org.gnome.Calculator.desktop").write_text("[Desktop Entry]\nName=Test\n")
            self.assertEqual([path.name for path in cg.extras.desktop_files(apps)],
                             ["org.gnome.Calculator.desktop"])

    def test_app_folders_use_installed_app_ids(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temporary:
            data = Path(temporary)
            apps = data / "applications"
            apps.mkdir()
            for name in ("org.gnome.Calculator.desktop", "org.gnome.clocks.desktop",
                         "org.gnome.Nautilus.desktop"):
                (apps / name).write_text("[Desktop Entry]\nName=Test\n")
            def run(*args, **kwargs):
                return "@aa{sv} []" if args[-1] == "app-picker-layout" else "@as []"
            with patch.object(cg.extras, "desktop_dirs", return_value=(apps,)):
                values, lists = cg.extras.app_grid_settings(run, data, with_folders=True)
            path = "/org/gnome/desktop/app-folders/folders/darwin-glass-utilities/apps"
            self.assertEqual(values[path], ["org.gnome.Calculator.desktop", "org.gnome.clocks.desktop"])
            self.assertEqual(lists[cg.extras.APP_FOLDER_LIST], ([], ["darwin-glass-utilities"]))

    def test_unsupported_user_extension_shadows_system_copy(self):
        uuid = cg.extras.APPINDICATOR
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for directory, versions in (("user", ["50"]), ("system", ["50", "51"])):
                extension = root / directory / uuid
                extension.mkdir(parents=True)
                (extension / "metadata.json").write_text(json.dumps({"uuid": uuid, "shell-version": versions}))
            dirs = (root / "user", root / "system")
            self.assertIsNone(cg.extras.compatible_extension(dirs, (uuid,), "51"))
            self.assertEqual(cg.extras.compatible_extension(dirs, (uuid,), "50"), uuid)


if __name__ == "__main__":
    unittest.main(verbosity=2)
