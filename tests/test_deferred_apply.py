import base64
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("darwin_glass_cli", ROOT / "darwin-glass.py")
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)

import sys as _sys
_sys.path.insert(0, str(Path(__file__).resolve().parent))
import home_guard  # noqa: E402


def setUpModule():
    # Never touch the real installation in your home folder.
    home_guard.guard(*filter(None, (cli, _sys.modules.get('darwin_updates'), _sys.modules.get('darwin_extras'), _sys.modules.get('darwin_diagnostics'))))


def tearDownModule():
    home_guard.release()


def encode(data):
    return base64.b64encode(data).decode()


class DeferredApplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.patches = [
            mock.patch.object(cli, "PENDING", self.tmp / "pending-login.json"),
            mock.patch.object(cli, "AUTOSTART", self.tmp / "autostart.desktop"),
            mock.patch.object(cli, "write_key"),
            mock.patch.object(cli, "read_key", return_value="new-value"),
            mock.patch.object(cli.shutil, "which", return_value=None),
        ]
        self.write_key = self.patches[2].start()
        for patch in self.patches[:2] + self.patches[3:]:
            patch.start()
        self.addCleanup(lambda: [patch.stop() for patch in self.patches])
        self.journal = self.tmp / "installation.json"
        self.target = self.tmp / "gtk.css"

    def journal_with(self, keys, files):
        self.journal.write_text(json.dumps({"keys": keys, "files": files, "paths": []}))

    def test_pending_changes_are_written_at_sign_in(self):
        self.journal_with(
            {"/org/key": {"before": None, "applied": None, "pending": True}},
            [{"path": str(self.target), "before": None, "applied": "x", "mode": 0o644, "pending": True}],
        )
        cli.write_pending({"keys": {"/org/key": "'value'"},
                           "files": [{"path": str(self.target), "mode": 0o644, "data": encode(b"body")}]})
        cli.AUTOSTART.write_text("entry")

        self.assertEqual(cli.apply_pending(self.journal), 0)

        self.assertEqual(self.target.read_bytes(), b"body")
        self.write_key.assert_called_once_with("/org/key", "'value'")
        state = json.loads(self.journal.read_text())
        self.assertFalse(state["keys"]["/org/key"]["pending"])
        self.assertEqual(state["keys"]["/org/key"]["applied"], "new-value")
        self.assertFalse(state["files"][0]["pending"])
        self.assertFalse(cli.PENDING.exists())
        self.assertFalse(cli.AUTOSTART.exists())

    def test_a_later_user_edit_is_kept(self):
        self.target.write_bytes(b"the user's own edit")
        self.journal_with(
            {},
            [{"path": str(self.target), "before": encode(b"original"), "applied": "x",
              "mode": 0o644, "pending": True}],
        )
        cli.write_pending({"keys": {}, "files": [{"path": str(self.target), "mode": 0o644,
                                                   "data": encode(b"darwin")}]})
        cli.apply_pending(self.journal)
        self.assertEqual(self.target.read_bytes(), b"the user's own edit")

    def test_no_pending_file_only_removes_the_sign_in_entry(self):
        cli.AUTOSTART.write_text("entry")
        self.assertEqual(cli.apply_pending(self.journal), 0)
        self.assertFalse(cli.AUTOSTART.exists())
        self.write_key.assert_not_called()

    def test_sign_in_entry_runs_the_launcher_which_applies_pending(self):
        entry = cli.autostart_entry()
        self.assertIn(f'Exec="{cli.LAUNCHER}"', entry)
        launcher = cli.launcher_text()
        self.assertIn("apply-pending", launcher)
        self.assertIn(sys.executable, launcher)
        self.assertIn("notify-send", launcher)  # a moved repo says so instead of failing silently

    def test_remove_puts_back_darwin_extension_settings_even_after_they_changed(self):
        self.journal.write_text(json.dumps({"keys": {
            cli.TAHOE_DOCK_SETTINGS + "border-radius": {"before": "5.0", "applied": "5.0"}},
            "files": [], "paths": []}))
        state = json.loads(self.journal.read_text())
        with mock.patch.object(cli, "repair_wallpapers", return_value=False), \
             mock.patch.object(cli, "read_key", return_value="2.3"):
            cli.rollback(state, journal=self.journal)
        self.write_key.assert_called_once_with(cli.TAHOE_DOCK_SETTINGS + "border-radius", "5.0")

    def test_rollback_does_not_touch_keys_that_never_applied(self):
        state = {"keys": {"/org/key": {"before": "'old'", "applied": None, "pending": True}},
                 "files": [], "paths": [], "owner": "x"}
        self.journal.write_text("{}")
        with mock.patch.object(cli, "repair_wallpapers", return_value=False), \
             mock.patch.object(cli, "read_key", return_value="'old'"):
            cli.rollback(state, journal=self.journal, interrupted=True)
        self.write_key.assert_not_called()


if __name__ == "__main__":
    unittest.main()
