"""Start and reap the unprivileged broker within one logged-in desktop session."""

from __future__ import annotations

import os
import logging
import subprocess
import sys
import time
from pathlib import Path

from shell.src.services.client import PKServiceClient

LOG = logging.getLogger("pk-os-services.session")


def ensure_broker(timeout: float = 3.0) -> subprocess.Popen | None:
    """Start the broker if absent; a failed optional service never blocks desktop startup."""
    client = PKServiceClient(timeout=0.25)
    try:
        if client.call("health.get"):
            return None
    except Exception:
        pass
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
    service_dir = runtime / "pk-os"
    try:
        service_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(service_dir, 0o700)
        socket_path = service_dir / "services.sock"
        env = os.environ.copy()
        env["PK_OS_SERVICE_SOCKET"] = str(socket_path)
        env["PYTHONUNBUFFERED"] = "1"
        state_dir = Path.home() / ".local/state/pk-os"
        state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        log = (state_dir / "services.log").open("ab", buffering=0)
        try:
            process = subprocess.Popen([sys.executable, "-m", "shell.src.services.daemon"],
                                       stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                       env=env, close_fds=True)
        finally:
            log.close()
    except OSError as exc:
        LOG.warning("PK service broker could not be started: %s", exc)
        return None
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return None
        try:
            client = PKServiceClient(socket_path=socket_path, timeout=0.25)
            if client.call("health.get"):
                return process
        except Exception:
            time.sleep(0.05)
    try:
        process.terminate()
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=1.5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=1.0)
    return None


def stop_broker(process: subprocess.Popen | None) -> None:
    """Stop only a process handle created by ensure_broker in this session."""
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=2.0)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=1.0)
