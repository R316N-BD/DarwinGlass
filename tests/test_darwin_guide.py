import importlib.util
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("darwin_guide", ROOT / "lib" / "darwin_guide.py")
guide = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guide)

import sys as _sys
_sys.path.insert(0, str(Path(__file__).resolve().parent))
import home_guard  # noqa: E402


def setUpModule():
    # Never touch the real installation in your home folder.
    home_guard.guard(*filter(None, (guide, _sys.modules.get('darwin_updates'), _sys.modules.get('darwin_extras'), _sys.modules.get('darwin_diagnostics'))))


def tearDownModule():
    home_guard.release()


class GuideTests(unittest.TestCase):
    def test_steps_run_in_the_documented_order(self):
        self.assertEqual([step.key for step in guide.steps()],
                         ["update", "check", "packages", "desktop", "greeter", "splash", "restart"])

    def test_every_step_explains_why(self):
        for step in guide.steps():
            self.assertTrue(step.why.strip(), step.key)

    def test_run_everything_asks_for_the_password_once_then_runs_in_order(self):
        script = guide.chained_argv(guide.steps(python="/usr/bin/python3"))[2]
        self.assertTrue(script.startswith("sudo -v || exit 1;"))
        self.assertIn("sudo -n true; sleep 50", script)  # keeps the approval alive
        self.assertIn("trap 'kill $keeper", script)      # and stops it when done
        order = ["sudo apt-get update", "git pull --ff-only", "darwin-glass.py status", "apt-get install --yes",
                 "darwin-glass.py install --full", "sync-greeter", "darwin-splash.py install"]
        positions = [script.index(part) for part in order]
        self.assertEqual(positions, sorted(positions))

    def test_package_list_covers_the_installer_splash_and_fonts(self):
        for name in ("git", "dconf-cli", "python3-gi", "gir1.2-gtk-4.0", "plymouth",
                     "initramfs-tools", "fonts-inter", "fonts-jetbrains-mono"):
            self.assertIn(name, guide.PACKAGES)

    def test_login_screen_failure_is_skipped_not_fatal(self):
        command = guide.chained_argv(guide.steps(python="/usr/bin/python3"))[2]
        self.assertIn("(/usr/bin/python3 darwin-glass.py sync-greeter || echo 'Skipped: Refresh the login screen (optional)')", command)

    def test_chain_checks_status_first_and_never_reboots(self):
        argv = guide.chained_argv(guide.steps(python="/usr/bin/python3"))[2]
        self.assertIn("darwin-glass.py status", argv)
        self.assertNotIn("reboot", argv)

    def test_splash_step_reports_missing_plymouth_before_running(self):
        splash = next(step for step in guide.steps() if step.key == "splash")
        with mock.patch.object(guide.shutil, "which", return_value=None):
            self.assertEqual(guide.missing_for(splash), "update-initramfs")
        with mock.patch.object(guide.shutil, "which", return_value="/usr/bin/plymouth-set-default-theme"):
            self.assertIsNone(guide.missing_for(splash))

    def test_restart_step_only_shows_information(self):
        restart = next(step for step in guide.steps() if step.key == "restart")
        self.assertIsNone(restart.argv)

    def test_restart_button_uses_systemctl_reboot_ignoring_inhibitors(self):
        self.assertEqual(guide.RESTART_COMMAND, ("systemctl", "reboot", "-i"))

    def test_chain_refuses_to_run_nothing(self):
        with self.assertRaises(ValueError):
            guide.chained_argv(())



class TestOneWindow(unittest.TestCase):
    def test_desktop_step_installs_the_setup_choices(self):
        chosen = ["install", "--full", "--palette", "cyber", "--effect", "tilt", "--widgets", "clock"]
        desktop = next(step for step in guide.steps(python="py", desktop=chosen) if step.key == "desktop")
        self.assertEqual(desktop.argv, ("py", "darwin-glass.py", *chosen, "--replace-old"))

    def test_desktop_step_without_choices_uses_the_preset(self):
        desktop = next(step for step in guide.steps(python="py") if step.key == "desktop")
        self.assertEqual(desktop.argv, ("py", "darwin-glass.py", *guide.DEFAULT_DESKTOP, "--replace-old"))

    def test_setup_and_guide_share_one_window(self):
        app = (ROOT / "lib" / "darwin_app.py").read_text()
        self.assertIn('add_titled(self.setup, "setup", "Setup")', app)
        self.assertIn('add_titled(self.guide, "guide", "Guide")', app)
        self.assertIn("guide_page(Gtk, root, self.setup.chosen_arguments)", app)

if __name__ == "__main__":
    unittest.main()
