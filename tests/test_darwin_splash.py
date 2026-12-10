#!/usr/bin/env python3
"""Offline tests for darwin-splash.py. They redirect every system path into a temporary folder."""
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("darwin_splash", ROOT / "darwin-splash.py")
ds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ds)


class Sandbox:
    """A fake boot system: theme folder, default link, Plymouth config and boot image."""

    def __init__(self, temporary):
        base = Path(temporary)
        self.themes = base / "themes"
        self.themes.mkdir()
        self.boot = base / "boot"
        self.boot.mkdir()
        self.backup = base / "state" / "splash"
        (self.themes / "bgrt").mkdir()
        self.default_link = self.themes / "default.plymouth"
        os.symlink("/etc/alternatives/default.plymouth", self.default_link)
        self.conf = base / "etc" / "plymouthd.conf"
        self.conf.parent.mkdir()
        self.conf.write_text("[Daemon]\nTheme=bgrt\n")
        self.initrd = self.boot / f"initrd.img-{os.uname().release}"
        self.initrd.write_bytes(b"original initrd")
        self.calls = []

    def patches(self):
        return [
            mock.patch.object(ds, "THEMES", self.themes),
            mock.patch.object(ds, "DEFAULT_LINK", self.default_link),
            mock.patch.object(ds, "PLYMOUTH_CONF", self.conf),
            mock.patch.object(ds, "BOOT", self.boot),
            mock.patch.object(ds, "BACKUP", self.backup),
            mock.patch.object(ds, "MANIFEST", self.backup / "manifest.json"),
        ]

    def fake_run(self, *args, capture=False, fail_on_rebuild=False):
        self.calls.append(args)
        if args == ("plymouth-set-default-theme",) and capture:
            return "bgrt"
        if fail_on_rebuild and "-R" in args:
            raise subprocess.CalledProcessError(1, args)
        return None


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

    def test_install_backs_up_then_remove_puts_everything_back(self):
        with tempfile.TemporaryDirectory() as temporary:
            box = Sandbox(temporary)
            with mock.patch.multiple(ds.os, geteuid=mock.Mock(return_value=0)), \
                    mock.patch.object(ds, "run", side_effect=box.fake_run), \
                    mock.patch("sys.stdout", new=io.StringIO()), \
                    _enter_all(box.patches()):
                self.assertEqual(ds.main(["install"]), 0)
                # The backup is written before the theme is installed.
                manifest = json.loads((box.backup / "manifest.json").read_text())
                self.assertEqual(manifest["previous_theme"], "bgrt")
                self.assertEqual(manifest["default_link"], "/etc/alternatives/default.plymouth")
                self.assertTrue(manifest["plymouthd_conf"])
                self.assertEqual((box.backup / "initrd.img").read_bytes(), b"original initrd")
                self.assertTrue((box.themes / ds.THEME / "darwin-glass-splash.png").is_file())

                box.initrd.write_bytes(b"new initrd")
                box.conf.write_text("[Daemon]\nTheme=darwin-glass-splash\n")
                self.assertEqual(ds.main(["remove"]), 0)

            self.assertFalse((box.themes / ds.THEME).exists())
            self.assertFalse((box.backup / "manifest.json").exists())
            self.assertEqual(box.initrd.read_bytes(), b"original initrd")
            self.assertEqual(box.conf.read_text(), "[Daemon]\nTheme=bgrt\n")
            self.assertEqual(os.readlink(box.default_link), "/etc/alternatives/default.plymouth")
            self.assertIn(("plymouth-set-default-theme", "-R", "bgrt"), box.calls)

    def test_failed_install_restores_the_backup(self):
        with tempfile.TemporaryDirectory() as temporary:
            box = Sandbox(temporary)
            with mock.patch.multiple(ds.os, geteuid=mock.Mock(return_value=0)), \
                    mock.patch.object(ds, "run", side_effect=lambda *a, **k: box.fake_run(*a, fail_on_rebuild=True, **k)), \
                    mock.patch("sys.stderr", new=io.StringIO()), \
                    _enter_all(box.patches()):
                self.assertEqual(ds.main(["install"]), 1)
            self.assertFalse((box.themes / ds.THEME).exists())
            self.assertFalse((box.backup / "manifest.json").exists())
            self.assertEqual(box.conf.read_text(), "[Daemon]\nTheme=bgrt\n")
            self.assertEqual(box.initrd.read_bytes(), b"original initrd")


def _enter_all(managers):
    from contextlib import ExitStack
    stack = ExitStack()
    for manager in managers:
        stack.enter_context(manager)
    return stack


if __name__ == "__main__":
    unittest.main()
