"""Regression checks for ownership and exposure of the interactive QEMU runner."""

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
RUNNER = (ROOT / "scripts" / "run-qemu.sh").read_text(encoding="utf-8")


class TestQemuRunnerLifecycle(unittest.TestCase):
    def test_exit_trap_stops_only_tracked_qemu_and_preview_children(self):
        self.assertIn('QEMU_PID=""', RUNNER)
        self.assertIn('trap cleanup EXIT', RUNNER)
        self.assertIn('kill -TERM "${QEMU_PID}"', RUNNER)
        self.assertIn('wait "${QEMU_PID}"', RUNNER)
        self.assertIn('kill "${NOVNC_PID}"', RUNNER)
        self.assertIn('wait "${NOVNC_PID}"', RUNNER)

    def test_preview_services_bind_loopback_and_report_limited_health_checks(self):
        self.assertIn('"-vnc" "127.0.0.1:99"', RUNNER)
        self.assertIn('websockify --web /usr/share/novnc 127.0.0.1:6080 127.0.0.1:5999', RUNNER)
        self.assertIn("TCP reachable; input not yet verified", RUNNER)
        self.assertIn("HTTP reachable; browser input not yet verified", RUNNER)

    def test_qmp_mode_tracks_qemu_and_verifies_both_control_protocols(self):
        self.assertIn('qemu-system-x86_64 "${QEMU_ARGS[@]}" "${SERIAL_ARGS[@]}" &', RUNNER)
        self.assertIn('QEMU_PID=$!', RUNNER)
        self.assertIn('"${CONTROL_PROBE}" --qmp "${QMP_SOCKET}" --hmp "${MONITOR_SOCK}" --pid "${QEMU_PID}"', RUNNER)
        self.assertIn('wait "${QEMU_PID}"', RUNNER)

    def test_runner_refuses_to_reuse_existing_control_socket_paths(self):
        self.assertIn("refusing stale or shared path", RUNNER)
        self.assertIn('[ -S "${MONITOR_SOCK}" ]', RUNNER)
        self.assertIn('[ -S "${QMP_SOCKET}" ]', RUNNER)

    def test_runner_removes_only_its_created_control_socket_nodes(self):
        self.assertIn('QEMU_STARTED=false', RUNNER)
        self.assertIn('QEMU_STARTED=true', RUNNER)
        self.assertIn('if [ "${QEMU_STARTED}" = true ]; then', RUNNER)
        self.assertIn('if [ -n "${MONITOR_SOCK:-}" ] && [ -S "${MONITOR_SOCK}" ]; then', RUNNER)
        self.assertIn('if [ -n "${QMP_SOCKET:-}" ] && [ -S "${QMP_SOCKET}" ]; then', RUNNER)

    def test_runner_can_keep_qmp_keyboard_without_installing_absolute_tablet(self):
        self.assertIn('QMP_KEYBOARD_ONLY=false', RUNNER)
        self.assertIn('--qmp-keyboard-only)', RUNNER)
        self.assertIn('if [ "${QMP_KEYBOARD_ONLY}" = false ]; then', RUNNER)
        self.assertIn('"-device" "usb-tablet,id=pkos-acceptance-tablet"', RUNNER)

    def test_runner_uses_disposable_user_network_not_host_bridging(self):
        self.assertIn('"-nic" "user,model=virtio-net-pci"', RUNNER)
        self.assertNotIn('"-netdev" "bridge', RUNNER)

    def test_disposable_usb_image_is_limited_to_verification_artifacts_and_one_gib(self):
        self.assertIn("PKOS_DISPOSABLE_USB_IMAGE", RUNNER)
        self.assertIn('build/output/verification-*', RUNNER)
        self.assertIn('"-device" "usb-storage,drive=pkos-disposable-usb"', RUNNER)
        self.assertIn('"${USB_TEST_SIZE}" -gt 1073741824', RUNNER)


if __name__ == "__main__":
    unittest.main()
