"""
PK-OS Deterministic Tool Registry
Provides typed, validated, sandboxed OS operational tools.
Raw shell execution is strictly prohibited.
"""

from typing import Dict, Any, List, Optional
import time
import os
import platform
import shutil
import subprocess
import json
import sys
from pathlib import Path

from .interfaces import ToolInterface, ToolResult, Capability

try:
    import pwd
except ImportError:  # Windows-only test hosts do not provide the POSIX account database.
    pwd = None


def _call_desktop_session(operation: str, value: str | None = None,
                         payload: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str | None]:
    """Invoke one fixed helper as the real desktop UID to reuse its PK broker."""
    allowed = {"audio-state", "network-state"}
    if operation in {"set-volume", "set-mic-mute", "create-file", "create-folder", "delete-file"}:
        if payload is None and value is None:
            return None, "Missing typed setting value"
        args = [operation]
        if payload is None and operation == "set-volume":
            try:
                payload = {"value": float(value)}
            except (TypeError, ValueError):
                return None, "Volume value is invalid"
        elif payload is None and operation == "set-mic-mute":
            if value not in {"true", "false"}:
                return None, "Microphone mute value is invalid"
            payload = {"value": value == "true"}
    elif operation in allowed and value is None:
        args = [operation]
    else:
        return None, "Unsupported desktop session operation"
    env = os.environ.copy()
    if os.geteuid() == 0:
        if pwd is None:
            return None, "POSIX account switching is unavailable"
        try:
            account = pwd.getpwnam("pkos")
        except KeyError:
            return None, "Desktop account is unavailable"
        setpriv = shutil.which("setpriv")
        if not setpriv:
            return None, "Privilege dropping utility is unavailable"
        command = [setpriv, f"--reuid={account.pw_uid}", f"--regid={account.pw_gid}",
                   "--init-groups", sys.executable, "-m", "intelligence.src.user_session_tool", *args]
        env.update({"HOME": account.pw_dir, "USER": account.pw_name, "LOGNAME": account.pw_name,
                    "XDG_RUNTIME_DIR": f"/run/user/{account.pw_uid}"})
    else:
        command = [sys.executable, "-m", "intelligence.src.user_session_tool", *args]
        env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=4.0,
                                check=False, env=env, input=json.dumps(payload or {}))
        payload = json.loads(result.stdout) if result.stdout else {}
        if result.returncode or not payload.get("ok"):
            return None, "Desktop service failed: " + str(payload.get("error") or "unavailable")
        data = payload.get("result")
        return (data, None) if isinstance(data, dict) else (None, "Desktop service returned invalid state")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None, "Desktop service is unavailable or timed out"


def _find_sway_socket(
    environ: Optional[Dict[str, str]] = None,
    runtime_root: Path = Path("/run/user"),
) -> Optional[str]:
    """Find the active user's Sway IPC socket even when called by the root daemon."""
    environ = os.environ if environ is None else environ
    explicit = environ.get("SWAYSOCK")
    if explicit:
        return explicit

    candidates: List[Path] = []
    runtime_dir = environ.get("XDG_RUNTIME_DIR")
    if runtime_dir:
        candidates.extend(Path(runtime_dir).glob("sway-ipc.*.sock"))
    candidates.extend(runtime_root.glob("*/sway-ipc.*.sock"))
    if not candidates:
        return None
    return str(max(candidates, key=lambda path: path.stat().st_mtime_ns))


class LaunchApplicationTool(ToolInterface):
    ALLOWED_APPS = {
        "terminal": "pk-terminal",
        "browser": "pk-browser",
        "settings": "pk-settings",
        "files": "pk-files",
        "editor": "pk-text-editor",
        "monitor": "pk-system-monitor",
        "store": "pk-store",
    }

    @property
    def name(self) -> str:
        return "launch_application"

    @property
    def description(self) -> str:
        return "Launches an allowlisted PK-OS desktop application by identifier."

    @property
    def capability(self) -> Capability:
        return Capability.READ_ONLY

    @property
    def parameter_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "app_id": {
                    "type": "string",
                    "enum": list(self.ALLOWED_APPS.keys())
                }
            },
            "required": ["app_id"],
            "additionalProperties": False
        }

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        start_time = time.perf_counter()
        app_id = params.get("app_id")

        if not app_id or app_id not in self.ALLOWED_APPS:
            return ToolResult(
                success=False,
                output=None,
                error=f"Disallowed or unknown application: '{app_id}'",
                execution_time_ms=(time.perf_counter() - start_time) * 1000
            )

        binary = shutil.which(self.ALLOWED_APPS[app_id])
        if binary is None:
            return ToolResult(
                success=False,
                output=None,
                error=f"Application '{app_id}' is unavailable: '{self.ALLOWED_APPS[app_id]}' is not installed.",
                execution_time_ms=(time.perf_counter() - start_time) * 1000,
            )
        # The intelligence daemon is a system service and does not inherit the
        # Wayland session environment. Ask Sway to launch GUI applications so
        # they inherit the compositor's display and runtime variables.
        if app_id in self.ALLOWED_APPS:
            sway_socket = _find_sway_socket()
            swaymsg = shutil.which("swaymsg")
            if not sway_socket:
                return ToolResult(
                    success=False,
                    output={"launched": app_id, "status": "session_unavailable"},
                    error=f"Application '{app_id}' cannot be launched: no active Sway session was found.",
                    execution_time_ms=(time.perf_counter() - start_time) * 1000,
                )
            if not swaymsg:
                return ToolResult(
                    success=False,
                    output={"launched": app_id, "status": "backend_unavailable"},
                    error=f"Application '{app_id}' cannot be launched: swaymsg is not installed.",
                    execution_time_ms=(time.perf_counter() - start_time) * 1000,
                )
            try:
                process = subprocess.Popen(
                    [swaymsg, "-s", sway_socket, "exec", binary],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                )
                return_code = process.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                return ToolResult(
                    success=True,
                    output={"launched": app_id, "binary": binary, "status": "dispatch_pending"},
                    execution_time_ms=(time.perf_counter() - start_time) * 1000,
                )
            except OSError as exc:
                return ToolResult(
                    success=False,
                    output=None,
                    error=f"Application '{app_id}' could not be dispatched to Sway: {exc}",
                    execution_time_ms=(time.perf_counter() - start_time) * 1000,
                )
            if return_code != 0:
                return ToolResult(
                    success=False,
                    output={"launched": app_id, "status": "dispatch_failed", "returncode": return_code},
                    error=f"Application '{app_id}' could not be dispatched to Sway (code {return_code}).",
                    execution_time_ms=(time.perf_counter() - start_time) * 1000,
                )
            return ToolResult(
                success=True,
                output={"launched": app_id, "binary": binary, "status": "dispatched_to_sway"},
                execution_time_ms=(time.perf_counter() - start_time) * 1000,
            )
        try:
            process = subprocess.Popen(
                [binary],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
            try:
                return_code = process.wait(timeout=0.25)
            except subprocess.TimeoutExpired:
                return_code = None
        except OSError as exc:
            return ToolResult(
                success=False,
                output=None,
                error=f"Application '{app_id}' failed to start: {exc}",
                execution_time_ms=(time.perf_counter() - start_time) * 1000,
            )
        if return_code is not None:
            return ToolResult(
                success=False,
                output={
                    "launched": app_id,
                    "binary": binary,
                    "pid": process.pid,
                    "status": "exited_during_startup",
                    "returncode": return_code,
                },
                error=f"Application '{app_id}' exited during startup (code {return_code}).",
                execution_time_ms=(time.perf_counter() - start_time) * 1000,
            )
        return ToolResult(
            success=True,
            output={
                "launched": app_id,
                "binary": binary,
                "pid": process.pid,
                "status": "started",
            },
            execution_time_ms=(time.perf_counter() - start_time) * 1000,
        )


class CloseApplicationTool(ToolInterface):
    APP_IDS = {"files": "org.pkos.Files", "settings": "org.pkos.Settings",
               "monitor": "org.pkos.SystemMonitor", "store": "org.pkos.Store",
               "assistant": "com.pkos.desktop.assistant"}

    @property
    def name(self) -> str:
        return "close_application"

    @property
    def description(self) -> str:
        return "Closes the focused matching PK application window after explicit confirmation."

    @property
    def capability(self) -> Capability:
        return Capability.CONSEQUENTIAL

    @property
    def parameter_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {
            "app_id": {"type": "string", "enum": list(self.APP_IDS)}},
            "required": ["app_id"], "additionalProperties": False}

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        started = time.perf_counter()
        app_id = params.get("app_id")
        if app_id not in self.APP_IDS:
            return ToolResult(False, None, "Application is not in the close allowlist",
                              (time.perf_counter() - started) * 1000)
        socket_path = _find_sway_socket()
        swaymsg = shutil.which("swaymsg")
        if not socket_path or not swaymsg:
            return ToolResult(False, None, "Sway window-management service is unavailable",
                              (time.perf_counter() - started) * 1000)
        try:
            tree_result = subprocess.run([swaymsg, "-s", socket_path, "-r", "-t", "get_tree"],
                                         capture_output=True, text=True, timeout=2, check=False)
            tree = json.loads(tree_result.stdout) if tree_result.returncode == 0 else {}
            candidates = []
            def visit(node):
                if node.get("app_id") == self.APP_IDS[app_id] and type(node.get("id")) is int:
                    candidates.append(node)
                for child in node.get("nodes", []) + node.get("floating_nodes", []):
                    visit(child)
            visit(tree)
            focused = next((node for node in candidates if node.get("focused")), None)
            target = focused or (candidates[0] if candidates else None)
            if target is None:
                return ToolResult(False, None, f"No running {app_id} window was found",
                                  (time.perf_counter() - started) * 1000)
            container_id = target["id"]
            closed = subprocess.run([swaymsg, "-s", socket_path, "-r", f"[con_id={container_id}] kill"],
                                    capture_output=True, text=True, timeout=2, check=False)
            responses = json.loads(closed.stdout) if closed.stdout.strip() else []
            if closed.returncode or not responses or not all(item.get("success") for item in responses):
                return ToolResult(False, None, "Sway did not accept the close request",
                                  (time.perf_counter() - started) * 1000)
            deadline = time.monotonic() + 1.5
            while time.monotonic() < deadline:
                verify = subprocess.run([swaymsg, "-s", socket_path, "-r", "-t", "get_tree"],
                                        capture_output=True, text=True, timeout=2, check=False)
                if verify.returncode == 0 and container_id not in {
                    item.get("id") for item in _walk_sway(json.loads(verify.stdout))
                }:
                    return ToolResult(True, {"app_id": app_id, "container_id": container_id,
                                             "status": "closed"},
                                      execution_time_ms=(time.perf_counter() - started) * 1000)
                time.sleep(0.1)
            return ToolResult(False, {"app_id": app_id, "container_id": container_id,
                                      "status": "close_pending"}, "Window remained open after the close request",
                              (time.perf_counter() - started) * 1000)
        except (OSError, subprocess.SubprocessError, ValueError, TypeError):
            return ToolResult(False, None, "Sway could not verify or close the requested window",
                              (time.perf_counter() - started) * 1000)


def _walk_sway(node):
    yield node
    for child in node.get("nodes", []) + node.get("floating_nodes", []):
        yield from _walk_sway(child)


class GetSystemStatusTool(ToolInterface):
    @property
    def name(self) -> str:
        return "get_system_status"

    @property
    def description(self) -> str:
        return "Retrieves hardware and resource metrics (memory, disk, battery, uptime)."

    @property
    def capability(self) -> Capability:
        return Capability.READ_ONLY

    @property
    def parameter_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "resource": {
                    "type": "string",
                    "enum": ["all", "memory", "disk", "battery", "uptime"]
                }
            },
            "required": ["resource"],
            "additionalProperties": False
        }

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        start_time = time.perf_counter()
        resource = params.get("resource", "all")

        # Read genuine metrics from kernel pseudo-filesystems with fallback
        uptime_sec = None
        try:
            with open("/proc/uptime", "r", encoding="utf-8") as f:
                uptime_sec = int(float(f.read().split()[0]))
        except Exception:
            pass

        mem_total_mb = None
        mem_free_mb = None
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                mem_k: Dict[str, int] = {}
                for line in f:
                    parts = line.split(":")
                    if len(parts) == 2:
                        mem_k[parts[0].strip()] = int(parts[1].strip().split()[0])
                mem_total_mb = mem_k.get("MemTotal", 0) // 1024
                avail_kb = mem_k.get("MemAvailable", mem_k.get("MemFree", 0))
                mem_free_mb = avail_kb // 1024
        except Exception:
            pass

        disk_avail_gb = None
        try:
            st = shutil.disk_usage(os.path.abspath(os.sep))
            disk_avail_gb = round(st.free / (1024 ** 3), 2)
        except Exception:
            pass

        battery_pct = None
        try:
            ps_dir = "/sys/class/power_supply"
            if os.path.exists(ps_dir):
                for entry in os.listdir(ps_dir):
                    cap_file = os.path.join(ps_dir, entry, "capacity")
                    if os.path.exists(cap_file):
                        with open(cap_file, "r", encoding="utf-8") as f:
                            battery_pct = int(f.read().strip())
                        break
        except Exception:
            pass

        metrics = {
            "uptime_seconds": uptime_sec,
            "memory_free_mb": mem_free_mb,
            "memory_total_mb": mem_total_mb,
            "disk_available_gb": disk_avail_gb,
            "battery_pct": battery_pct,
            "os_name": "PK-OS",
            "version": "prototype",
        }

        if resource == "all":
            result_data = metrics
        else:
            result_data = {k: v for k, v in metrics.items() if resource in k}

        return ToolResult(
            success=True,
            output=result_data,
            execution_time_ms=(time.perf_counter() - start_time) * 1000
        )


class GetNetworkStatusTool(ToolInterface):
    @property
    def name(self) -> str:
        return "get_network_status"

    @property
    def description(self) -> str:
        return "Reads current wired and wireless connection state from the PK desktop service."

    @property
    def capability(self) -> Capability:
        return Capability.READ_ONLY

    @property
    def parameter_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {}, "required": [], "additionalProperties": False}

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        started = time.perf_counter()
        if params:
            return ToolResult(False, None, "Network status takes no arguments",
                              (time.perf_counter() - started) * 1000)
        state, error = _call_desktop_session("network-state")
        if error:
            return ToolResult(False, None, error, (time.perf_counter() - started) * 1000)
        if not (state or {}).get("available"):
            return ToolResult(False, state, (state or {}).get("message", "Network service unavailable"),
                              (time.perf_counter() - started) * 1000)
        return ToolResult(True, state, execution_time_ms=(time.perf_counter() - started) * 1000)


class SearchFilesTool(ToolInterface):
    """Search a bounded user directory tree by filename fragment."""

    MAX_DEPTH = 4
    MAX_VISITED = 3000
    ALLOWED_ROOTS = ("/home/pkos", "/tmp/pkos_user", "/tmp/user_scratch")

    @property
    def name(self) -> str:
        return "search_files"

    @property
    def description(self) -> str:
        return "Finds filenames containing a search term in an allowed user directory."

    @property
    def capability(self) -> Capability:
        return Capability.READ_ONLY

    @property
    def parameter_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {
            "query": {"type": "string"}, "root": {"type": "string"}},
            "required": ["query", "root"], "additionalProperties": False}

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        started = time.perf_counter()
        query, raw_root = params.get("query"), params.get("root")
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 80:
            return ToolResult(False, None, "Search text must contain 1 to 80 characters",
                              (time.perf_counter() - started) * 1000)
        if not isinstance(raw_root, str) or ".." in Path(raw_root).parts:
            return ToolResult(False, None, "Search root is invalid", (time.perf_counter() - started) * 1000)
        root = Path(raw_root).resolve()
        permitted = any(root == Path(item).resolve() for item in self.ALLOWED_ROOTS)
        if not permitted or not root.is_dir():
            return ToolResult(False, None, "Search root is unavailable or outside permitted locations",
                              (time.perf_counter() - started) * 1000)
        matches: list[str] = []
        visited = 0
        for current, dirs, files in os.walk(root, followlinks=False):
            depth = len(Path(current).relative_to(root).parts)
            dirs[:] = [name for name in dirs if not name.startswith(".") and depth < self.MAX_DEPTH
                       and not (Path(current) / name).is_symlink()]
            for name in files:
                visited += 1
                if visited > self.MAX_VISITED:
                    break
                path = Path(current) / name
                if query.casefold() in name.casefold() and not path.is_symlink():
                    matches.append(str(path))
                    if len(matches) == 50:
                        break
            if visited > self.MAX_VISITED or len(matches) == 50:
                break
        return ToolResult(True, {"root": str(root), "query": query, "matches": matches,
                                 "truncated": visited > self.MAX_VISITED or len(matches) == 50},
                          execution_time_ms=(time.perf_counter() - started) * 1000)


class AdjustSettingTool(ToolInterface):
    ALLOWED_SETTINGS = {
        "display.brightness": (0, 100),
        "audio.volume": (0, 100),
        "audio.microphone_muted": (True, False),
        "system.dark_mode": (True, False),
        "voice.wake_word_enabled": (True, False)
    }

    @property
    def name(self) -> str:
        return "adjust_setting"

    @property
    def description(self) -> str:
        return "Adjusts an OS configuration setting (brightness, volume, theme)."

    @property
    def capability(self) -> Capability:
        return Capability.SYSTEM_CONFIG

    @property
    def parameter_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "key": {
                    "type": "string",
                    "enum": list(self.ALLOWED_SETTINGS.keys())
                },
                "value": {"type": ["integer", "boolean"]}
            },
            "required": ["key", "value"],
            "additionalProperties": False
        }

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        start_time = time.perf_counter()
        key = params.get("key")
        val = params.get("value")

        if key not in self.ALLOWED_SETTINGS:
            return ToolResult(
                success=False,
                output=None,
                error=f"Disallowed setting key: '{key}'",
                execution_time_ms=(time.perf_counter() - start_time) * 1000
            )

        if key == "audio.volume":
            if isinstance(val, bool) or not isinstance(val, int) or not 0 <= val <= 100:
                return ToolResult(False, None, "Volume must be an integer from 0 to 100",
                                  (time.perf_counter() - start_time) * 1000)
            state, error = _call_desktop_session("set-volume", payload={"value": val / 100})
            if error:
                return ToolResult(False, {"key": key, "requested_value": val}, error,
                                  (time.perf_counter() - start_time) * 1000)
            return ToolResult(True, {"key": key, "requested_value": val,
                                     "backend": (state or {}).get("volume"), "status": "verified"},
                              execution_time_ms=(time.perf_counter() - start_time) * 1000)

        if key == "audio.microphone_muted":
            if not isinstance(val, bool):
                return ToolResult(False, None, "Microphone mute state must be boolean",
                                  (time.perf_counter() - start_time) * 1000)
            state, error = _call_desktop_session("set-mic-mute", payload={"value": val})
            if error:
                return ToolResult(False, {"key": key, "requested_value": val}, error,
                                  (time.perf_counter() - start_time) * 1000)
            return ToolResult(True, {"key": key, "value": (state or {}).get("microphone_muted"),
                                     "status": "verified"},
                              execution_time_ms=(time.perf_counter() - start_time) * 1000)

        return ToolResult(
            success=False,
            output={"key": key, "requested_value": val, "status": "unavailable"},
            error=f"Setting '{key}' has no verified guest-system backend configured.",
            execution_time_ms=(time.perf_counter() - start_time) * 1000,
        )


class DeletePathTool(ToolInterface):
    CRITICAL_SYSTEM_PREFIXES = (
        "/", "/boot", "/etc", "/usr", "/bin", "/sbin", "/var",
        "/lib", "/lib64", "/sys", "/proc", "/dev", "/run", "/root",
        "/lost+found", "/opt", "/srv"
    )

    @property
    def name(self) -> str:
        return "delete_path"

    @property
    def description(self) -> str:
        return "Consequential action: Deletes a user file or directory within authorized user space."

    @property
    def capability(self) -> Capability:
        return Capability.CONSEQUENTIAL

    @property
    def parameter_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "target_path": {"type": "string"}
            },
            "required": ["target_path"],
            "additionalProperties": False
        }

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        start_time = time.perf_counter()
        raw_target = params.get("target_path", "")

        if not raw_target or not isinstance(raw_target, str) or not raw_target.strip():
            return ToolResult(
                success=False,
                output=None,
                error="Invalid or empty target path specified.",
                execution_time_ms=(time.perf_counter() - start_time) * 1000
            )

        # Canonicalize path: resolve symlinks and '..' components
        try:
            resolved = os.path.realpath(os.path.abspath(os.path.expanduser(raw_target.strip())))
        except Exception as exc:
            return ToolResult(
                success=False,
                output=None,
                error=f"Path resolution failed: {exc}",
                execution_time_ms=(time.perf_counter() - start_time) * 1000
            )

        # Normalize with forward slashes for prefix checking
        normalized = resolved.replace("\\", "/")
        posix_norm = normalized[2:] if (len(normalized) >= 2 and normalized[1] == ":") else normalized
        if not posix_norm.startswith("/"):
            posix_norm = "/" + posix_norm

        # 1. Refuse root or any system mount/directory
        if posix_norm == "/" or any(
            posix_norm == prefix or posix_norm.startswith(prefix + "/")
            for prefix in self.CRITICAL_SYSTEM_PREFIXES
            if prefix != "/"
        ):
            return ToolResult(
                success=False,
                output=None,
                error=f"Refusing to delete critical system path: '{raw_target}' (resolves to '{posix_norm}')",
                execution_time_ms=(time.perf_counter() - start_time) * 1000
            )

        # Disallow deleting the root of the desktop user's home.
        parts = [p for p in posix_norm.split("/") if p]
        if posix_norm == "/home/pkos" or (posix_norm.startswith("/home/") and len(parts) <= 2):
            return ToolResult(False, None, f"Refusing to delete user home root: '{raw_target}'",
                              (time.perf_counter() - start_time) * 1000)

        # 2. Enforce the one desktop user's home. The actual unlink is performed
        # by the desktop UID helper and only accepts regular non-symlink files.
        allowed_sandboxes = ("/home/pkos/",)
        is_sandboxed = any(posix_norm.startswith(s) for s in allowed_sandboxes)
        if not is_sandboxed:
            return ToolResult(
                success=False,
                output=None,
                error=f"Access denied: '{raw_target}' is outside authorized user sandbox.",
                execution_time_ms=(time.perf_counter() - start_time) * 1000
            )

        output, error = _call_desktop_session("delete-file", payload={"path": raw_target})
        if error:
            return ToolResult(False, None, error,
                              (time.perf_counter() - start_time) * 1000)
        return ToolResult(True, {"deleted_path": (output or {}).get("path"), "status": "removed"},
                          execution_time_ms=(time.perf_counter() - start_time) * 1000)


class CreateUserPathTool(ToolInterface):
    """Create one new private file or directory in the logged-in PK home."""

    @property
    def name(self) -> str:
        return "create_user_path"

    @property
    def description(self) -> str:
        return "Creates a new file or folder under /home/pkos after explicit confirmation."

    @property
    def capability(self) -> Capability:
        return Capability.SYSTEM_CONFIG

    @property
    def parameter_schema(self) -> Dict[str, Any]:
        return {"type": "object", "properties": {
            "operation": {"type": "string", "enum": ["file", "folder"]},
            "path": {"type": "string"},
            "content": {"type": "string"}}, "required": ["operation", "path"],
            "additionalProperties": False}

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        started = time.perf_counter()
        operation, path, content = params.get("operation"), params.get("path"), params.get("content", "")
        if operation not in {"file", "folder"} or not isinstance(path, str) or not path:
            return ToolResult(False, None, "Create request is invalid", (time.perf_counter() - started) * 1000)
        if operation == "file" and (not isinstance(content, str) or len(content.encode("utf-8")) > 16384):
            return ToolResult(False, None, "File content must be text under 16 KiB",
                              (time.perf_counter() - started) * 1000)
        if operation == "folder" and "content" in params:
            return ToolResult(False, None, "Folder creation does not accept file content",
                              (time.perf_counter() - started) * 1000)
        helper_operation = "create-file" if operation == "file" else "create-folder"
        helper_payload = {"path": path, "content": content} if operation == "file" else {"path": path}
        output, error = _call_desktop_session(helper_operation, payload=helper_payload)
        if error:
            return ToolResult(False, {"path": path}, error, (time.perf_counter() - started) * 1000)
        return ToolResult(True, output, execution_time_ms=(time.perf_counter() - started) * 1000)


class ListDirectoryTool(ToolInterface):
    """Safe, sandboxed directory listing tool with path traversal protection."""

    ALLOWED_ROOTS = (
        "/home/pkos",
        "/tmp",
        "/var/log",
    )
    FORBIDDEN_PATTERNS = ("..", "~", "/etc/shadow", "/etc/passwd")
    MAX_ENTRIES = 100
    MAX_DEPTH = 3

    @property
    def name(self) -> str:
        return "list_directory"

    @property
    def description(self) -> str:
        return "Lists files and directories within authorized paths (home, tmp, logs)."

    @property
    def capability(self) -> Capability:
        return Capability.READ_ONLY

    @property
    def parameter_schema(self) -> Dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Directory path to list"
                },
                "show_hidden": {
                    "type": "boolean",
                    "description": "Whether to include hidden (dot) files"
                }
            },
            "required": ["path"],
            "additionalProperties": False,
        }

    def execute(self, params: Dict[str, Any]) -> ToolResult:
        start_time = time.perf_counter()
        raw_path = params.get("path", "")
        show_hidden = bool(params.get("show_hidden", False))

        if not raw_path or not isinstance(raw_path, str):
            return ToolResult(
                success=False,
                output=None,
                error="Invalid or empty path specified.",
                execution_time_ms=(time.perf_counter() - start_time) * 1000,
            )

        # Block path traversal attacks
        for forbidden in self.FORBIDDEN_PATTERNS:
            if forbidden in raw_path:
                return ToolResult(
                    success=False,
                    output=None,
                    error=f"Path contains forbidden pattern: '{forbidden}'",
                    execution_time_ms=(time.perf_counter() - start_time) * 1000,
                )

        try:
            resolved = os.path.realpath(os.path.abspath(raw_path.strip()))
        except Exception as exc:
            return ToolResult(
                success=False,
                output=None,
                error=f"Path resolution failed: {exc}",
                execution_time_ms=(time.perf_counter() - start_time) * 1000,
            )

        # Enforce allowlist
        normalized = resolved.replace("\\", "/")
        is_allowed = any(
            normalized == root or normalized.startswith(root + "/")
            for root in self.ALLOWED_ROOTS
        )
        if not is_allowed:
            return ToolResult(
                success=False,
                output=None,
                error=f"Access denied: '{raw_path}' is outside authorized directories.",
                execution_time_ms=(time.perf_counter() - start_time) * 1000,
            )

        # Check depth
        for root in self.ALLOWED_ROOTS:
            if normalized.startswith(root):
                relative = normalized[len(root):]
                depth = len([p for p in relative.split("/") if p])
                if depth > self.MAX_DEPTH:
                    return ToolResult(
                        success=False,
                        output=None,
                        error=f"Path exceeds maximum depth ({self.MAX_DEPTH} levels).",
                        execution_time_ms=(time.perf_counter() - start_time) * 1000,
                    )
                break

        # Perform listing (mock in test, real on disk image)
        if not os.path.exists(resolved):
            return ToolResult(
                success=False,
                output=None,
                error=f"Directory does not exist: '{raw_path}'",
                execution_time_ms=(time.perf_counter() - start_time) * 1000,
            )

        if not os.path.isdir(resolved):
            return ToolResult(
                success=False,
                output=None,
                error=f"Not a directory: '{raw_path}'",
                execution_time_ms=(time.perf_counter() - start_time) * 1000,
            )

        try:
            entries = []
            for entry in sorted(os.listdir(resolved))[:self.MAX_ENTRIES]:
                if not show_hidden and entry.startswith("."):
                    continue
                full = os.path.join(resolved, entry)
                entry_info: Dict[str, Any] = {
                    "name": entry,
                    "is_dir": os.path.isdir(full),
                }
                try:
                    stat = os.stat(full)
                    entry_info["size_bytes"] = stat.st_size
                    entry_info["modified"] = stat.st_mtime
                except OSError:
                    pass
                entries.append(entry_info)

            return ToolResult(
                success=True,
                output={
                    "path": resolved,
                    "entries": entries,
                    "count": len(entries),
                },
                execution_time_ms=(time.perf_counter() - start_time) * 1000,
            )
        except PermissionError:
            return ToolResult(
                success=False,
                output=None,
                error=f"Permission denied: '{raw_path}'",
                execution_time_ms=(time.perf_counter() - start_time) * 1000,
            )


class ToolRegistry:
    def __init__(self):
        self._tools: Dict[str, ToolInterface] = {}
        self.register(LaunchApplicationTool())
        self.register(CloseApplicationTool())
        self.register(GetSystemStatusTool())
        self.register(GetNetworkStatusTool())
        self.register(SearchFilesTool())
        self.register(AdjustSettingTool())
        self.register(CreateUserPathTool())
        self.register(DeletePathTool())
        self.register(ListDirectoryTool())

    def register(self, tool: ToolInterface) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Optional[ToolInterface]:
        return self._tools.get(name)

    def list_tools(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": t.name,
                "description": t.description,
                "capability": t.capability.value,
                "schema": t.parameter_schema
            }
            for t in self._tools.values()
        ]
