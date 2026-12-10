import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.acceptance.guest_lifecycle import force_stop_owned_group, wait_for_guest


class TestGuestLifecycle(unittest.TestCase):
    def test_guest_readiness_requires_sway_dock_and_qmp(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "serial.log"
            log.write_text(
                "Found config * for output Virtual-1\n"
                "pk-desktop-surf: mapped mode='dock' title='PK Dock'\n",
                encoding="utf-8",
            )
            with patch("scripts.acceptance.guest_lifecycle.probe_qmp",
                       return_value={"state": "QMP_READY"}) as probe:
                result = wait_for_guest(log, Path(folder) / "qmp.sock", time.monotonic() + 1)
        self.assertTrue(result["sway_ready"])
        self.assertTrue(result["dock_ready"])
        self.assertEqual(result["qmp"]["state"], "QMP_READY")
        probe.assert_called_once()

    def test_guest_readiness_times_out_without_session_markers(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "serial.log"
            log.write_text("kernel booted\n", encoding="utf-8")
            with patch("scripts.acceptance.guest_lifecycle.probe_qmp",
                       return_value={"state": "QMP_READY"}):
                with self.assertRaisesRegex(TimeoutError, "readiness deadline expired"):
                    wait_for_guest(log, Path(folder) / "qmp.sock", time.monotonic() - 0.1)

    def test_guest_readiness_uses_runner_handshake_if_live_qmp_probe_is_transiently_missing(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            serial = root / "serial.log"
            runner = root / "runner.log"
            serial.write_text(
                "Found config * for output Virtual-1\n"
                "pk-desktop-surf: mapped mode='dock' title='PK Dock'\n",
                encoding="utf-8",
            )
            runner.write_text("QMP/HMP control plane ready.\n", encoding="utf-8")
            with patch("scripts.acceptance.guest_lifecycle.probe_qmp",
                       side_effect=RuntimeError("QMP socket path absent")):
                result = wait_for_guest(serial, root / "qmp.sock",
                                        time.monotonic() + 1, runner)
        self.assertEqual(result["qmp"]["source"], "runner startup handshake")
        self.assertIn("live probe failed", result["qmp_evidence"])

    def test_fallback_kills_only_isolated_runner_process_group(self):
        runner = Mock()
        runner.pid = 1234
        runner.wait.return_value = -9
        with patch("scripts.acceptance.guest_lifecycle.os.killpg") as killpg:
            status = force_stop_owned_group(runner)
        killpg.assert_called_once_with(1234, 9)
        runner.wait.assert_called_once_with(timeout=3)
        self.assertEqual(status, -9)


if __name__ == "__main__":
    unittest.main()
