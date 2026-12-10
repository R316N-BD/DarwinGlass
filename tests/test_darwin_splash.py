#!/usr/bin/env python3
"""Offline tests for darwin-splash.py. They do not touch the real boot theme."""
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("darwin_splash", ROOT / "darwin-splash.py")
ds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ds)


class SplashTests(unittest.TestCase):
    def test_theme_files_reference_the_picture_and_script(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            ds.write_theme(directory)
            self.assertTrue((directory / "darwin-glass-splash.png").is_file())
            plymouth = (directory / "darwin-glass-splash.plymouth").read_text()
            self.assertIn("ModuleName=script", plymouth)
            self.assertIn(f"ScriptFile={directory}/darwin-glass-splash.script", plymouth)
            script = (directory / "darwin-glass-splash.script").read_text()
            self.assertIn('Image("darwin-glass-splash.png")', script)
            self.assertIn("Plymouth.SetRefreshFunction(refresh_callback);", script)

    def test_install_needs_root(self):
        with mock.patch.object(ds.os, "geteuid", return_value=1000), \
                mock.patch("sys.stderr", new=io.StringIO()) as err:
            self.assertEqual(ds.main(["install"]), 1)
        self.assertIn("sudo", err.getvalue())

    def test_install_then_remove_restores_previous_theme(self):
        with tempfile.TemporaryDirectory() as temporary:
            themes = Path(temporary) / "themes"
            themes.mkdir()
            state = Path(temporary) / "state" / "splash-previous.json"
            calls = []

            def fake_run(*args, capture=False):
                calls.append(args)
                if args == ("plymouth-set-default-theme",) and capture:
                    return "bgrt"
                return None

            with mock.patch.object(ds, "THEMES", themes), mock.patch.object(ds, "STATE", state), \
                    mock.patch.object(ds, "run", side_effect=fake_run), \
                    mock.patch.object(ds.os, "geteuid", return_value=0), \
                    mock.patch("sys.stdout", new=io.StringIO()):
                self.assertEqual(ds.main(["install"]), 0)
                self.assertTrue((themes / ds.THEME / "darwin-glass-splash.png").is_file())
                self.assertEqual(json.loads(state.read_text()), {"previous": "bgrt"})
                self.assertIn(("plymouth-set-default-theme", "-R", ds.THEME), calls)
                self.assertEqual(ds.main(["remove"]), 0)
            self.assertFalse((themes / ds.THEME).exists())
            self.assertFalse(state.exists())
            self.assertIn(("plymouth-set-default-theme", "-R", "bgrt"), calls)


if __name__ == "__main__":
    unittest.main()
