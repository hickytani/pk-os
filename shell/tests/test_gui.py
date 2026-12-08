"""
Unit tests for PK-OS graphical shell UI, metrics collector, CSS styling,
and intelligence client IPC boundary.
"""

import unittest
import json
from pathlib import Path
import sys

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from shell.src.ui.gui import (  # noqa: E402
    SystemMetricsCollector,
    PKIntelligenceClient,
    generate_shell_css,
    query_with_user_approval,
    detect_audio_backend,
    HeadlessShellSurface,
    build_preview_url,
    check_endpoint_reachability,
    desktop_session_label,
    desktop_app_available,
    application_launch_feedback,
)


class TestSystemMetrics(unittest.TestCase):
    def setUp(self):
        self.collector = SystemMetricsCollector()

    def test_memory_metrics_structure(self):
        mem = self.collector.get_memory_metrics()
        self.assertIn("available", mem)
        self.assertIn("total_mb", mem)
        self.assertIn("used_mb", mem)
        self.assertIn("percent", mem)
        self.assertIn("label", mem)
        self.assertIsInstance(mem["percent"], float)
        self.assertIsInstance(mem["label"], str)

    def test_load_metrics_structure(self):
        load = self.collector.get_load_metrics()
        self.assertIn("available", load)
        self.assertIn("label", load)
        self.assertIsInstance(load["label"], str)

    def test_uptime_metrics_structure(self):
        up = self.collector.get_uptime_metrics()
        self.assertIn("available", up)
        self.assertIn("label", up)
        self.assertIsInstance(up["label"], str)

    def test_battery_metrics_structure(self):
        bat = self.collector.get_battery_metrics()
        self.assertIn("available", bat)
        self.assertIn("label", bat)
        self.assertIsInstance(bat["label"], str)


class TestDesignTokensCSS(unittest.TestCase):
    def test_css_contains_design_tokens(self):
        css = generate_shell_css(reduced_motion=False)
        token_path = _REPO_ROOT / "shell" / "src" / "tokens" / "tokens.json"
        tokens = json.loads(token_path.read_text(encoding="utf-8"))
        for token in tokens["color"].values():
            self.assertIn(token, css)
        self.assertIn("transition: all", css)
        self.assertIn(".pk-display-title", css)
        self.assertIn(".pk-app-btn:disabled", css)
        self.assertIn("background-image: none;", css)
        self.assertIn("button.pk-app-btn label", css)
        self.assertIn("textview.pk-console-view text", css)
        self.assertIn("background-image: none;", css)

    def test_css_reduced_motion(self):
        css_reduced = generate_shell_css(reduced_motion=True)
        self.assertIn("transition: all 0ms", css_reduced)

    def test_shared_design_tokens_are_read_at_runtime(self):
        css = generate_shell_css()
        self.assertIn("font-size: 32px", css)


class TestSessionAwareApplications(unittest.TestCase):
    def test_cage_label_and_application_buttons_are_truthful(self):
        self.assertEqual(desktop_session_label("cage"), "Cage single-window session")
        self.assertFalse(desktop_app_available("cage", "terminal"))

    def test_sway_exposes_only_the_verified_terminal(self):
        self.assertEqual(desktop_session_label("sway"), "Sway multi-window session")
        self.assertTrue(desktop_app_available("sway", "terminal"))
        for app in ("files", "browser", "editor"):
            self.assertFalse(desktop_app_available("sway", app))

    def test_sway_dispatch_is_not_presented_as_a_started_window(self):
        title, message, succeeded = application_launch_feedback(
            "terminal", {"ok": True, "text": "Launch request for 'terminal' was accepted by the Sway session."}
        )
        self.assertEqual(title, "Launch request sent")
        self.assertIn("accepted by the Sway session", message)
        self.assertTrue(succeeded)

    def test_launch_guard_suppresses_duplicates_but_allows_later_intentional_launches(self):
        from shell.src.ui.application_lifecycle import LaunchGuard
        guard = LaunchGuard(duplicate_window_seconds=0.25)
        self.assertTrue(guard.accept("terminal", now=10.0))
        self.assertFalse(guard.accept("terminal", now=10.10))
        self.assertTrue(guard.accept("terminal", now=10.30))

    def test_missing_sway_session_is_presented_as_an_error(self):
        title, message, succeeded = application_launch_feedback(
            "terminal", {"ok": False, "detail": "no active Sway session was found"}
        )
        self.assertEqual(title, "Application unavailable")
        self.assertIn("Could not launch terminal", message)
        self.assertFalse(succeeded)


class TestIntelligenceClient(unittest.TestCase):
    def test_client_handles_offline_daemon(self):
        client = PKIntelligenceClient(socket_path="/nonexistent/path/control.sock")
        self.assertFalse(client.is_daemon_online())
        res = client.query("test query")
        self.assertFalse(res["ok"])
        self.assertIn("offline", res["error"].lower())

    def test_client_ping_detection(self):
        """Verify client correctly returns False when connection cannot be established."""
        client = PKIntelligenceClient(socket_path="/tmp/test_nonexistent_pk_sock")
        self.assertFalse(client.is_daemon_online(timeout_sec=0.05))

    def test_gated_request_retries_only_after_explicit_approval(self):
        class Client:
            def __init__(self):
                self.calls = []

            def query(self, text, user_approved=False):
                self.calls.append((text, user_approved))
                if not user_approved:
                    return {"ok": False, "error": "approval_required", "detail": "Set brightness"}
                return {"ok": False, "error": "backend_unavailable"}

        client = Client()
        prompts = []
        result = query_with_user_approval(
            client,
            "set brightness to 50",
            lambda query, detail: prompts.append((query, detail)) or True,
        )
        self.assertEqual(prompts, [("set brightness to 50", "Set brightness")])
        self.assertEqual(client.calls, [("set brightness to 50", False), ("set brightness to 50", True)])
        self.assertEqual(result["error"], "backend_unavailable")

    def test_cancelling_gated_request_never_retries_or_executes(self):
        class Client:
            def __init__(self):
                self.calls = []

            def query(self, text, user_approved=False):
                self.calls.append((text, user_approved))
                return {"ok": False, "error": "approval_required"}

        client = Client()
        result = query_with_user_approval(client, "set brightness to 50", lambda *_: False)
        self.assertEqual(client.calls, [("set brightness to 50", False)])
        self.assertEqual(result["error"], "approval_cancelled")


class TestAudioBackendProbe(unittest.TestCase):
    def test_installed_wpctl_without_sink_is_reported_unavailable(self):
        class Result:
            returncode = 1
            stdout = ""
            stderr = "No default node"

        backend, status = detect_audio_backend(
            which=lambda name: "/usr/bin/wpctl" if name == "wpctl" else None,
            run=lambda *args, **kwargs: Result(),
        )
        self.assertIsNone(backend)
        self.assertIn("no verified default audio", status)

    def test_live_default_sink_is_reported_available(self):
        class Result:
            returncode = 0
            stdout = "id 42, type PipeWire:Interface:Node"
            stderr = ""

        backend, status = detect_audio_backend(
            which=lambda name: "/usr/bin/wpctl" if name == "wpctl" else None,
            run=lambda *args, **kwargs: Result(),
        )
        self.assertEqual(backend, "/usr/bin/wpctl")
        self.assertIn("write access unverified", status)


class TestHeadlessShellSurface(unittest.TestCase):
    def test_headless_surface_lifecycle(self):
        surface = HeadlessShellSurface()
        self.assertEqual(surface.state, "INIT")
        surface.tick()
        self.assertEqual(surface.state, "ACTIVE")
        self.assertIsNotNone(surface.last_mem)
        self.assertIsNotNone(surface.last_load)
        self.assertIsNotNone(surface.last_uptime)

    def test_workspace_switching(self):
        surface = HeadlessShellSurface()
        self.assertEqual(surface.active_workspace, 0)
        surface.switch_workspace(1)
        self.assertEqual(surface.active_workspace, 1)
        surface.switch_workspace(2)
        self.assertEqual(surface.active_workspace, 2)
        with self.assertRaises(ValueError):
            surface.switch_workspace(3)

    def test_app_launch_interaction(self):
        surface = HeadlessShellSurface()
        surface.launch_app("terminal")
        self.assertIn("terminal", surface.launched_apps)
        self.assertEqual(surface.window_manager.window_count, 0)
        self.assertEqual(surface.history[-1]["action"], "launch_app")
        self.assertEqual(surface.history[-1]["app_id"], "terminal")

    def test_hud_query_interaction(self):
        surface = HeadlessShellSurface()
        surface.send_hud_query("get system status")
        self.assertEqual(surface.history[-1]["action"], "hud_query")
        self.assertEqual(surface.history[-1]["query"], "get system status")

    def test_brightness_setting_adjustment(self):
        surface = HeadlessShellSurface()
        surface.set_brightness(50)
        self.assertEqual(surface.brightness, 50)
        surface.set_brightness(5)   # clamped to 10
        self.assertEqual(surface.brightness, 10)
        surface.set_brightness(120) # clamped to 100
        self.assertEqual(surface.brightness, 100)

    def test_reduced_motion_toggle(self):
        surface = HeadlessShellSurface()
        self.assertFalse(surface.reduced_motion)
        surface.toggle_reduced_motion(True)
        self.assertTrue(surface.reduced_motion)
        surface.toggle_reduced_motion(False)
        self.assertFalse(surface.reduced_motion)

    def test_volume_setting_adjustment(self):
        surface = HeadlessShellSurface()
        self.assertEqual(surface.volume, 75)
        surface.set_volume(40)
        self.assertEqual(surface.volume, 40)
        surface.set_volume(-5)
        self.assertEqual(surface.volume, 0)
        surface.set_volume(150)
        self.assertEqual(surface.volume, 100)

    def test_wake_word_toggle(self):
        surface = HeadlessShellSurface()
        self.assertTrue(surface.wake_word_enabled)
        surface.toggle_wake_word(False)
        self.assertFalse(surface.wake_word_enabled)
        surface.toggle_wake_word(True)
        self.assertTrue(surface.wake_word_enabled)

    def test_notifications_integration(self):
        surface = HeadlessShellSurface()
        self.assertIsNotNone(surface.notifications)
        n = surface.post_notification("Test Alert", "Test content")
        self.assertIsNotNone(n)
        self.assertEqual(n.title, "Test Alert")
        self.assertEqual(len(surface.notifications.active_notifications), 1)

    def test_window_manager_integration(self):
        surface = HeadlessShellSurface()
        self.assertIsNotNone(surface.window_manager)
        surface.launch_app("files")
        self.assertEqual(surface.window_manager.window_count, 1)
        entries = surface.window_manager.get_taskbar_windows()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["app_id"], "files")

    def test_request_shutdown(self):
        surface = HeadlessShellSurface()
        res = surface.request_shutdown()
        self.assertTrue(res["success"])
        self.assertEqual(res["target"], "poweroff")
        self.assertEqual(surface.state, "SHUTDOWN")
        self.assertEqual(surface.history[-1]["action"], "shutdown")

    def test_request_reboot(self):
        surface = HeadlessShellSurface()
        res = surface.request_reboot()
        self.assertTrue(res["success"])
        self.assertEqual(res["target"], "reboot")
        self.assertEqual(surface.state, "REBOOT")
        self.assertEqual(surface.history[-1]["action"], "reboot")


class TestPreviewEndpointVerification(unittest.TestCase):
    def test_build_preview_url_defaults(self):
        url = build_preview_url()
        self.assertEqual(url, "http://127.0.0.1:6080/vnc.html?autoconnect=true&resize=scale")

    def test_build_preview_url_custom(self):
        url = build_preview_url(host="localhost", port=5900, autoconnect=False, resize="")
        self.assertEqual(url, "http://localhost:5900/vnc.html")

    def test_endpoint_reachability_offline(self):
        # A closed/nonexistent port should return False
        self.assertFalse(check_endpoint_reachability("127.0.0.1", 54321, timeout_sec=0.05))

    def test_endpoint_reachability_online(self):
        import socket
        import threading

        # Start a temporary local listener
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]

        def accept():
            try:
                conn, _ = srv.accept()
                conn.close()
            except OSError:
                pass

        t = threading.Thread(target=accept, daemon=True)
        t.start()

        try:
            self.assertTrue(check_endpoint_reachability("127.0.0.1", port, timeout_sec=0.5))
        finally:
            srv.close()


if __name__ == "__main__":
    unittest.main()
