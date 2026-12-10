import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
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


class SaveInstallOptionsTests(unittest.TestCase):
    def test_saves_the_flags_without_replace_old_or_dry_run(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "darwin-glass" / "install-options.json"
            with mock.patch.object(cli, "INSTALL_OPTIONS", target):
                cli.save_install_options(["--full", "--edge-glow", "--replace-old", "--dry-run",
                                          "--widgets", "both", "--font-dir", "fonts"])
            self.assertEqual(json.loads(target.read_text()),
                             ["--full", "--edge-glow", "--widgets", "both", "--font-dir", "fonts"])

    def test_a_second_save_replaces_the_first(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "install-options.json"
            with mock.patch.object(cli, "INSTALL_OPTIONS", target):
                cli.save_install_options(["--full"])
                cli.save_install_options(["--solid"])
            self.assertEqual(json.loads(target.read_text()), ["--solid"])


if __name__ == "__main__":
    unittest.main()
