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

    def test_run_everything_asks_for_the_password_once_then_runs_in_order(self):
        argv = guide.chained_argv(guide.steps(python="/usr/bin/python3"))
        self.assertEqual(argv[:2], ["bash", "-c"])
        commands = argv[2].split(" && ")
        self.assertEqual(commands[0], "sudo -v")
        self.assertIn("apt-get install --yes plymouth", commands[1])
        self.assertIn("darwin-glass.py install --full", commands[2])
        self.assertIn("sync-greeter", commands[3])
        self.assertTrue(commands[4].startswith("sudo /usr/bin/python3 darwin-splash.py install"))
        self.assertEqual(len(commands), 5)

    def test_login_screen_failure_is_skipped_not_fatal(self):
        command = guide.chained_argv(guide.steps(python="/usr/bin/python3"))[2]
        self.assertIn("(/usr/bin/python3 darwin-glass.py sync-greeter || echo 'Skipped: Refresh the login screen (optional)')", command)

    def test_chain_never_includes_restart_or_the_status_check(self):
        argv = guide.chained_argv(guide.steps(python="/usr/bin/python3"))[2]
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
