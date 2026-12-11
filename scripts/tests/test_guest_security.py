from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.guest_security import configure_guest_security


class TestGuestSecurity(unittest.TestCase):
    def test_empty_passwords_are_locked_and_existing_hashes_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "etc").mkdir()
            (root / "etc/shadow").write_text(
                "root::19000:0:99999:7:::\npkos::19000:0:99999:7:::\nother:$6$hash:19000:0:99999:7:::\n",
                encoding="utf-8")
            (root / "etc/group").write_text("sudo:x:27:pkos,admin\nvideo:x:44:pkos\n", encoding="utf-8")
            configure_guest_security(root)
            shadow = (root / "etc/shadow").read_text(encoding="utf-8")
            self.assertIn("root:!:19000", shadow)
            self.assertIn("pkos:!:19000", shadow)
            self.assertIn("other:$6$hash", shadow)
            groups = (root / "etc/group").read_text(encoding="utf-8")
            self.assertIn("sudo:x:27:admin", groups)
            self.assertIn("video:x:44:pkos", groups)

    def test_exact_power_actions_are_allowed_without_granting_root_shell(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "etc").mkdir()
            (root / "etc/passwd").write_text("pkos:x:1000:1000:PK OS:/home/pkos:/bin/bash\n", encoding="utf-8")
            (root / "etc/shadow").write_text("", encoding="utf-8")
            (root / "etc/group").write_text("sudo:x:27:pkos\n", encoding="utf-8")
            configure_guest_security(root)
            policy = root / "etc/sudoers.d/pkos"
            value = policy.read_text(encoding="utf-8")
            self.assertIn("/bin/systemctl poweroff", value)
            self.assertNotIn("ALL=(ALL)", value)
            self.assertNotIn("/bin/sh", value)
            self.assertEqual(policy.stat().st_mode & 0o777, 0o440)
            self.assertEqual((root / "etc/group").read_text(encoding="utf-8"), "sudo:x:27:\n")


if __name__ == "__main__":
    unittest.main()
