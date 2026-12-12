from __future__ import annotations

import json
import os
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from shell.src.services.client import PKServiceClient, ServiceUnavailable
from shell.src.services.daemon import PKServiceServer, RequestError, _block_devices, _removable_partition, dispatch
from shell.src.services.session import ensure_broker, stop_broker
from shell.src.ui.native_services import ServiceError


class TestServiceDispatcher(unittest.TestCase):
    def test_health_reports_protocol_and_service_identity(self):
        result = dispatch("health.get", {})
        self.assertEqual(result["protocol_version"], 1)
        self.assertEqual(result["uid"], os.getuid())

    def test_unknown_method_and_extra_parameters_are_denied(self):
        with self.assertRaisesRegex(RequestError, "not available"):
            dispatch("system.run_command", {"argv": ["id"]})
        with self.assertRaisesRegex(RequestError, "parameters"):
            dispatch("health.get", {"debug": True})

    def test_network_parameter_type_is_strict_and_never_interpolates_commands(self):
        with self.assertRaisesRegex(RequestError, "boolean"):
            dispatch("network.set_wifi", {"enabled": "on; reboot"})

    def test_diagnostics_snapshot_reports_service_states(self):
        with patch("shell.src.services.daemon.shutil_which", return_value="/usr/bin/test-tool"), \
             patch("shell.src.services.daemon.run_backend",
                   return_value=subprocess.CompletedProcess(["systemctl"], 0, "active\n", "")):
            result = dispatch("diagnostics.snapshot", {})
        self.assertEqual(result["network_manager"]["state"], "active")
        self.assertEqual(result["udisks"]["state"], "active")
        self.assertEqual(result["polkit"]["state"], "active")
        self.assertEqual(result["service_uid"], os.getuid())

    def test_power_actions_are_allowlisted(self):
        with self.assertRaisesRegex(RequestError, "allowlist"):
            dispatch("power.action", {"action": "poweroff; id"})
        with self.assertRaisesRegex(RequestError, "parameters"):
            dispatch("power.action", {"action": "poweroff", "command": "id"})

    def test_account_enumeration_excludes_system_users_and_never_returns_authentication_fields(self):
        import pwd
        import grp
        entries = [
            pwd.struct_passwd(("root", "x", 0, 0, "root", "/root", "/bin/bash")),
            pwd.struct_passwd(("pkos", "x", 1000, 1000, "PK OS", "/home/pkos", "/bin/bash")),
            pwd.struct_passwd(("daemon", "x", 1, 1, "daemon", "/usr/sbin", "/usr/sbin/nologin")),
        ]
        with patch("shell.src.services.daemon.pwd.getpwall", return_value=entries), \
             patch("shell.src.services.daemon.grp.getgrall", return_value=[
                 grp.struct_group(("desktop", "x", 1000, ["pkos"]))
             ]):
            users = dispatch("user.enumerate", {})
        self.assertEqual([user["username"] for user in users], ["pkos"])
        self.assertIn("desktop", users[0]["groups"])
        self.assertFalse(any("password" in key or "hash" in key for key in users[0]))

    def test_session_enumeration_filters_other_uids_and_uses_fixed_loginctl_arguments(self):
        current_uid = os.getuid()
        output = f"2 {current_uid} current seat0 tty1\n3 {current_uid + 1} other seat0 tty2\nmalformed output\n"
        with patch("shell.src.services.daemon.shutil_which", return_value="/usr/bin/loginctl"), \
             patch("shell.src.services.daemon.run_backend",
                   return_value=subprocess.CompletedProcess([], 0, output, "")) as backend:
            result = dispatch("user.sessions", {})
        self.assertTrue(result["available"])
        self.assertEqual(result["sessions"], [{"session_id": "2", "uid": current_uid,
                                                "username": "current", "seat": "seat0", "tty": "tty1"}])
        backend.assert_called_once_with(["/usr/bin/loginctl", "list-sessions", "--no-legend", "--no-pager"], timeout=2.0)

    def test_removable_storage_requires_known_usb_partition_and_uuid(self):
        with self.assertRaisesRegex(RequestError, "UUID"):
            dispatch("storage.mount", {"uuid": "../../etc"})
        payload = json.dumps({"blockdevices": [{"uuid": "abcd-1234", "type": "part", "rm": False,
                                                "tran": "virtio", "mountpoints": []}]})
        with patch("shell.src.services.daemon.shutil_which", return_value="/usr/bin/lsblk"), \
             patch("shell.src.services.daemon.run_backend",
                   return_value=subprocess.CompletedProcess([], 0, payload, "")):
            with self.assertRaisesRegex(ServiceError, "removable USB"):
                dispatch("storage.mount", {"uuid": "abcd-1234"})

    def test_removable_storage_refuses_to_unmount_home(self):
        payload = json.dumps({"blockdevices": [{"uuid": "abcd-1234", "type": "part", "rm": True,
                                                "tran": "usb", "mountpoints": [str(Path.home())]}]})
        with patch("shell.src.services.daemon.shutil_which", return_value="/usr/bin/lsblk"), \
             patch("shell.src.services.daemon.run_backend",
                   return_value=subprocess.CompletedProcess([], 0, payload, "")) as backend:
            with self.assertRaisesRegex(ServiceError, "system filesystem"):
                dispatch("storage.unmount", {"uuid": "abcd-1234"})
        backend.assert_called_once()

    def test_usb_storage_can_be_identified_from_udev_when_lsblk_flags_are_missing(self):
        payload = json.dumps({"blockdevices": [{
            "name": "sda", "path": "/dev/sda", "type": "disk", "rm": False,
            "tran": None, "children": [{"name": "sda1", "path": "/dev/sda1", "type": "part",
                "rm": False, "tran": None, "uuid": "abcd-1234", "mountpoints": []}]
        }]})
        def command(argv, timeout=3.0):
            if argv[0] == "lsblk":
                return subprocess.CompletedProcess(argv, 0, payload, "")
            return subprocess.CompletedProcess(argv, 0,
                "ID_USB_DRIVER=usb-storage\nID_USB_TYPE=disk\n", "")
        def which(name):
            return "/usr/bin/lsblk" if name == "lsblk" else "/usr/bin/udevadm" if name == "udevadm" else None
        with patch("shell.src.services.daemon.shutil_which", side_effect=which), \
             patch("shell.src.services.daemon.run_backend", side_effect=command):
            rows, error = _block_devices()
            partition = _removable_partition("abcd-1234")
        self.assertIsNone(error)
        self.assertTrue(rows[0]["usb"])
        self.assertTrue(rows[1]["removable"])
        self.assertEqual(partition["path"], "/dev/sda1")


class TestServiceSocket(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.socket_path = Path(self.temp.name) / "services.sock"
        self.server = PKServiceServer(self.socket_path)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.client = PKServiceClient(self.socket_path, timeout=0.5)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=1)
        self.temp.cleanup()

    def test_client_round_trip_and_socket_is_private(self):
        self.assertEqual(self.client.call("health.get")["uid"], os.getuid())
        self.assertEqual(self.socket_path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(Path(self.temp.name).stat().st_mode & 0o777, 0o700)

    def test_session_starts_and_reaps_only_its_owned_broker_process(self):
        root = Path(self.temp.name)
        calls = {"count": 0}
        def service_call(_client, method, params=None):
            calls["count"] += 1
            if calls["count"] == 1:
                raise ServiceUnavailable("not running")
            self.assertEqual(method, "health.get")
            return {"status": "ready"}
        process = type("Process", (), {"poll": lambda self: None,
                                         "terminate": lambda self: setattr(self, "terminated", True),
                                         "wait": lambda self, timeout: 0})()
        with patch("shell.src.services.session.Path.home", return_value=root), \
             patch.dict(os.environ, {"XDG_RUNTIME_DIR": str(root / "runtime")}), \
             patch("shell.src.services.session.PKServiceClient.call", service_call), \
             patch("shell.src.services.session.subprocess.Popen", return_value=process) as popen:
            started = ensure_broker(timeout=0.5)
            self.assertIs(started, process)
            args = popen.call_args
            self.assertIn("shell.src.services.daemon", args.args[0])
            self.assertEqual(args.kwargs["env"]["PK_OS_SERVICE_SOCKET"],
                             str(root / "runtime/pk-os/services.sock"))
            stop_broker(started)
        self.assertTrue(process.terminated)

    def test_malformed_envelope_is_returned_as_typed_error(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.connect(str(self.socket_path))
            connection.sendall(b'{"version":1,"id":"x"}\n')
            response = json.loads(connection.makefile("rb").readline())
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"]["code"], "invalid_request")

    def test_nonmatching_peer_uid_is_denied(self):
        with patch("shell.src.services.daemon._peer_uid", return_value=os.getuid() + 1):
            with self.assertRaisesRegex(ServiceUnavailable, "not authorized"):
                self.client.call("health.get")

    def test_service_timeout_is_reported_to_caller(self):
        def slow(_method, _params):
            time.sleep(0.2)
            return {"status": "late"}
        with patch("shell.src.services.daemon.dispatch", side_effect=slow):
            short_client = PKServiceClient(self.socket_path, timeout=0.03)
            with self.assertRaisesRegex(ServiceUnavailable, "timed out"):
                short_client.call("health.get")

    def test_internal_failure_redacts_backend_exception_text_from_response_and_logs(self):
        with self.assertLogs("pk-os-services", level="ERROR") as captured, \
             patch("shell.src.services.daemon.dispatch", side_effect=RuntimeError("secret-token-must-not-leak")):
            with self.assertRaisesRegex(ServiceUnavailable, "operation failed"):
                self.client.call("health.get")
        self.assertNotIn("secret-token-must-not-leak", "\n".join(captured.output))


if __name__ == "__main__":
    unittest.main()
