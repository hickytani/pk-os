#!/usr/bin/env python3
"""Run one bounded snapshot guest acceptance session and always shut it down.

The interactive branch of run-qemu.sh intentionally waits forever; its
--timeout applies only to --test boot checks. This supervisor owns the runner
subprocess, waits for guest readiness, runs one bounded action command, then
requests ACPI shutdown and records the runner's real exit status.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.acceptance.qemu_control import probe_qmp


def wait_for_guest(log_path: Path, qmp_path: Path, deadline: float,
                   runner_log_path: Path | None = None) -> dict[str, Any]:
    """Wait for QMP readiness evidence and guest Sway/dock markers.

    Prefer a live QMP probe. The runner itself also performs a bounded QMP/HMP
    readiness probe before it launches QEMU's serial/graphical session; accept
    that explicit handshake if a later probe transiently cannot connect.
    """
    last_qmp_error = "QMP socket is not ready"
    sway_ready = dock_ready = runner_qmp_ready = False
    while time.monotonic() < deadline:
        qmp: dict[str, Any] | None = None
        try:
            qmp = probe_qmp(qmp_path, timeout=0.5)
        except (OSError, RuntimeError) as exc:
            last_qmp_error = str(exc)
        log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
        sway_ready = "Found config * for output Virtual-1" in log
        dock_ready = "mapped mode='dock'" in log
        runner_log = (runner_log_path.read_text(encoding="utf-8", errors="replace")
                      if runner_log_path and runner_log_path.exists() else "")
        runner_qmp_ready = "QMP/HMP control plane ready." in runner_log
        if sway_ready and dock_ready and qmp is not None:
            return {"qmp": qmp, "sway_ready": sway_ready, "dock_ready": dock_ready,
                    "qmp_evidence": "live probe"}
        if sway_ready and dock_ready and runner_qmp_ready:
            return {"qmp": {"state": "QMP_READY", "source": "runner startup handshake"},
                    "sway_ready": sway_ready, "dock_ready": dock_ready,
                    "qmp_evidence": "runner startup handshake; live probe failed: " + last_qmp_error}
        time.sleep(0.2)
    raise TimeoutError(
        f"guest readiness deadline expired; sway={sway_ready}, dock={dock_ready}; {last_qmp_error}"
    )


def qmp_command(path: Path, command: str, timeout: float = 4.0) -> None:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(timeout)
        client.connect(str(path))
        stream = client.makefile("rwb", buffering=0)
        try:
            greeting = json.loads(stream.readline())
            if "QMP" not in greeting:
                raise RuntimeError(f"invalid QMP greeting: {greeting!r}")
            for serial, name in ((1, "qmp_capabilities"), (2, command)):
                stream.write((json.dumps({"execute": name, "id": serial}) + "\r\n").encode())
                while True:
                    response = json.loads(stream.readline())
                    if response.get("id") != serial:
                        continue
                    if "error" in response:
                        raise RuntimeError(f"QMP {name} failed: {response['error']}")
                    break
        finally:
            stream.close()


def capture_diagnostics(hmp_path: Path, output: Path) -> None:
    """Capture bounded HMP status and framebuffer while this owned VM is live."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(2.0)
            client.connect(str(hmp_path))
            data = bytearray()
            while b"(qemu) " not in data:
                data.extend(client.recv(4096))
            client.sendall(b"info status\ninfo chardev\n")
            while data.count(b"(qemu) ") < 2:
                chunk = client.recv(4096)
                if not chunk:
                    break
                data.extend(chunk)
            (output / "qemu-diagnostics.txt").write_text(
                data.decode("utf-8", errors="replace"), encoding="utf-8"
            )
            client.sendall(f"screendump {output / 'failure-frame.ppm'}\n".encode())
    except (OSError, TimeoutError) as exc:
        (output / "qemu-diagnostics-error.txt").write_text(str(exc), encoding="utf-8")


def force_stop_owned_group(runner: subprocess.Popen[Any]) -> int:
    """Last-resort stop for the isolated session created with start_new_session."""
    try:
        os.killpg(runner.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    return runner.wait(timeout=3)


def run(args: argparse.Namespace) -> int:
    output: Path = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    qmp_path = args.qmp_socket.resolve()
    hmp_path = args.hmp_socket.resolve()
    boot_log = output / "qemu-boot.log"
    runner_log = output / "runner.log"
    if qmp_path.exists() or hmp_path.exists():
        raise FileExistsError("refusing to reuse pre-existing QMP/HMP sockets")

    env = os.environ.copy()
    env.update({
        "PKOS_ARTIFACT_DIR": str(output),
        "PKOS_QMP_SOCKET": str(qmp_path),
        "PKOS_MONITOR_SOCKET": str(hmp_path),
    })
    command = [
        "bash", str(repo / "scripts/run-qemu.sh"), f"--image={args.image.resolve()}",
        "--graphical", "--snapshot", f"--timeout={int(args.readiness_timeout)}",
        f"--memory={args.memory}", f"--smp={args.smp}",
    ]
    started = time.monotonic()
    runner: subprocess.Popen[str] | None = None
    result: dict[str, Any] = {"runner_command": command, "image": str(args.image.resolve())}
    try:
        with runner_log.open("w", encoding="utf-8") as log_stream:
            runner = subprocess.Popen(command, cwd=repo, env=env, stdout=log_stream,
                                      stderr=subprocess.STDOUT, text=True, start_new_session=True)
            result["runner_pid"] = runner.pid
            result["guest_ready"] = wait_for_guest(
                boot_log, qmp_path, time.monotonic() + args.readiness_timeout, runner_log
            )
            if args.actions:
                action_command = [
                    sys.executable, str(repo / "scripts/acceptance/qemu_ui.py"),
                    "--monitor-socket", str(hmp_path), "--qmp-socket", str(qmp_path),
                    "--steps", str(args.actions.resolve()), "--output", str(output),
                ]
                action_result = subprocess.run(action_command, cwd=repo, capture_output=True,
                                               text=True, timeout=args.action_timeout, check=False)
                (output / "actions.stdout.txt").write_text(action_result.stdout, encoding="utf-8")
                (output / "actions.stderr.txt").write_text(action_result.stderr, encoding="utf-8")
                result["action_exit_status"] = action_result.returncode
                if action_result.returncode:
                    capture_diagnostics(hmp_path, output)
                    raise RuntimeError(f"guest actions exited {action_result.returncode}")
            result["shutdown_requested"] = False
            try:
                qmp_command(qmp_path, "system_powerdown")
                result["shutdown_requested"] = True
            except (OSError, RuntimeError, TimeoutError, json.JSONDecodeError) as exc:
                result["shutdown_error"] = str(exc)
                capture_diagnostics(hmp_path, output)
            try:
                result["runner_exit_status"] = runner.wait(timeout=args.shutdown_timeout)
            except subprocess.TimeoutExpired:
                result["shutdown_timeout"] = True
                capture_diagnostics(hmp_path, output)
                # Terminate only the runner process created above. Its EXIT trap
                # stops only the QEMU PID it started and removes its own sockets.
                runner.send_signal(signal.SIGTERM)
                try:
                    result["runner_exit_status"] = runner.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    result["runner_kill_fallback"] = True
                    result["runner_exit_status"] = force_stop_owned_group(runner)
            result["clean_shutdown"] = result["shutdown_requested"] and result["runner_exit_status"] == 0
            result["elapsed_seconds"] = round(time.monotonic() - started, 3)
            (output / "lifecycle-result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            return 0 if result["clean_shutdown"] and result.get("action_exit_status", 0) == 0 else 1
    except (OSError, RuntimeError, TimeoutError, subprocess.TimeoutExpired) as exc:
        result["error"] = str(exc)
        capture_diagnostics(hmp_path, output)
        if runner and runner.poll() is None:
            try:
                qmp_command(qmp_path, "system_powerdown")
                result["failure_shutdown_requested"] = True
            except (OSError, RuntimeError, TimeoutError, json.JSONDecodeError):
                pass
            try:
                result["runner_exit_status"] = runner.wait(timeout=args.shutdown_timeout)
            except subprocess.TimeoutExpired:
                capture_diagnostics(hmp_path, output)
                runner.send_signal(signal.SIGTERM)
                try:
                    result["runner_exit_status"] = runner.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    result["runner_exit_status"] = force_stop_owned_group(runner)
        result["elapsed_seconds"] = round(time.monotonic() - started, 3)
        (output / "lifecycle-result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        return 1
    finally:
        if runner and runner.poll() is None:
            runner.send_signal(signal.SIGTERM)
            try:
                runner.wait(timeout=8)
            except subprocess.TimeoutExpired:
                force_stop_owned_group(runner)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--qmp-socket", type=Path, required=True)
    parser.add_argument("--hmp-socket", type=Path, required=True)
    parser.add_argument("--actions", type=Path)
    parser.add_argument("--readiness-timeout", type=float, default=90)
    parser.add_argument("--action-timeout", type=float, default=900)
    parser.add_argument("--shutdown-timeout", type=float, default=30)
    parser.add_argument("--memory", type=int, default=1536)
    parser.add_argument("--smp", type=int, default=2)
    return run(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
