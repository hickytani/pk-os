"""Structural and, when installed, native syntax checks for opt-in Sway."""

import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest.mock import patch
from scripts.assemble_phase2e_disk import configure_session_links, session_unit_name

ROOT = Path(__file__).resolve().parents[2]
SWAY_CONFIG = ROOT / "shell" / "src" / "compositor" / "sway" / "config"
SWAY_UNIT = ROOT / "shell" / "src" / "compositor" / "pk-sway-session.service"
PANEL_SPEC = importlib.util.spec_from_loader(
    "pk_panel_status",
    SourceFileLoader("pk_panel_status", str(ROOT / "shell" / "apps" / "pk-panel-status")),
)
PANEL_STATUS = importlib.util.module_from_spec(PANEL_SPEC)
PANEL_SPEC.loader.exec_module(PANEL_STATUS)


class TestSwaySessionPackaging(unittest.TestCase):
    def test_panel_exposes_live_system_state_and_surface_controls(self):
        unavailable = type("Client", (), {
            "__init__": lambda self, **_kwargs: None,
            "network_state": lambda self: {"available": False, "message": "unavailable"},
            "audio_state": lambda self: {"available": False, "message": "unavailable"},
            "dnd_state": lambda self: None,
        })
        with patch.object(PANEL_STATUS, "PKServiceClient", unavailable):
            blocks = PANEL_STATUS.system_blocks(now=0)
        names = [block["name"] for block in blocks]
        self.assertEqual(names, ["launcher", "network", "audio", "microphone", "power", "notifications", "quick", "assistant", "calendar"])
        self.assertIn("unavailable", blocks[1]["full_text"])
        self.assertIn("unavailable", blocks[2]["full_text"])
        self.assertIn("!", blocks[5]["full_text"])
        self.assertTrue(any(token in blocks[4]["full_text"] for token in ("AC power", "Battery")))

    def test_panel_microphone_status_tracks_backend_mute_state(self):
        class Client:
            def __init__(self, **_kwargs): pass
            def network_state(self): return {"available": True, "devices": "wlan0 connected"}
            def audio_state(self):
                return {"available": True, "volume": "Volume: 0.77", "microphone_muted": True,
                        "microphone_available": True}
            def dnd_state(self): return False
        with patch.object(PANEL_STATUS, "PKServiceClient", Client):
            blocks = PANEL_STATUS.system_blocks(now=0)
        self.assertIn("Microphone muted", blocks[3]["full_text"])

    def test_controls_click_dispatches_the_visible_quick_surface(self):
        with patch.object(PANEL_STATUS.subprocess, "Popen") as popen, patch.object(PANEL_STATUS, "_log_input"):
            PANEL_STATUS.dispatch_click({"name": "quick", "button": 1})
        popen.assert_called_once()
        self.assertEqual(popen.call_args.args[0], ["/usr/bin/pk-desktop-surface", "quick"])

    def test_panel_power_item_opens_native_settings(self):
        with patch.object(PANEL_STATUS.subprocess, "Popen") as popen, patch.object(PANEL_STATUS, "_log_input"):
            PANEL_STATUS.activate("power")
        self.assertEqual(popen.call_args.args[0], ["/usr/bin/pk-settings"])

    def test_notification_middle_click_toggles_real_dnd_backend(self):
        client = type("Client", (), {"__init__": lambda self, **_kwargs: None,
                                      "dnd_state": lambda self: False,
                                      "set_dnd": lambda self, enabled: calls.append(enabled)})
        calls = []
        with patch.object(PANEL_STATUS, "PKServiceClient", client), patch.object(PANEL_STATUS, "_log_input"):
            PANEL_STATUS.dispatch_click({"name": "notifications", "button": 2})
        self.assertEqual(calls, [True])

    @unittest.skipIf(os.name == "nt", "Creating Unix service symlinks is not privileged on Windows")
    def test_session_selection_replaces_existing_links_idempotently(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            wants = root / "etc/systemd/system/graphical.target.wants"
            wants.mkdir(parents=True)
            (wants / "pk-session.service").symlink_to("/lib/systemd/system/pk-session.service")
            (wants / "pk-intelligenced.service").symlink_to("/lib/systemd/system/pk-intelligenced.service")

            configure_session_links(root, "sway")

            self.assertFalse((wants / "pk-session.service").exists())
            self.assertEqual((wants / "pk-sway-session.service").readlink(), Path("/lib/systemd/system/pk-sway-session.service"))
            self.assertEqual((wants / "pk-intelligenced.service").readlink(), Path("/lib/systemd/system/pk-intelligenced.service"))

    def test_cage_remains_session_default(self):
        self.assertEqual(session_unit_name("cage"), "pk-session.service")
        self.assertEqual(session_unit_name("sway"), "pk-sway-session.service")

    def test_sway_is_packaged_but_cage_remains_the_enabled_default(self):
        manifest = (ROOT / "build" / "manifests" / "graphical-pkgs.list").read_text()
        rootfs_builder = (ROOT / "scripts" / "build-rootfs.sh").read_text()
        disk_builder = (ROOT / "scripts" / "assemble_phase2e_disk.py").read_text()

        self.assertIn("\nsway\n", manifest)
        self.assertIn("\nwofi\n", manifest)
        self.assertIn("\nxterm\n", manifest)
        self.assertIn("\nfonts-noto-core\n", manifest)
        self.assertIn("\nfonts-dejavu-core\n", manifest)
        self.assertIn("\nmako-notifier\n", manifest)
        self.assertIn("\njq\n", manifest)
        self.assertIn("\ngir1.2-gtklayershell-0.1\n", manifest)
        self.assertIn("\nnano\n", (ROOT / "build" / "manifests" / "base-pkgs.list").read_text())
        self.assertIn('OUTPUT_DIR="${PKOS_BUILD_OUTPUT_DIR:-${OUTPUT_DIR}}"', rootfs_builder)
        self.assertIn("pk-sway-session.service", rootfs_builder)
        self.assertIn('chown -R 1000:1000 "${ROOTFS_CHROOT}/home/pkos"', rootfs_builder)
        self.assertIn('"sway" / "config"', disk_builder)
        self.assertIn('ln -sf /lib/systemd/system/pk-session.service', rootfs_builder)
        self.assertNotIn('ln -sf /lib/systemd/system/pk-sway-session.service', rootfs_builder)
        self.assertIn('parser.add_argument("--session", choices=("cage", "sway"), default="cage"', disk_builder)
        self.assertIn('"usr/bin/swaybg"', disk_builder)
        self.assertIn('"usr/bin/mako"', disk_builder)
        self.assertIn('"usr/bin/foot", "usr/bin/pk-terminal"', disk_builder)
        self.assertIn('("debian-uxterm", "footclient", "foot-server")', disk_builder)
        self.assertNotIn('for app_id in ("foot", "xterm")', disk_builder)
        for executable in ("pk-window-switcher", "pk-workspace-switcher", "pk-control-center", "pk-panel-status", "pk-desktop-surface",
                           "pk-files", "pk-settings", "pk-system-monitor", "pk-store", "pk-text-editor"):
            self.assertTrue((ROOT / "shell" / "apps" / executable).is_file())
            self.assertIn(executable, disk_builder)
        for entry in ("pk-files.desktop", "pk-control-center.desktop", "pk-system-monitor.desktop", "pk-store.desktop",
                      "pk-text-editor.desktop"):
            self.assertTrue((ROOT / "shell" / "apps" / entry).is_file())
            self.assertIn(entry, rootfs_builder)

    def test_mako_dnd_mode_hides_notifications_and_hidden_placeholder(self):
        config = (ROOT / "shell" / "src" / "compositor" / "mako.conf").read_text()
        self.assertIn("[mode=dnd]", config)
        self.assertIn("max-visible=0", config)
        self.assertIn("[hidden]", config)
        self.assertIn("invisible=true", config)

    def test_sway_config_has_real_launcher_and_second_app_shortcut(self):
        config = SWAY_CONFIG.read_text()
        css = (ROOT / "shell" / "src" / "compositor" / "sway" / "wofi.css").read_text()
        self.assertIn("/usr/bin/pk-desktop-surface launcher", config)
        self.assertIn("position top", config)
        self.assertIn("status_command /usr/bin/pk-panel-status", config)
        self.assertIn('"click_events": True', (ROOT / "shell" / "apps" / "pk-panel-status").read_text())
        self.assertIn("pk-window-switcher", config)
        self.assertIn("pk-workspace-switcher", config)
        self.assertIn("pk-desktop-surface dock", config)
        self.assertIn("pk-desktop-surface quick", config)
        self.assertIn("exec /usr/bin/pk-settings", config)
        self.assertIn("pk-desktop-surface assistant", config)
        self.assertIn('for_window [app_id="wofi"] floating enable', config)
        self.assertNotIn("exec /usr/bin/python3 -m shell.launcher", config)
        self.assertIn("exec xterm -bg '#0d1115' -fg '#ecf1ef'", config)
        self.assertIn("#70d7cf", css)
        self.assertIn("PK_DESKTOP_SESSION=sway", SWAY_UNIT.read_text())
        cage_unit = (ROOT / "shell" / "src" / "compositor" / "pk-session.service").read_text()
        self.assertIn("PK_DESKTOP_SESSION=cage", cage_unit)

    def test_sway_unit_is_opt_in_and_conflicts_with_cage(self):
        unit = SWAY_UNIT.read_text()
        self.assertIn("Conflicts=pk-session.service getty@tty1.service", unit)
        self.assertIn("ExecStart=/usr/bin/dbus-run-session -- /usr/bin/sway --config /etc/pk-os/sway/config", unit)
        self.assertIn("Environment=WLR_RENDERER=pixman", unit)
        self.assertIn("StandardError=journal+console", unit)

    def test_compositor_desktop_and_separate_terminal_are_real_sway_features(self):
        config = SWAY_CONFIG.read_text()
        self.assertIn("output * bg /usr/share/pk-os/wallpaper/pk-wallpaper.png fill", config)
        self.assertIn("bindsym $mod+comma exec /usr/bin/pk-settings", config)
        self.assertIn("bindsym --no-repeat $mod+Return exec /usr/bin/pk-terminal", config)
        self.assertIn("floating toggle", config)
        self.assertIn("floating_modifier $mod normal", config)
        self.assertIn("fullscreen toggle", config)
        self.assertIn("move scratchpad", config)
        self.assertIn("scratchpad show", config)
        self.assertIn('mode "resize"', config)
        self.assertIn("resize grow width 10 px", config)
        self.assertIn("move container to workspace", config)

    def test_wofi_launcher_uses_images_and_desktop_paths_are_in_session_environment(self):
        desktop = (ROOT / "shell" / "src" / "ui" / "desktop_surface.py").read_text()
        self.assertIn('"--allow-images"', desktop)
        for name in ("pk-session.service", "pk-sway-session.service"):
            unit = (ROOT / "shell" / "src" / "compositor" / name).read_text()
            self.assertIn("Environment=XDG_DATA_DIRS=/usr/local/share:/usr/share", unit)

    @unittest.skipUnless(shutil.which("sway"), "Sway parser is not installed on this test host")
    def test_sway_native_config_validation(self):
        result = subprocess.run(
            [shutil.which("sway"), "--validate", "--config", str(SWAY_CONFIG)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
