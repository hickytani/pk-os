import importlib.util
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_loader(
    "pk_workspace_switcher",
    SourceFileLoader("pk_workspace_switcher", str(ROOT / "shell" / "apps" / "pk-workspace-switcher")),
)
WORKSPACES = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(WORKSPACES)


class TestWorkspaceSwitcher(unittest.TestCase):
    def test_overview_uses_real_workspace_and_window_counts(self):
        workspaces = [{"name": "1: Home", "focused": True}, {"name": "2: Work", "focused": False}]
        windows = [{"workspace": "2: Work"}, {"workspace": "2: Work"}]
        labels = WORKSPACES.workspace_entries(workspaces, windows)
        self.assertIn("1: Home", labels[0])
        self.assertIn("0 windows", labels[0])
        self.assertIn("2 windows", labels[1])

    def test_workspace_creation_names_cannot_inject_compositor_commands(self):
        self.assertTrue(WORKSPACES.valid_workspace_name("PK Studio 2"))
        self.assertTrue(WORKSPACES.valid_workspace_name("dev_notes-2026"))
        self.assertFalse(WORKSPACES.valid_workspace_name("; exec rm -rf /"))
        self.assertFalse(WORKSPACES.valid_workspace_name("../hidden"))
        self.assertFalse(WORKSPACES.valid_workspace_name(""))


if __name__ == "__main__":
    unittest.main()
