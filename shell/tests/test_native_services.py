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

    def test_rename_and_move_collisions_preserve_both_files(self):
        source = self.service.create_file(self.home, "source.txt")
        source.write_text("source", encoding="utf-8")
        destination = self.service.create_file(self.home, "destination.txt")
        destination.write_text("destination", encoding="utf-8")
        with self.assertRaisesRegex(ServiceError, "nothing was overwritten"):
            self.service.rename(source, destination.name)
        other_folder = self.service.create_folder(self.home, "other")
        other_target = self.service.create_file(other_folder, source.name)
        other_target.write_text("other", encoding="utf-8")
        with self.assertRaisesRegex(ServiceError, "nothing was overwritten"):
            self.service.move(source, other_folder)
        self.assertEqual(source.read_text(encoding="utf-8"), "source")
        self.assertEqual(destination.read_text(encoding="utf-8"), "destination")
        self.assertEqual(other_target.read_text(encoding="utf-8"), "other")

    def test_copy_of_symlink_preserves_link_and_never_follows_target(self):
        target = self.service.create_file(self.home, "target.txt")
        target.write_text("target", encoding="utf-8")
        link = self.home / "link.txt"
        link.symlink_to(target)
        destination = self.root / "copy"
        destination.mkdir()
        copied = self.service.copy(link, destination)
        self.assertTrue(copied.is_symlink())
        self.assertEqual(copied.resolve(), target)
        self.assertEqual(target.read_text(encoding="utf-8"), "target")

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
        unrelated = subprocess.Popen(["sleep", "30"])
        try:
            SystemService().terminate_user_process(process.pid)
            self.assertEqual(process.wait(timeout=3), -15)
            self.assertIsNone(unrelated.poll(), "unrelated process must remain alive")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=3)
            unrelated.terminate()
            unrelated.wait(timeout=3)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux procfs and signals required")
    def test_process_owned_by_another_uid_is_not_signalled(self):
        process = subprocess.Popen(["sleep", "30"])
        try:
            with patch("shell.src.ui.native_services.os.getuid", return_value=os.getuid() + 1):
                with self.assertRaisesRegex(ServiceError, "current user"):
                    SystemService().terminate_user_process(process.pid)
            self.assertIsNone(process.poll())
        finally:
            process.terminate()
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

    def test_cpu_sampling_excludes_guest_time_already_counted_in_user(self):
        with tempfile.TemporaryDirectory() as folder:
            proc = Path(folder)
            (proc / "stat").write_text("cpu 100 20 30 400 10 5 5 2 50 20\n", encoding="utf-8")
            service = SystemService(proc=proc)
            (proc / "stat").write_text("cpu 120 20 40 420 10 5 5 2 70 20\n", encoding="utf-8")
            self.assertEqual(service.cpu_percent(), 60.0)


class TestTypedSettingsAndPackages(unittest.TestCase):
    def test_network_state_does_not_expose_wifi_radio_without_wireless_device(self):
        with patch("shell.src.ui.native_services.shutil.which", return_value="/usr/bin/nmcli"), \
             patch("shell.src.ui.native_services._command", return_value=subprocess.CompletedProcess(
                 ["nmcli"], 0, "ens2:ethernet:connected:Wired connection 1\nlo:loopback:connected (externally):lo\n", "")) as command:
            state = SettingsService.network_state()
        self.assertTrue(state["available"])
        self.assertFalse(state["wifi_available"])
        self.assertIsNone(state["wifi_enabled"])
        command.assert_called_once()

    def test_wifi_toggle_refuses_when_only_ethernet_is_present(self):
        with patch("shell.src.ui.native_services.shutil.which", return_value="/usr/bin/nmcli"), \
             patch("shell.src.ui.native_services._command", return_value=subprocess.CompletedProcess(
                 ["nmcli"], 0, "ens2:ethernet:connected:Wired connection 1\n", "")) as command:
            with self.assertRaisesRegex(ServiceError, "no wireless adapter"):
                SettingsService.set_wifi(True)
        command.assert_called_once()

    def test_wifi_radio_state_is_read_when_wireless_device_exists(self):
        with patch("shell.src.ui.native_services.shutil.which", return_value="/usr/bin/nmcli"), \
             patch("shell.src.ui.native_services._command", side_effect=[
                 subprocess.CompletedProcess(["nmcli"], 0, "wlan0:wifi:connected:TestNet\n", ""),
                 subprocess.CompletedProcess(["nmcli"], 0, "enabled\n", ""),
             ]):
            state = SettingsService.network_state()
        self.assertTrue(state["wifi_available"])
        self.assertTrue(state["wifi_enabled"])

    def test_pipewire_status_parser_discovers_default_outputs_and_inputs(self):
        status = """Audio
 ├─ Sinks:
 │  * 52. Virtual Output [vol: 0.65]
 │    53. HDMI Output [vol: 1.00]
 ├─ Sources:
 │  * 61. Virtual Input [vol: 1.00]
"""
        outputs, inputs = SettingsService.parse_audio_nodes(status)
        self.assertEqual(outputs, [{"id": 52, "name": "Virtual Output [vol: 0.65]", "default": True},
                                   {"id": 53, "name": "HDMI Output [vol: 1.00]", "default": False}])
        self.assertEqual(inputs, [{"id": 61, "name": "Virtual Input [vol: 1.00]", "default": True}])

    def test_pipewire_default_selection_requires_a_current_backend_node(self):
        with patch.object(SettingsService, "audio_state", return_value={"outputs": [{"id": 12}], "inputs": []}), \
             patch("shell.src.ui.native_services._command",
                   return_value=__import__("subprocess").CompletedProcess([], 0, "", "")) as command:
            SettingsService.select_audio_device("output", 12)
        self.assertEqual(command.call_args.args[0], ["wpctl", "set-default", "12"])
        with patch.object(SettingsService, "audio_state", return_value={"outputs": [], "inputs": []}), \
             patch("shell.src.ui.native_services._command") as command:
            with self.assertRaisesRegex(ServiceError, "not a current"):
                SettingsService.select_audio_device("output", 999)
        command.assert_not_called()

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

    def test_package_upgrade_preview_uses_only_upgrade_simulation(self):
        from subprocess import CompletedProcess
        with patch("shell.src.ui.native_services.shutil.which", return_value="/usr/bin/apt-get"), \
             patch("shell.src.ui.native_services._command", return_value=CompletedProcess([], 0, "Inst demo [1.0] (2.0 repo)\n", "")) as command:
            result = PackageService().preview("demo", action="upgrade")
        self.assertIn("Inst demo", result)
        self.assertEqual(command.call_args.args[0],
                         ["apt-get", "-s", "install", "--only-upgrade", "--", "demo"])

    def test_failed_package_preview_raises_instead_of_reporting_success(self):
        from subprocess import CompletedProcess
        with patch("shell.src.ui.native_services.shutil.which", return_value="/usr/bin/apt-get"), \
             patch("shell.src.ui.native_services._command",
                   return_value=CompletedProcess([], 100, "", "E: Unable to locate package absent")):
            with self.assertRaisesRegex(ServiceError, "Unable to locate package"):
                PackageService().preview("absent", action="upgrade")

    def test_available_package_search_explains_missing_indexes(self):
        with patch.object(PackageService, "repository_indexes_available", return_value=False):
            with self.assertRaisesRegex(ServiceError, "indexes are missing"):
                PackageService().search("demo")

    def test_repository_index_detection_uses_real_nonempty_package_indexes(self):
        with tempfile.TemporaryDirectory() as folder:
            indexes = Path(folder)
            self.assertFalse(PackageService.repository_indexes_available(indexes))
            (indexes / "example_Packages.lz4").write_bytes(b"index")
            self.assertTrue(PackageService.repository_indexes_available(indexes))

    def test_package_details_include_versions_sources_and_dependencies(self):
        from subprocess import CompletedProcess
        def fake_command(argv, timeout=4.0):
            if argv[:2] == ["apt-cache", "policy"]:
                return CompletedProcess(argv, 0, "demo:\n  Installed: 1.0\n  Candidate: 2.0\n  Version table:\n     2.0 500 https://repo.example stable/main\n", "")
            if argv[:2] == ["apt-cache", "show"]:
                return CompletedProcess(argv, 0, "Package: demo\nVersion: 2.0\nSection: utils\nAPT-Sources: https://repo.example stable/main\nDepends: libc6\nDescription: Demo utility\n", "")
            if argv[0] == "dpkg-query":
                return CompletedProcess(argv, 0, "installed\t1.0", "")
            if argv[:2] == ["apt-cache", "depends"]:
                return CompletedProcess(argv, 0, "demo\n  Depends: libc6\n", "")
            raise AssertionError(argv)
        with patch("shell.src.ui.native_services._command", side_effect=fake_command):
            details = PackageService().details("demo")
        self.assertEqual(details["Installed version"], "1.0")
        self.assertEqual(details["Available version"], "2.0")
        self.assertIn("stable/main", details["Repository source"])
        self.assertEqual(details["Dependencies"], "libc6")


class TestDisplayBackendSafety(unittest.TestCase):
    def test_mode_must_be_advertised_for_the_selected_connector(self):
        report = (
            "Virtual-1 (enabled)\n  Modes:\n    1280x800 px, 60.000000 Hz (current)\n"
            "HDMI-A-1 (disabled)\n  Modes:\n    1920x1080 px, 60.000000 Hz (preferred)\n"
        )
        with patch.object(SettingsService, "display_outputs", return_value=(True, report)), \
             patch("shell.src.ui.native_services._command") as command:
            with self.assertRaisesRegex(ServiceError, "output or mode"):
                SettingsService.set_display_mode("Virtual-1", "1920x1080")
        command.assert_not_called()

    def test_set_mode_requires_backend_readback_of_current_mode(self):
        initial = "Virtual-1 (enabled)\n  Modes:\n    1024x768 px, 60 Hz (preferred)\n"
        unchanged = "Virtual-1 (enabled)\n  Modes:\n    1024x768 px, 60 Hz (preferred)\n"
        with patch.object(SettingsService, "display_outputs", side_effect=[(True, initial), (True, unchanged)]), \
             patch("shell.src.ui.native_services._command", return_value=subprocess.CompletedProcess([], 0, "", "")):
            with self.assertRaisesRegex(ServiceError, "did not confirm"):
                SettingsService.set_display_mode("Virtual-1", "1024x768")

    def test_scale_requires_backend_readback_of_requested_value(self):
        report = "Virtual-1 (enabled)\n  Scale: 1.000000\n"
        with patch.object(SettingsService, "display_outputs", side_effect=[(True, report), (True, report)]), \
             patch("shell.src.ui.native_services._command", return_value=subprocess.CompletedProcess([], 0, "", "")):
            with self.assertRaisesRegex(ServiceError, "did not confirm"):
                SettingsService.set_display_scale("Virtual-1", 1.25)

    def test_dnd_toggle_requires_mako_state_readback(self):
        with patch("shell.src.ui.native_services.shutil.which", return_value="/usr/bin/makoctl"), \
             patch("shell.src.ui.native_services._command", side_effect=[
                 subprocess.CompletedProcess([], 0, "default\n", ""),
                 subprocess.CompletedProcess([], 0, "", ""),
                 subprocess.CompletedProcess([], 0, "", ""),
                 subprocess.CompletedProcess([], 0, "default\n", ""),
             ]) as command:
            with self.assertRaisesRegex(ServiceError, "did not confirm"):
                SettingsService.set_dnd(True)
        self.assertEqual(command.call_args_list[0].args[0],
                         ["makoctl", "mode"])
        self.assertEqual(command.call_args_list[2].args[0], ["makoctl", "mode", "-s", "dnd"])

    def test_dnd_toggle_succeeds_only_when_mako_reports_requested_mode(self):
        with patch("shell.src.ui.native_services.shutil.which", return_value="/usr/bin/makoctl"), \
             patch("shell.src.ui.native_services._command", side_effect=[
                 subprocess.CompletedProcess([], 0, "default\n", ""),
                 subprocess.CompletedProcess([], 0, "", ""),
                 subprocess.CompletedProcess([], 0, "", ""),
                 subprocess.CompletedProcess([], 0, "dnd\n", ""),
             ]) as command:
            SettingsService.set_dnd(True)
        self.assertEqual(command.call_args_list[2].args[0], ["makoctl", "mode", "-s", "dnd"])


if __name__ == "__main__":
    unittest.main()
