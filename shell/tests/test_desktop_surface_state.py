import tempfile
import unittest
from pathlib import Path

from shell.src.ui.desktop_surface import load_preferences, responsive_surface_size, save_preferences, sway_theme_content


class TestDesktopSurfaceState(unittest.TestCase):
    def test_theme_and_motion_preferences_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "desktop.json"
            saved = {"theme": "light", "scale": 1.0, "reduced_motion": True}
            save_preferences(saved, path)
            self.assertEqual(load_preferences(path), saved)

    def test_theme_variables_cover_sway_workspace_palette(self):
        dark = sway_theme_content("dark")
        light = sway_theme_content("light")
        self.assertIn("set $pk_bg #0d1115", dark)
        self.assertIn("set $pk_accent #70d7cf", dark)
        self.assertIn("set $pk_bg #f2f5f4", light)
        self.assertIn("set $pk_accent #087f79", light)

    def test_surfaces_fit_common_and_compact_outputs(self):
        self.assertEqual(responsive_surface_size(440, 610, 1280, 800), (440, 610))
        self.assertEqual(responsive_surface_size(440, 610, 800, 600), (440, 528))
        self.assertEqual(responsive_surface_size(440, 610, 640, 480), (440, 408))


if __name__ == "__main__":
    unittest.main()
