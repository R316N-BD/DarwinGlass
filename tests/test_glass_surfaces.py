import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "lib"))
import darwin_preferences as prefs  # noqa: E402

spec = importlib.util.spec_from_file_location("darwin_extras", ROOT / "lib" / "darwin_extras.py")
extras = importlib.util.module_from_spec(spec)
spec.loader.exec_module(extras)


def snapshot(dock, keys):
    state = {"owner": "x", "phase": "installed", "dock": dock,
             "keys": {key: {"before": None, "applied": "true"} for key in keys}}
    preferences = prefs.Preferences(None, lambda key: "true", lambda key, value: None,
                                    lambda state, journal=None: None, lambda value: value)
    return preferences._snapshot(state)


class GlassSurfaceTests(unittest.TestCase):
    def test_each_surface_has_a_switch(self):
        for key, label in prefs.GLASS_SURFACES.items():
            self.assertEqual(prefs.FIELDS[key].kind, "switch")
            self.assertEqual(prefs.FIELDS[key].label, label)
        self.assertIn("Menu bar glass", prefs.GLASS_SURFACES.values())
        self.assertIn("Window glass", prefs.GLASS_SURFACES.values())
        self.assertIn("Menus and Quick Settings glass", prefs.GLASS_SURFACES.values())

    def test_only_the_unified_dock_switch_is_shown(self):
        dock_key = prefs.DOCK_GLASS["tahoe"]
        self.assertEqual(dock_key, prefs.DOCK_GLASS["golden-gate"])
        keys = [*prefs.GLASS_SURFACES, dock_key]
        tahoe = snapshot("tahoe", keys).current
        golden = snapshot("golden-gate", keys).current
        self.assertIn(dock_key, tahoe)
        self.assertIn(dock_key, golden)
        # Golden Gate's own dock switch is no longer installed; the unified
        # dock extension owns the switch.
        self.assertNotIn(prefs.GG + "shell-blur-dock", tahoe)
        self.assertNotIn(prefs.GG + "shell-blur-dock", golden)

    def test_surface_switches_only_show_when_the_installer_recorded_them(self):
        current = snapshot("tahoe", []).current
        self.assertFalse(any(key in current for key in prefs.GLASS_SWITCH_KEYS))

    def test_installer_gives_each_surface_the_liquid_glass_pipeline(self):
        values = extras.blur_settings(ROOT / "vendor/tahoe/configs/extensions.dconf")
        for area in ("panel", "popup", "applications", "dash-to-dock"):
            key = prefs.BLUR + f"{area}/pipeline"
            self.assertEqual(values[key], "pipeline_liquid_glass", key)

    def test_installer_still_leaves_surface_glass_off_by_default(self):
        values = extras.blur_settings(ROOT / "vendor/tahoe/configs/extensions.dconf")
        for area in ("panel", "popup", "applications"):
            self.assertIs(values[prefs.BLUR + f"{area}/blur"], False)

    def test_expanded_preset_enables_panel_window_and_popup_glass(self):
        values = extras.blur_settings(ROOT / "vendor/tahoe/configs/extensions.dconf", expanded=True)
        for area in ("panel", "popup", "applications"):
            self.assertIs(values[prefs.BLUR + f"{area}/blur"], True)
        self.assertIs(values[prefs.BLUR + "dash-to-dock/blur"], False)


if __name__ == "__main__":
    unittest.main()
