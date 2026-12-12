"""Fixed command-line bridge from the root broker to the current user's PK broker.

Only fixed operation names and parsed scalar arguments are accepted. This module
is invoked using setpriv with the logged-in desktop UID; no shell is involved.
"""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

from shell.src.services.client import PKServiceClient, ServiceUnavailable


def _safe_home_path(raw: str) -> Path:
    if not isinstance(raw, str) or not raw.startswith("/home/pkos/") or ".." in Path(raw).parts:
        raise ValueError("path is outside the permitted user home")
    candidate = Path(raw)
    parent = candidate.parent.resolve(strict=True)
    home = Path("/home/pkos").resolve(strict=True)
    if os.path.commonpath((str(parent), str(home))) != str(home):
        raise ValueError("path is outside the permitted user home")
    return parent / candidate.name


def dispatch(argv: list[str], raw_input: str = ""):
    client = PKServiceClient(timeout=3.0)
    try:
        payload = json.loads(raw_input or "{}")
    except json.JSONDecodeError as exc:
        raise ValueError("invalid JSON input") from exc
    if not isinstance(payload, dict):
        raise ValueError("input must be a JSON object")
    if argv == ["set-volume"] and set(payload) == {"value"}:
        value = float(payload["value"])
        if not 0.0 <= value <= 1.0:
            raise ValueError("volume outside allowed range")
        return {"volume": client.set_volume(value)}
    if argv == ["set-mic-mute"] and set(payload) == {"value"} and type(payload["value"]) is bool:
        wanted = payload["value"]
        before = client.audio_state()
        if not before.get("available") or not before.get("microphone_available"):
            raise ServiceUnavailable("Microphone backend is unavailable")
        if bool(before.get("microphone_muted")) != wanted:
            client.toggle_microphone()
        after = client.audio_state()
        if not after.get("available") or bool(after.get("microphone_muted")) != wanted:
            raise ServiceUnavailable("Microphone backend did not confirm requested mute state")
        return {"microphone_muted": wanted}
    if argv == ["network-state"] and not payload:
        return client.network_state()
    if argv == ["audio-state"] and not payload:
        return client.audio_state()
    if argv == ["create-file"] and set(payload) == {"path", "content"}:
        path = _safe_home_path(payload["path"])
        content = payload["content"]
        if not isinstance(content, str) or len(content.encode("utf-8")) > 16384:
            raise ValueError("file content exceeds the 16 KiB limit")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            output.write(content)
        return {"path": str(path), "status": "created"}
    if argv == ["create-folder"] and set(payload) == {"path"}:
        path = _safe_home_path(payload["path"])
        path.mkdir(mode=0o700, exist_ok=False)
        return {"path": str(path), "status": "created"}
    if argv == ["delete-file"] and set(payload) == {"path"}:
        path = _safe_home_path(payload["path"])
        metadata = path.lstat()
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
            raise ValueError("only regular non-symlink files can be removed")
        path.unlink()
        if path.exists() or path.is_symlink():
            raise RuntimeError("file remains after unlink request")
        return {"path": str(path), "status": "removed"}
    raise ValueError("unsupported session operation")


def main(argv: list[str] | None = None) -> int:
    try:
        raw_input = sys.stdin.read(20000)
        result = dispatch(list(sys.argv[1:] if argv is None else argv), raw_input)
        print(json.dumps({"ok": True, "result": result}, separators=(",", ":")))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": type(exc).__name__}, separators=(",", ":")))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
