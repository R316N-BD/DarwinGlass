import importlib.util
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("darwin_updates", ROOT / "lib" / "darwin_updates.py")
updates = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updates)

import sys as _sys
_sys.path.insert(0, str(Path(__file__).resolve().parent))
import home_guard  # noqa: E402


def setUpModule():
    # Never touch the real installation in your home folder.
    home_guard.guard(updates)


def tearDownModule():
    home_guard.release()


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin", "HOME": "/tmp"})


class UpdateCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.remote = base / "remote.git"
        self.work = base / "work"
        self.copy = base / "copy"
        git("init", "-q", "--bare", "-b", "main", str(self.remote), cwd=base)
        git("init", "-q", "-b", "main", str(self.work), cwd=base)
        (self.work / "a.txt").write_text("1")
        git("add", ".", cwd=self.work)
        git("commit", "-q", "-m", "one", cwd=self.work)
        git("remote", "add", "origin", str(self.remote), cwd=self.work)
        git("push", "-q", "origin", "main", cwd=self.work)
        git("clone", "-q", str(self.remote), str(self.copy), cwd=base)

    def tearDown(self):
        self.tmp.cleanup()

    def publish(self, text):
        (self.work / "a.txt").write_text(text)
        git("commit", "-qam", text, cwd=self.work)
        git("push", "-q", "origin", "main", cwd=self.work)

    def test_up_to_date_returns_zero(self):
        out = io.StringIO()
        with mock.patch("sys.stdout", new=out):
            self.assertEqual(updates.check(self.copy), 0)
        self.assertIn("up to date", out.getvalue())

    def test_new_commits_are_reported_and_not_applied(self):
        self.publish("2")
        self.publish("3")
        before = (self.copy / "a.txt").read_text()
        out = io.StringIO()
        with mock.patch("sys.stdout", new=out):
            self.assertEqual(updates.check(self.copy), 1)
        self.assertIn("2 new changes on origin/main", out.getvalue())
        self.assertEqual((self.copy / "a.txt").read_text(), before, "check must never change the files")

    def test_unreachable_remote_is_a_clear_error_not_a_crash(self):
        git("remote", "set-url", "origin", str(self.tmp.name) + "/missing.git", cwd=self.copy)
        out = io.StringIO()
        with mock.patch("sys.stdout", new=out):
            self.assertEqual(updates.check(self.copy), 2)
        self.assertIn("Could not reach GitHub", out.getvalue())

    def test_update_available_is_a_successful_systemd_check(self):
        service = updates.unit_files(Path("/opt/dg"), "/usr/bin/python3")["darwin-glass-update.service"]
        self.assertIn("SuccessExitStatus=1", service.splitlines())
        self.assertNotIn("SuccessExitStatus=1 2", service.splitlines())

    def test_unit_files_run_the_check_and_never_install(self):
        files = updates.unit_files(Path("/opt/dg"), "/usr/bin/python3")
        service = files["darwin-glass-update.service"]
        timer = files["darwin-glass-update.timer"]
        self.assertIn("check-updates --notify", service)
        exec_line = next(line for line in service.splitlines() if line.startswith("ExecStart="))
        self.assertNotIn(" install", exec_line)
        self.assertIn("OnCalendar=daily", timer)


if __name__ == "__main__":
    unittest.main()
