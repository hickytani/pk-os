"""Tests for real application registration and process lifecycle tracking."""

import unittest

from shell.src.ui.application_lifecycle import ApplicationLifecycle, ApplicationState


class TestApplicationLifecycle(unittest.TestCase):
    def test_discovery_registers_only_allowlisted_applications(self):
        lifecycle = ApplicationLifecycle(
            allowlist={"terminal": "pk-terminal"},
            desktop_paths=(),
        )

        applications = lifecycle.discover()

        self.assertEqual(set(applications), {"terminal"})
        self.assertEqual(applications["terminal"].executable, "pk-terminal")

    def test_compositor_acceptance_stays_starting_until_surface_or_process_is_verified(self):
        lifecycle = ApplicationLifecycle(
            allowlist={"terminal": "pk-terminal"},
            desktop_paths=(),
        )

        record = lifecycle.launch("terminal", dispatcher=lambda _executable: True)

        self.assertEqual(record.state, ApplicationState.STARTING)
        self.assertIsNone(record.pid)
        self.assertIsNone(record.window_id)

    def test_disallowed_application_fails_without_spawning_process(self):
        spawned = []
        lifecycle = ApplicationLifecycle(
            allowlist={"terminal": "pk-terminal"},
            desktop_paths=(),
            process_factory=lambda *args, **kwargs: spawned.append(args),
        )

        record = lifecycle.launch("browser")

        self.assertEqual(record.state, ApplicationState.FAILED)
        self.assertEqual(spawned, [])


if __name__ == "__main__":
    unittest.main()
