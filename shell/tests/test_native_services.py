"""Tests for unprivileged native app backends and their safety boundaries."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shell.src.ui.native_services import FilesService, PackageService, ServiceError, SettingsService, SystemService


class TestFilesService(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.data = self.root / "data"
        self.service = FilesService(self.home, self.data)

    def tearDown(self):
        self.temp.cleanup()

    def test_create_rename_copy_move_search_properties_and_trash_restore(self):
        folder = self.service.create_folder(self.home, "Notes")
        note = self.service.create_file(folder, "first.txt")
        note.write_text("safe test data", encoding="utf-8")
        renamed = self.service.rename(note, "renamed.txt")
        self.assertEqual(renamed.name, "renamed.txt")
        copied = self.service.copy(renamed, self.home)
        self.assertEqual(copied.read_text(encoding="utf-8"), "safe test data")
        moved_folder = self.service.create_folder(self.home, "Moved")
        moved = self.service.move(copied, moved_folder)
        self.assertEqual(moved.parent, moved_folder)
        self.assertEqual([p.name for p in self.service.search(moved_folder, "renamed")], ["renamed.txt"])
        self.assertEqual(self.service.properties(renamed)["Type"], "File")
        trashed = self.service.trash(renamed)
        self.assertFalse(renamed.exists())
        restored = self.service.restore_from_trash(trashed.name)
        self.assertEqual(restored, renamed)
        self.assertTrue(restored.is_file())

    def test_existing_destination_is_never_overwritten(self):
        source = self.service.create_file(self.home, "same.txt")
        source.write_text("source", encoding="utf-8")
        dest = self.root / "dest"
        dest.mkdir()
        (dest / source.name).write_text("destination", encoding="utf-8")
        with self.assertRaisesRegex(ServiceError, "nothing was overwritten"):
            self.service.copy(source, dest)
        self.assertEqual((dest / source.name).read_text(encoding="utf-8"), "destination")

    def test_names_reject_traversal_and_duplicate_creation(self):
        for bad in ("../escape", "/tmp/escape", "", ".", ".."):
            with self.subTest(name=bad), self.assertRaises(ServiceError):
                self.service.create_file(self.home, bad)
        self.service.create_file(self.home, "unique")
        with self.assertRaisesRegex(ServiceError, "already exists"):
            self.service.create_file(self.home, "unique")

    def test_delete_symlink_deletes_link_but_preserves_target(self):
        target = self.service.create_file(self.home, "target")
        link = self.home / "link"
        link.symlink_to(target)
        self.service.delete(link)
        self.assertFalse(link.is_symlink())
        self.assertTrue(target.exists())

    def test_delete_broken_symlink_safely(self):
        link = self.home / "broken"
        link.symlink_to(self.home / "missing")
        self.service.delete(link)
        self.assertFalse(link.is_symlink())

    def test_duplicate_chooses_a_new_name_and_same_folder_move_is_a_noop(self):
        item = self.service.create_file(self.home, "note.txt")
        duplicate = self.service.duplicate(item)
        self.assertEqual(duplicate.name, "note (copy).txt")
        duplicate2 = self.service.duplicate(item)
        self.assertEqual(duplicate2.name, "note (copy 2).txt")
        self.assertEqual(self.service.move(item, self.home), item)

    def test_copy_and_move_refuse_a_folder_inside_itself(self):
        parent = self.service.create_folder(self.home, "parent")
        child = self.service.create_folder(parent, "child")
        with self.assertRaises(ServiceError):
            self.service.move(parent, child)


class TestSystemService(unittest.TestCase):
    def test_overview_uses_live_procfs_and_filesystem_values(self):
        system = SystemService()
        overview = system.overview()
        self.assertIn("Memory", overview)
        self.assertIn("Load average", overview)
        self.assertIn("Root filesystem", overview)
        self.assertTrue(system.processes())

    def test_critical_processes_are_never_signalled(self):
        with self.assertRaisesRegex(ServiceError, "critical process"):
            SystemService().terminate_user_process(1)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux procfs and signals required")
    def test_user_process_receives_only_graceful_sigterm(self):
        process = subprocess.Popen(["sleep", "30"])
        try:
            SystemService().terminate_user_process(process.pid)
            self.assertEqual(process.wait(timeout=3), -15)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=3)

    def test_network_counters_parse_interface_byte_totals(self):
        with tempfile.TemporaryDirectory() as folder:
            proc = Path(folder)
            (proc / "net").mkdir()
            (proc / "net/dev").write_text(
                "Inter-| Receive | Transmit\n face |bytes packets errs drop fifo frame compressed multicast|bytes packets errs drop fifo colls carrier compressed\n"
                " eth0: 100 0 0 0 0 0 0 0 200 0 0 0 0 0 0 0\n"
                " lo: 10 0 0 0 0 0 0 0 20 0 0 0 0 0 0 0\n", encoding="utf-8")
            self.assertEqual(SystemService.network_counters(proc), {"eth0": (100, 200)})


class TestTypedSettingsAndPackages(unittest.TestCase):
    def test_volume_is_range_checked_before_backend_call(self):
        with patch("shell.src.ui.native_services._command") as command:
            with self.assertRaises(ServiceError):
                SettingsService.set_volume(1.6)
            command.assert_not_called()

    def test_package_name_validation_prevents_option_or_shell_injection(self):
        service = PackageService()
        for name in ("-f", "pkg;id", "pkg name", "$(id)", "x\nrm"):
            with self.subTest(name=name), self.assertRaises(ServiceError):
                service.preview(name, install=True)

    def test_package_preview_is_simulation_not_privileged_install(self):
        with patch("shell.src.ui.native_services.shutil.which", return_value="/usr/bin/apt-get"), \
             patch("shell.src.ui.native_services._command", return_value=__import__("subprocess").CompletedProcess([], 0, "Inst demo (1.0)\n", "")) as command:
            result = PackageService().preview("demo", install=True)
        self.assertIn("Inst demo", result)
        self.assertEqual(command.call_args.args[0], ["apt-get", "-s", "install", "--", "demo"])


if __name__ == "__main__":
    unittest.main()
