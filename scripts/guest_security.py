#!/usr/bin/env python3
"""Apply PK-OS's baseline offline account and sudoers policy to a rootfs tree."""

from __future__ import annotations

import argparse
import os
import shutil
import stat
import sys
from pathlib import Path


POWER_COMMANDS = (
    "/sbin/poweroff", "/sbin/reboot", "/sbin/shutdown",
    "/bin/systemctl poweroff", "/bin/systemctl reboot",
)


def lock_empty_passwords(shadow: Path) -> None:
    if not shadow.is_file():
        return
    output = []
    for line in shadow.read_text(encoding="utf-8").splitlines():
        fields = line.split(":")
        if len(fields) >= 2 and fields[0] in {"root", "pkos"} and fields[1] == "":
            fields[1] = "!"
            line = ":".join(fields)
        output.append(line)
    shadow.write_text("\n".join(output) + "\n", encoding="utf-8")
    shadow.chmod(0o640)


def remove_unprivileged_sudo_membership(group: Path) -> None:
    if not group.is_file():
        return
    output = []
    for line in group.read_text(encoding="utf-8").splitlines():
        fields = line.split(":")
        if len(fields) >= 4 and fields[0] == "sudo":
            fields[3] = ",".join(member for member in fields[3].split(",") if member and member != "pkos")
            line = ":".join(fields)
        output.append(line)
    group.write_text("\n".join(output) + "\n", encoding="utf-8")


def configure_guest_security(root: Path) -> None:
    """Lock only empty credentials, remove broad sudo-group access, and allow exact power actions."""
    root = root.resolve()
    lock_empty_passwords(root / "etc/shadow")
    remove_unprivileged_sudo_membership(root / "etc/group")
    passwd = root / "etc/passwd"
    has_pkos = passwd.is_file() and any(line.startswith("pkos:") for line in passwd.read_text(encoding="utf-8").splitlines())
    sudoers_dir = root / "etc/sudoers.d"
    sudoers_dir.mkdir(parents=True, exist_ok=True)
    policy = sudoers_dir / "pkos"
    if has_pkos:
        if policy.exists() and policy.is_symlink():
            raise RuntimeError("Refusing to replace an unexpected sudoers symlink")
        policy.write_text(
            "# PK-OS: narrow session lifecycle operations only.\n"
            "pkos ALL=(root) NOPASSWD: " + ", ".join(POWER_COMMANDS) + "\n",
            encoding="utf-8",
        )
        policy.chmod(0o440)
        # Avoid following a potentially hostile replacement during offline assembly.
        info = policy.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            raise RuntimeError("Generated PK-OS sudoers policy has unsafe file ownership or type")
        visudo = shutil.which("visudo")
        if visudo:
            import subprocess
            checked = subprocess.run([visudo, "-cf", str(policy)], capture_output=True, text=True,
                                     timeout=5, check=False, stdin=subprocess.DEVNULL)
            if checked.returncode:
                raise RuntimeError("Generated sudoers policy did not validate: " + checked.stderr.strip())
    elif policy.exists() or policy.is_symlink():
        policy.unlink()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rootfs", type=Path)
    args = parser.parse_args(argv)
    configure_guest_security(args.rootfs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
