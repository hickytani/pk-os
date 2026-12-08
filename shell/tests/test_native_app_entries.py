"""Desktop metadata and launch wrappers for the native PK applications."""

from __future__ import annotations

import configparser
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
APPS = ROOT / "shell" / "apps"


class TestNativeApplicationEntries(unittest.TestCase):
    def test_each_native_app_has_one_desktop_entry_and_executable_wrapper(self):
        entries = {"pk-files": "pk-files.desktop", "pk-settings": "pk-control-center.desktop",
                   "pk-system-monitor": "pk-system-monitor.desktop", "pk-store": "pk-store.desktop",
                   "pk-text-editor": "pk-text-editor.desktop"}
        for name, desktop_name in entries.items():
            with self.subTest(app=name):
                entry_path = APPS / desktop_name
                executable = APPS / name
                self.assertTrue(entry_path.is_file())
                self.assertTrue(executable.is_file())
                parser = configparser.ConfigParser(interpolation=None)
                parser.read(entry_path, encoding="utf-8")
                entry = parser["Desktop Entry"]
                self.assertEqual(entry.get("Type"), "Application")
                expected_exec = f"{name} %F" if name == "pk-text-editor" else name
                self.assertEqual(entry.get("Exec"), expected_exec)
                self.assertEqual(entry.getboolean("Terminal"), False)
                self.assertTrue(entry.get("Name", "").startswith("PK "))
                self.assertTrue(entry.get("StartupWMClass"))

    def test_settings_alias_is_the_only_visible_pk_settings_launcher_entry(self):
        visible = []
        for path in APPS.glob("*.desktop"):
            parser = configparser.ConfigParser(interpolation=None)
            parser.read(path, encoding="utf-8")
            if parser.has_section("Desktop Entry") and parser["Desktop Entry"].get("Name") == "PK Settings":
                visible.append(path.name)
        self.assertEqual(visible, ["pk-control-center.desktop"])
        self.assertEqual(configparser.ConfigParser(interpolation=None).read(APPS / visible[0]), [str(APPS / visible[0])])

    def test_text_editor_is_a_terminal_application_for_text_types(self):
        parser = configparser.ConfigParser(interpolation=None)
        parser.read(APPS / "pk-text-editor.desktop", encoding="utf-8")
        entry = parser["Desktop Entry"]
        self.assertEqual(entry.get("Exec"), "pk-text-editor %F")
        self.assertIn("text/plain;", entry.get("MimeType", ""))
        self.assertIn("/usr/bin/nano", (APPS / "pk-text-editor").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
