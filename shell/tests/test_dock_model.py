import json
import tempfile
import unittest
from pathlib import Path

from shell.src.ui.dock_model import application_for_window, dock_entries, load_pins, read_desktop_entries, save_pins


class TestDockState(unittest.TestCase):
    def test_missing_state_uses_real_pk_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dock.json"
            self.assertEqual(load_pins(path), ["pk-terminal.desktop", "pk-control-center.desktop"])

    def test_pin_and_unpin_are_persisted_and_deduplicated(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dock.json"
            self.assertEqual(save_pins(path, ["a.desktop", "a.desktop", "b.desktop"]), ["a.desktop", "b.desktop"])
            self.assertEqual(load_pins(path), ["a.desktop", "b.desktop"])
            self.assertEqual(json.loads(path.read_text())["version"], 1)

    def test_reads_only_visible_launchable_desktop_applications(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pk-editor.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=PK Editor\nComment=Write code\nExec=pk-editor %F\nIcon=text-editor\nStartupWMClass=pk-editor\n"
            )
            (root / "internal.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Internal\nNoDisplay=true\nExec=internal\n"
            )
            entries = read_desktop_entries([root])
            self.assertEqual(list(entries), ["pk-editor.desktop"])
            self.assertEqual(entries["pk-editor.desktop"].comment, "Write code")

    def test_running_apps_are_derived_from_actual_windows(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pk-terminal.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=PK Terminal\nExec=pk-terminal\nIcon=utilities-terminal\nStartupWMClass=foot\n"
            )
            apps = read_desktop_entries([root])
            window = {"id": 33, "app_id": "foot", "name": "~/pk-os"}
            self.assertEqual(application_for_window(window, apps), "pk-terminal.desktop")
            self.assertEqual(dock_entries([], apps, [window]), [(apps["pk-terminal.desktop"], [33], False)])
            self.assertEqual(dock_entries(["pk-terminal.desktop"], apps, []), [(apps["pk-terminal.desktop"], [], True)])


if __name__ == "__main__":
    unittest.main()
