from pathlib import Path
import struct
import unittest

ROOT = Path(__file__).resolve().parents[1]
ICON = ROOT / "assets/icons/hicolor/256x256/apps/io.github.r316n_bd.DarwinGlass.png"


class AppIconTests(unittest.TestCase):
    def test_icon_is_a_256_pixel_png_named_for_the_app_id(self):
        data = ICON.read_bytes()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        width, height = struct.unpack(">II", data[16:24])
        self.assertEqual((width, height), (256, 256))

    def test_windows_use_the_same_app_id_as_the_icon_file(self):
        import re
        gui = (ROOT / "lib" / "darwin_setup_gui.py").read_text()
        app_id = re.search(r'APP_ID = "([^"]+)"', gui).group(1)
        self.assertEqual(ICON.stem, app_id)


if __name__ == "__main__":
    unittest.main()
