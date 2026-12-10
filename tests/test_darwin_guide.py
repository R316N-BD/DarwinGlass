import importlib.util
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("darwin_guide", ROOT / "darwin_guide.py")
guide = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guide)


class GuideTests(unittest.TestCase):
    def test_steps_run_in_the_documented_order(self):
        self.assertEqual([step.key for step in guide.steps()],
                         ["check", "packages", "desktop", "greeter", "splash", "restart"])

    def test_every_step_explains_why(self):
        for step in guide.steps():
            self.assertTrue(step.why.strip(), step.key)

    def test_run_everything_chain_is_packages_desktop_splash_in_order(self):
        argv = guide.chained_argv(guide.steps(python="/usr/bin/python3"))
        self.assertEqual(argv[:2], ["bash", "-c"])
        commands = argv[2].split(" && ")
        self.assertEqual(len(commands), 3)
        self.assertIn("apt-get install --yes plymouth initramfs-tools", commands[0])
        self.assertIn("darwin-glass.py install --full", commands[1])
        self.assertIn("darwin-splash.py install", commands[2])
        self.assertTrue(commands[2].startswith("sudo "))

    def test_chain_never_includes_the_optional_login_screen_or_restart(self):
        argv = guide.chained_argv(guide.steps(python="/usr/bin/python3"))[2]
        self.assertNotIn("sync-greeter", argv)
        self.assertNotIn("reboot", argv)
        self.assertNotIn(" status", argv)

    def test_splash_step_reports_missing_plymouth_before_running(self):
        splash = next(step for step in guide.steps() if step.key == "splash")
        with mock.patch.object(guide.shutil, "which", return_value=None):
            self.assertEqual(guide.missing_for(splash), "update-initramfs")
        with mock.patch.object(guide.shutil, "which", return_value="/usr/bin/plymouth-set-default-theme"):
            self.assertIsNone(guide.missing_for(splash))

    def test_restart_step_only_shows_information(self):
        restart = next(step for step in guide.steps() if step.key == "restart")
        self.assertIsNone(restart.argv)

    def test_chain_refuses_to_run_nothing(self):
        with self.assertRaises(ValueError):
            guide.chained_argv(())


if __name__ == "__main__":
    unittest.main()
