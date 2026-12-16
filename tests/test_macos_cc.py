import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("darwin_glass_cli", ROOT / "darwin-glass.py")
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)

gui_spec = importlib.util.spec_from_file_location(
    "darwin_setup_gui_test", ROOT / "lib" / "darwin_setup_gui.py")
gui = importlib.util.module_from_spec(gui_spec)
gui_spec.loader.exec_module(gui)

import sys as _sys
_sys.path.insert(0, str(Path(__file__).resolve().parent))
import home_guard  # noqa: E402


def setUpModule():
    # Never touch the real installation in your home folder.
    home_guard.guard(*filter(None, (cli, _sys.modules.get('darwin_updates'),
                                   _sys.modules.get('darwin_extras'),
                                   _sys.modules.get('darwin_diagnostics'),
                                   _sys.modules.get('darwin_setup_gui'))))


def tearDownModule():
    home_guard.release()


def opts(**overrides):
    values = {
        "full": False, "expanded": False, "control_center": None, "widgets": None,
        "rounded_corners": False, "cursor": False, "fonts": False,
        "wallpapers_extra": False, "shell_theme": False, "tray": False,
        "app_grid": False, "font_dir": None, "font_name": None, "spotlight": None,
        "palette": "iphone", "app_theme": None, "accent": None, "flatpak_gtk": None, "qt_theme": None,
        "system": None, "reduced_motion": False, "genie": True, "wobbly": True,
    }
    values.update(overrides)
    return argparse.Namespace(**values)


class MacOSCCPanelTests(unittest.TestCase):
    def test_panel_keys_are_absolute_dconf_paths(self):
        values = cli.macos_cc_panel_values(opts(spotlight=False))
        self.assertTrue(values)
        self.assertTrue(all(key.startswith("/org/gnome/") for key in values))

    def test_duplicate_panel_icons_are_hidden_and_cc_kept(self):
        values = cli.macos_cc_panel_values(opts(spotlight=False))
        base = "/org/gnome/shell/extensions/macos-control-center/"
        self.assertEqual(values[base + "show-panel-control-center"], "false")
        self.assertEqual(values[base + "show-panel-spotlight"], "true")
        for key in cli.MACOS_CC_DUPLICATE_PANEL_KEYS:
            self.assertEqual(values[base + key], "false")

    def test_spotlight_is_hidden_only_when_darwin_glass_owns_it(self):
        values = cli.macos_cc_panel_values(opts(spotlight=True))
        base = "/org/gnome/shell/extensions/macos-control-center/"
        self.assertEqual(values[base + "show-panel-spotlight"], "false")
        self.assertEqual(values[base + "show-panel-control-center"], "false")

    def test_extension_lists_enable_cc_and_suspend_search_light(self):
        args = argparse.Namespace(spotlight=False, widgets=None, edge_glow=False,
                                 disable_widgets=False, tray=False)
        with mock.patch.object(cli, "run", side_effect=["@as []", "@as []"]):
            lists = cli.extension_lists(args, [cli.MACOS_CC])
        enabled = lists[cli.SHELL + "enabled-extensions"][1]
        disabled = lists[cli.SHELL + "disabled-extensions"][1]
        self.assertIn(cli.MACOS_CC, enabled)
        self.assertIn("search-light@icedman.github.com", disabled)


class InstallOptionTests(unittest.TestCase):
    def test_full_enables_control_center_and_expanded(self):
        args = opts(full=True)
        cli.install_options(args)
        self.assertTrue(args.control_center)
        self.assertTrue(args.expanded)

    def test_expanded_enables_control_center(self):
        args = opts(expanded=True)
        cli.install_options(args)
        self.assertTrue(args.control_center)

    def test_control_center_alone_enables_it(self):
        args = opts(control_center=True)
        cli.install_options(args)
        self.assertTrue(args.control_center)
        self.assertFalse(args.expanded)

    def test_no_control_center_overrides_full(self):
        args = opts(full=True, control_center=False)
        cli.install_options(args)
        self.assertFalse(args.control_center)
        self.assertTrue(args.expanded)


class GraphicalSetupTests(unittest.TestCase):
    def test_control_center_switch_adds_the_opt_out(self):
        args = gui.install_arguments(
            "full", "dark", "iphone", "3d-holographic", "both",
            spotlight=True, keep_wallpaper=False, reduced_motion=False,
            flatpak=True, qt=True, greeter=False, control_center=False,
        )
        self.assertIn("--no-control-center", args)

    def test_control_center_switch_default_uses_full(self):
        args = gui.install_arguments(
            "full", "dark", "iphone", "3d-holographic", "both",
            spotlight=True, keep_wallpaper=False, reduced_motion=False,
            flatpak=True, qt=True, greeter=False, control_center=True,
        )
        self.assertNotIn("--no-control-center", args)


class VendorManifestTests(unittest.TestCase):
    def tree_hash(self, root):
        digest = hashlib.sha256()
        files = sorted(path for path in root.rglob("*")
                       if path.is_file() and path.name != "VENDOR-MANIFEST.json")
        for path in files:
            relative = path.relative_to(root).as_posix()
            digest.update(relative.encode())
            digest.update(b"\0")
            digest.update(path.read_bytes())
            digest.update(b"\0")
        return digest.hexdigest(), len(files)

    def test_manifest_matches_the_vendor_tree(self):
        vendor = ROOT / "vendor" / "macos-control-center@keyunge.dev"
        manifest = json.loads((vendor / "VENDOR-MANIFEST.json").read_text())
        digest, count = self.tree_hash(vendor)
        self.assertEqual(manifest["tree_sha256"], digest)
        self.assertEqual(manifest["file_count"], count)
        self.assertEqual(manifest["commit"], "36f7987b2ef2e4a47a40a77f83c02f1c321d12c5")

    def test_non_redistributable_icons_are_removed_and_documented(self):
        vendor = ROOT / "vendor" / "macos-control-center@keyunge.dev"
        self.assertFalse((vendor / "icons").exists())
        self.assertFalse((vendor / "icons-sfsymbols").exists())
        notices = (vendor / "VENDOR-NOTICES.md").read_text()
        self.assertIn("Apple SF Symbols", notices)
        self.assertIn("Icons8", notices)
        self.assertIn("GNOME theme icons", (vendor / "icons.js").read_text())
        self.assertTrue((ROOT / "vendor/tahoe/extensions/liquidglass-widgets@local/NOTICE.md").is_file())


if __name__ == "__main__":
    unittest.main()