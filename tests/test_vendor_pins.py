import importlib.util
from pathlib import Path
import unittest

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


class VendoredPinTests(unittest.TestCase):
    def test_every_vendored_folder_matches_the_pinned_revision_in_code(self):
        # The installer refuses to use a vendored folder whose PINNED file disagrees with
        # SOURCES. Catch that here, before it reaches an install.
        checked = 0
        for name, (slug, revision, _) in cli.SOURCES.items():
            pinned = ROOT / "vendor" / name / "PINNED"
            if not pinned.is_file():
                continue
            checked += 1
            self.assertEqual(pinned.read_text().split(), [slug, revision], name)
        self.assertGreater(checked, 0)

    def test_whitesur_fetch_includes_the_solid_variants_that_the_installer_uses(self):
        patterns = cli.SOURCES["whitesur"][2]
        self.assertIn("/release/WhiteSur-Dark-solid.tar.xz", patterns)
        self.assertIn("/release/WhiteSur-Light-solid.tar.xz", patterns)


if __name__ == "__main__":
    unittest.main()
