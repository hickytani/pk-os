"""Real application discovery and process supervision for the PK Desktop."""

from __future__ import annotations

import configparser
import os
import subprocess
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Callable, Iterable, Optional


class ApplicationState(Enum):
    REGISTERED = "registered"
    STARTING = "starting"
    RUNNING = "running"
    EXITED = "exited"
    FAILED = "failed"
    TERMINATED = "terminated"


@dataclass
class RegisteredApplication:
    app_id: str
    name: str
    executable: str
    desktop_entry: Optional[Path] = None


@dataclass
class RunningApplication:
    app_id: str
    pid: Optional[int]
    process: Optional[subprocess.Popen] = field(default=None, repr=False)
    state: ApplicationState = ApplicationState.STARTING
    window_id: Optional[str] = None
    started_at: float = field(default_factory=time.time)
    exited_at: Optional[float] = None
    returncode: Optional[int] = None
    error: Optional[str] = None


class LaunchGuard:
    """Suppress accidental immediate repeats while allowing later intentional launches."""

    def __init__(self, duplicate_window_seconds: float = 0.25) -> None:
        self.duplicate_window_seconds = duplicate_window_seconds
        self._last_launch: dict[str, float] = {}

    def accept(self, app_id: str, now: Optional[float] = None) -> bool:
        timestamp = time.monotonic() if now is None else now
        previous = self._last_launch.get(app_id)
        if previous is not None and timestamp - previous < self.duplicate_window_seconds:
            return False
        self._last_launch[app_id] = timestamp
        return True


class ApplicationLifecycle:
    """Discover desktop entries and supervise allowlisted application processes."""

    def __init__(
        self,
        allowlist: Optional[dict[str, str]] = None,
        desktop_paths: Optional[Iterable[Path]] = None,
        process_factory: Callable[..., subprocess.Popen] = subprocess.Popen,
    ) -> None:
        self.allowlist = dict(allowlist or {"terminal": "pk-terminal"})
        self.desktop_paths = tuple(desktop_paths or (
            Path("/usr/local/share/applications"),
            Path("/usr/share/applications"),
        ))
        self.process_factory = process_factory
        self.registered: dict[str, RegisteredApplication] = {}
        self.running: dict[str, RunningApplication] = {}

    def discover(self) -> dict[str, RegisteredApplication]:
        for app_id, executable in self.allowlist.items():
            entry = self._find_desktop_entry(app_id)
            name = app_id.capitalize()
            resolved = shutil_which(executable)
            if entry:
                parser = configparser.ConfigParser(interpolation=None)
                try:
                    parser.read(entry, encoding="utf-8")
                    name = parser.get("Desktop Entry", "Name", fallback=name)
                except (configparser.Error, OSError):
                    pass
            self.registered[app_id] = RegisteredApplication(
                app_id=app_id,
                name=name,
                executable=resolved or executable,
                desktop_entry=entry,
            )
        return dict(self.registered)

    def _find_desktop_entry(self, app_id: str) -> Optional[Path]:
        filename = f"pk-{app_id}.desktop"
        for root in self.desktop_paths:
            candidate = root / filename
            if candidate.is_file():
                return candidate
        return None

    def launch(self, app_id: str, dispatcher: Optional[Callable[[str], bool]] = None) -> RunningApplication:
        if app_id not in self.allowlist:
            record = RunningApplication(app_id, None, state=ApplicationState.FAILED, error="Unknown or disallowed application")
            self.running[app_id] = record
            return record

        app = self.registered.get(app_id)
        if app is None:
            self.discover()
            app = self.registered[app_id]

        record = RunningApplication(app_id, None)
        self.running[app_id] = record
        try:
            if dispatcher is not None:
                if not dispatcher(app.executable):
                    record.state = ApplicationState.FAILED
                    record.error = "The compositor launcher rejected the application"
                    return record
                # A successful compositor IPC response only confirms that the
                # exec request was accepted. It does not prove that the child
                # started or that a Wayland surface exists.
                record.state = ApplicationState.STARTING
                return record

            process = self.process_factory(
                [app.executable],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                close_fds=True,
                start_new_session=True,
            )
            record.pid = process.pid
            record.process = process
            record.state = ApplicationState.RUNNING
        except OSError as exc:
            record.state = ApplicationState.FAILED
            record.error = str(exc)
        return record

    def record_failure(self, app_id: str, error: str) -> RunningApplication:
        record = RunningApplication(app_id, None, state=ApplicationState.FAILED, error=error)
        self.running[app_id] = record
        return record

    def refresh(self) -> None:
        for record in self.running.values():
            process = record.process
            if process is None or record.state not in (ApplicationState.STARTING, ApplicationState.RUNNING):
                continue
            returncode = process.poll()
            if returncode is not None:
                record.state = ApplicationState.EXITED
                record.returncode = returncode
                record.exited_at = time.time()

    def terminate(self, app_id: str) -> bool:
        record = self.running.get(app_id)
        if record is None or record.pid is None:
            return False
        try:
            if record.process is not None:
                record.process.terminate()
            else:
                os.kill(record.pid, 15)
            record.state = ApplicationState.TERMINATED
            record.exited_at = time.time()
            return True
        except ProcessLookupError:
            record.state = ApplicationState.EXITED
            record.exited_at = time.time()
            return False
        except PermissionError:
            return False


def shutil_which(executable: str) -> Optional[str]:
    import shutil
    return shutil.which(executable)
