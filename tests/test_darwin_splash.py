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
spec = importlib.util.spec_from_file_location("darwin_splash", ROOT / "system" / "darwin-splash.py")
ds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ds)


class Sandbox:
    """A fake boot system with Ubuntu's update-alternatives choice for the boot theme."""

    def __init__(self, temporary):
        base = Path(temporary)
        self.themes = base / "themes"
        self.themes.mkdir()
        self.boot = base / "boot"
        self.boot.mkdir()
        self.backup = base / "state" / "splash"
        self.bgrt = self.themes / "bgrt" / "bgrt.plymouth"
        self.bgrt.parent.mkdir()
        self.bgrt.write_text("[Plymouth Theme]\nName=bgrt\n")
        self.default_link = self.themes / "default.plymouth"
        self.conf = base / "etc" / "plymouthd.conf"
        self.conf.parent.mkdir()
        self.conf.write_text("[Daemon]\nTheme=bgrt\n")
        self.initrd = self.boot / f"initrd.img-{os.uname().release}"
        self.initrd.write_bytes(b"original initrd")
        # The state update-alternatives would keep for default.plymouth.
        self.value = str(self.bgrt)
        self.status = "auto"
        self.choices = [str(self.bgrt)]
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
        if args[:2] == ("update-alternatives", "--query"):
            lines = [f"Name: {ds.ALTERNATIVE}", f"Link: {self.default_link}",
                     f"Status: {self.status}", f"Value: {self.value}", ""]
            lines += [f"Alternative: {choice}\nPriority: 100\n" for choice in self.choices]
            return "\n".join(lines)
        if args[0] == "update-alternatives":
            action = args[1]
            if action == "--install":
                self.choices.append(args[4])
            elif action == "--set":
                self.value, self.status = args[3], "manual"
            elif action == "--auto":
                self.value, self.status = str(self.bgrt), "auto"
            elif action == "--remove":
                self.choices.remove(args[3])
                if self.value == args[3]:
                    self.value, self.status = str(self.bgrt), "auto"
            return None
        if args[0] == "update-initramfs" and fail_on_rebuild:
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
            self.assertIn('frames[0] = Image("frame-00.png");', script)
            self.assertIn(f'frames[{len(ds.FRAMES) - 1}] = Image("frame-{len(ds.FRAMES) - 1:02d}.png");', script)
            self.assertIn(f"frame_count = {len(ds.FRAMES)};", script)
            self.assertIn("logo.sprite.SetImage(frames[frame]);", script)
            self.assertIn("Plymouth.SetRefreshFunction(refresh_callback);", script)
            for index in range(len(ds.FRAMES)):
                self.assertTrue((directory / f"frame-{index:02d}.png").is_file())

    def test_animation_has_all_frames_from_the_gif(self):
        # The uploaded GIF has 16 frames; they must all ship with the splash.
        self.assertEqual(len(ds.FRAMES), 16)

    def test_install_needs_root(self):
        with mock.patch.object(ds.os, "geteuid", return_value=1000), \
                mock.patch("sys.stderr", new=io.StringIO()) as err:
            self.assertEqual(ds.main(["install"]), 1)
        self.assertIn("sudo", err.getvalue())

    def test_install_selects_the_splash_and_remove_restores_the_previous_choice(self):
        with tempfile.TemporaryDirectory() as temporary:
            box = Sandbox(temporary)
            with mock.patch.multiple(ds.os, geteuid=mock.Mock(return_value=0)), \
                    mock.patch.object(ds, "run", side_effect=box.fake_run), \
                    mock.patch("sys.stdout", new=io.StringIO()), \
                    _enter_all(box.patches()):
                self.assertEqual(ds.main(["install"]), 0)
                # The backup records the previous choice before anything changes.
                manifest = json.loads((box.backup / "manifest.json").read_text())
                self.assertEqual(manifest["previous_value"], str(box.bgrt))
                self.assertEqual(manifest["previous_status"], "auto")
                self.assertTrue(manifest["plymouthd_conf"])
                self.assertEqual((box.backup / "initrd.img").read_bytes(), b"original initrd")
                self.assertTrue((box.themes / ds.THEME / "darwin-glass-splash.png").is_file())
                self.assertEqual(box.value, str(ds.theme_file()))
                self.assertIn(("update-initramfs", "-u"), box.calls)

                box.initrd.write_bytes(b"new initrd")
                box.conf.write_text("[Daemon]\nTheme=darwin-glass-splash\n")
                self.assertEqual(ds.main(["remove"]), 0)

            self.assertFalse((box.themes / ds.THEME).exists())
            self.assertFalse((box.backup / "manifest.json").exists())
            self.assertEqual(box.initrd.read_bytes(), b"original initrd")
            self.assertEqual(box.conf.read_text(), "[Daemon]\nTheme=bgrt\n")
            self.assertEqual(box.value, str(box.bgrt))
            self.assertEqual(box.status, "auto")
            self.assertEqual(box.choices, [str(box.bgrt)])

    def test_remove_restores_a_hand_picked_previous_theme(self):
        with tempfile.TemporaryDirectory() as temporary:
            box = Sandbox(temporary)
            box.status = "manual"
            with mock.patch.multiple(ds.os, geteuid=mock.Mock(return_value=0)), \
                    mock.patch.object(ds, "run", side_effect=box.fake_run), \
                    mock.patch("sys.stdout", new=io.StringIO()), \
                    _enter_all(box.patches()):
                self.assertEqual(ds.main(["install"]), 0)
                self.assertEqual(ds.main(["remove"]), 0)
            self.assertEqual(box.value, str(box.bgrt))
            self.assertEqual(box.status, "manual")

    def test_failed_install_restores_the_backup_and_the_previous_choice(self):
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
            self.assertEqual(box.value, str(box.bgrt))
            self.assertEqual(box.choices, [str(box.bgrt)])

    def test_missing_boot_tools_are_reported_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as temporary:
            box = Sandbox(temporary)
            missing = FileNotFoundError(2, "No such file", "update-alternatives")
            with mock.patch.multiple(ds.os, geteuid=mock.Mock(return_value=0)), \
                    mock.patch.object(ds, "run", side_effect=missing), \
                    mock.patch("sys.stderr", new=io.StringIO()) as err, \
                    _enter_all(box.patches()):
                self.assertEqual(ds.main(["install"]), 1)
            self.assertIn("sudo apt install plymouth initramfs-tools", err.getvalue())


def _enter_all(managers):
    from contextlib import ExitStack
    stack = ExitStack()
    for manager in managers:
        stack.enter_context(manager)
    return stack


if __name__ == "__main__":
    unittest.main()
