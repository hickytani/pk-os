"""Regression tests for the direct QEMU guest input harness."""

import struct
import tempfile
import unittest
from pathlib import Path
import sys
from unittest.mock import call, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "acceptance"))

from qemu_ui import (  # noqa: E402
    QmpInput,
    RfbInput,
    RFB_TEXT_INTERVAL_SECONDS,
    wait_for_guest_query,
    monitor_reported_error,
)


class FakeSocket:
    def __init__(self):
        self.events = []

    def sendall(self, data):
        self.events.append(data)


class TestRfbInput(unittest.TestCase):
    def test_key_chord_releases_trigger_and_modifier_once(self):
        client = RfbInput.__new__(RfbInput)
        client.sock = FakeSocket()
        with patch("qemu_ui.time.sleep"):
            client.key("super+Return")

        events = [struct.unpack(">BBHI", event) for event in client.sock.events]
        self.assertEqual(
            events,
            [
                (4, 1, 0, 0xFFEB),
                (4, 1, 0, 0xFF0D),
                (4, 0, 0, 0xFF0D),
                (4, 0, 0, 0xFFEB),
            ],
        )

    def test_duplicate_key_down_and_release_are_sent_once_each(self):
        client = RfbInput.__new__(RfbInput)
        client.sock = FakeSocket()
        client._key_event(True, 0xFF0D)
        client._key_event(True, 0xFF0D)
        client._key_event(False, 0xFF0D)
        client._key_event(False, 0xFF0D)
        self.assertEqual(
            client.sock.events,
            [
                struct.pack(">BBHI", 4, 1, 0, 0xFF0D),
                struct.pack(">BBHI", 4, 0, 0, 0xFF0D),
            ],
        )

    def test_hold_key_sends_one_down_then_one_release(self):
        client = RfbInput.__new__(RfbInput)
        client.sock = FakeSocket()
        with patch("qemu_ui.time.sleep") as sleep:
            client.hold_key("super+Return", 1.5)
        events = [struct.unpack(">BBHI", event) for event in client.sock.events]
        self.assertEqual(
            events,
            [
                (4, 1, 0, 0xFFEB),
                (4, 1, 0, 0xFF0D),
                (4, 0, 0, 0xFF0D),
                (4, 0, 0, 0xFFEB),
            ],
        )
        sleep.assert_called_once_with(1.5)

    def test_type_text_preserves_spaces(self):
        client = RfbInput.__new__(RfbInput)
        client.sock = FakeSocket()
        with patch("qemu_ui.time.sleep") as sleep:
            client.type_text("a b")
        self.assertEqual(len(client.sock.events), 6)
        self.assertEqual(client.sock.events[2], struct.pack(">BBHI", 4, 1, 0, 0x20))
        self.assertEqual(client.sock.events[3], struct.pack(">BBHI", 4, 0, 0, 0x20))
        self.assertEqual(sleep.call_args_list.count(call(RFB_TEXT_INTERVAL_SECONDS)), 3)

    def test_key_treats_literal_plus_as_a_keysym_not_an_empty_chord(self):
        client = RfbInput.__new__(RfbInput)
        client.sock = FakeSocket()
        client.key("+")
        self.assertEqual(
            client.sock.events,
            [struct.pack(">BBHI", 4, 1, 0, ord("+")), struct.pack(">BBHI", 4, 0, 0, ord("+"))],
        )

    def test_named_grave_key_supports_workspace_menu_shortcut(self):
        client = RfbInput.__new__(RfbInput)
        client.sock = FakeSocket()
        with patch("qemu_ui.time.sleep"):
            client.key("super+grave")
        events = [struct.unpack(">BBHI", event) for event in client.sock.events]
        self.assertEqual([event[3] for event in events], [0xFFEB, 0x0060, 0x0060, 0xFFEB])

    def test_type_text_supports_mixed_case_digits_spaces_and_punctuation(self):
        client = RfbInput.__new__(RfbInput)
        client.sock = FakeSocket()
        with patch("qemu_ui.time.sleep"):
            client.type_text("Aa09 !+.,")

        keysyms = [struct.unpack(">BBHI", event)[3] for event in client.sock.events]
        self.assertEqual(
            keysyms,
            [
                0xFFE1, ord("a"), ord("a"), 0xFFE1,
                ord("a"), ord("a"), ord("0"), ord("0"),
                ord("9"), ord("9"), 0x20, 0x20,
                ord("!"), ord("!"), ord("+"), ord("+"),
                ord("."), ord("."), ord(","), ord(","),
            ],
        )
        self.assertEqual(len(client.sock.events), 20)


class TestQmpCoordinates(unittest.TestCase):
    def test_absolute_pointer_move_does_not_create_button_events(self):
        client = QmpInput.__new__(QmpInput)
        captured = []
        client.send = lambda *events: captured.append(events)
        client.move(100, 200, 1280, 800)
        self.assertEqual(len(captured), 1)
        self.assertEqual([event["type"] for event in captured[0]], ["abs", "abs"])
        self.assertEqual(captured[0][0]["data"]["axis"], "x")
        self.assertEqual(captured[0][1]["data"]["axis"], "y")

    def test_pointer_coordinates_scale_to_tablet_range(self):
        client = QmpInput.__new__(QmpInput)
        captured = []
        client.send = lambda *events: captured.append(events)
        client.click(639, 399, 1280, 800)
        self.assertEqual(captured[0][0]["data"], {"axis": "x", "value": 16371})
        self.assertEqual(captured[0][1]["data"], {"axis": "y", "value": 16363})
        self.assertTrue(captured[1][0]["data"]["down"])
        self.assertFalse(captured[2][0]["data"]["down"])

    def test_click_with_modifiers_holds_and_releases_ctrl_around_click(self):
        client = QmpInput.__new__(QmpInput)
        events = []
        client.send = lambda *items: events.append(items)
        client.click = lambda x, y, width, height: events.append(("click", x, y, width, height))
        client.click_with_modifiers(10, 20, 1280, 800, ["ctrl"])
        self.assertEqual(events[0][0]["data"], {"down": True, "key": {"type": "qcode", "data": "ctrl"}})
        self.assertEqual(events[1], ("click", 10, 20, 1280, 800))
        self.assertEqual(events[2][0]["data"], {"down": False, "key": {"type": "qcode", "data": "ctrl"}})

    def test_qmp_text_maps_ascii_to_acknowledged_qcode_chords(self):
        client = QmpInput.__new__(QmpInput)
        chords = []
        client.key = chords.append
        client.type_text("Aa09 !+.,")
        self.assertEqual(
            chords,
            ["shift+a", "a", "0", "9", "space", "shift+1", "shift+equal", "dot", "comma"],
        )

    def test_qmp_text_rejects_unsupported_unicode(self):
        client = QmpInput.__new__(QmpInput)
        client.key = lambda chord: None
        with self.assertRaisesRegex(ValueError, "unsupported QMP text character"):
            client.type_text("é")


    def test_qmp_qcode_accepts_named_punctuation_keys(self):
        for key in ("minus", "equal", "bracket_left", "bracket_right", "semicolon", "apostrophe", "comma", "dot", "slash", "backslash", "grave_accent"):
            with self.subTest(key=key):
                self.assertEqual(QmpInput._qcode(key), key)


class TestGuestTextAcknowledgement(unittest.TestCase):
    def test_exact_guest_log_text_is_classified_as_delivered(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "serial.log"
            log.write_text("[INFO] Executing HUD query: exact input 123\n", encoding="utf-8")
            status, observed = wait_for_guest_query(log, "exact input 123", 0)
        self.assertEqual(status, "TEXT_DELIVERED")
        self.assertEqual(observed, ["exact input 123"])

    def test_partial_guest_log_text_is_not_reported_as_delivered(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "serial.log"
            log.write_text("[INFO] Executing HUD query: et brightness to 50\n", encoding="utf-8")
            status, observed = wait_for_guest_query(log, "set brightness to 50", 0)
        self.assertEqual(status, "TEXT_MISMATCH")
        self.assertEqual(observed, ["et brightness to 50"])

    def test_incomplete_serial_tail_is_not_mistaken_for_submitted_text(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "serial.log"
            log.write_text("Executing HUD query: ttt", encoding="utf-8")
            status, observed = wait_for_guest_query(log, "ttt aaa 111", 0, timeout=0)
            self.assertEqual(status, "SUBMISSION_NOT_TRIGGERED")
            self.assertEqual(observed, [])
            with log.open("a", encoding="utf-8") as stream:
                stream.write(" aaa 111\n")
            status, observed = wait_for_guest_query(log, "ttt aaa 111", 0)
        self.assertEqual(status, "TEXT_DELIVERED")
        self.assertEqual(observed, ["ttt aaa 111"])

    def test_duplicate_guest_query_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "serial.log"
            log.write_text(
                "Executing HUD query: hello\nExecuting HUD query: hello\n",
                encoding="utf-8",
            )
            status, observed = wait_for_guest_query(log, "hello", 0)
        self.assertEqual(status, "DUPLICATED")
        self.assertEqual(observed, ["hello", "hello"])

    def test_preexisting_guest_queries_do_not_satisfy_a_new_expectation(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "serial.log"
            log.write_text("Executing HUD query: old query\n", encoding="utf-8")
            status, observed = wait_for_guest_query(log, "new query", 1, timeout=0)
        self.assertEqual(status, "SUBMISSION_NOT_TRIGGERED")
        self.assertEqual(observed, [])


class TestMonitorResponse(unittest.TestCase):
    def test_error_word_in_screenshot_path_is_not_a_monitor_failure(self):
        response = "screendump /tmp/approved-backend-error.ppm\n(qemu) "
        self.assertFalse(monitor_reported_error(response))

    def test_monitor_error_line_is_detected(self):
        response = "screendump /tmp/frame.ppm\nError: Could not save image\n(qemu) "
        self.assertTrue(monitor_reported_error(response))


if __name__ == "__main__":
    unittest.main()
