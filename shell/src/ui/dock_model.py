"""Persistent dock state and desktop-entry discovery helpers."""

from __future__ import annotations

import configparser
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class DesktopApplication:
    desktop_id: str
    name: str
    comment: str
    icon: str
    wm_class: str
    executable: str
    path: Path


def default_state_path(home: Path | None = None) -> Path:
    root = home or Path.home()
    return root / ".config" / "pk-os" / "dock.json"


def load_pins(path: Path, fallback: Iterable[str] = ("pk-terminal.desktop", "pk-control-center.desktop")) -> list[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        values = data.get("pinned", [])
        if isinstance(values, list):
            return list(dict.fromkeys(value for value in values if isinstance(value, str) and value.endswith(".desktop")))
    except (OSError, ValueError, TypeError):
        pass
    return list(fallback)


def save_pins(path: Path, values: Iterable[str]) -> list[str]:
    pins = list(dict.fromkeys(value for value in values if isinstance(value, str) and value.endswith(".desktop")))
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"version": 1, "pinned": pins}, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)
    return pins


def read_desktop_entries(roots: Iterable[Path]) -> dict[str, DesktopApplication]:
    applications: dict[str, DesktopApplication] = {}
    seen: set[str] = set()
    for root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.glob("*.desktop")):
            desktop_id = path.name
            if desktop_id in seen:
                continue
            seen.add(desktop_id)
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                parser.read(path, encoding="utf-8")
                entry = parser["Desktop Entry"]
                if entry.get("Type", "Application") != "Application" or entry.getboolean("NoDisplay", fallback=False) or entry.getboolean("Hidden", fallback=False):
                    continue
                if not entry.get("Exec", "").strip():
                    continue
                try_exec = entry.get("TryExec", "").strip()
                if try_exec and not (Path(try_exec).is_file() or shutil_which(try_exec)):
                    continue
                applications[desktop_id] = DesktopApplication(
                    desktop_id=desktop_id,
                    name=entry.get("Name", desktop_id.removesuffix(".desktop")),
                    comment=entry.get("Comment", ""),
                    icon=entry.get("Icon", "application-x-executable"),
                    wm_class=entry.get("StartupWMClass", ""),
                    executable=entry.get("TryExec", entry.get("Exec", "")).split()[0],
                    path=path,
                )
            except (OSError, configparser.Error, KeyError, ValueError):
                continue
    return applications


def shutil_which(command: str) -> str | None:
    import shutil
    return shutil.which(command)


def application_for_window(window: dict, applications: dict[str, DesktopApplication]) -> str | None:
    identities = [window.get("app_id", "")]
    properties = window.get("window_properties") or {}
    identities.extend((properties.get("class", ""), properties.get("instance", "")))
    normalized = {re.sub(r"[^a-z0-9]", "", str(value).lower()) for value in identities if value}
    for desktop_id, app in applications.items():
        keys = (app.wm_class, app.desktop_id.removesuffix(".desktop"), Path(app.executable).name)
        if normalized.intersection(re.sub(r"[^a-z0-9]", "", key.lower()) for key in keys if key):
            return desktop_id
    return None


def dock_entries(pins: Iterable[str], applications: dict[str, DesktopApplication], windows: Iterable[dict]) -> list[tuple[DesktopApplication, list[int], bool]]:
    pinned = list(pins)
    running: dict[str, list[int]] = {}
    for window in windows:
        desktop_id = application_for_window(window, applications)
        if desktop_id:
            running.setdefault(desktop_id, []).append(int(window.get("id", 0)))
    order = pinned + [desktop_id for desktop_id in running if desktop_id not in pinned]
    return [(applications[desktop_id], running.get(desktop_id, []), desktop_id in pinned)
            for desktop_id in order if desktop_id in applications]
