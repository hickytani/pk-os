"""Unprivileged, systemd-owned PK OS broker for typed native-app operations.

The broker runs as the desktop user, exposes only a fixed method allowlist, and
does not accept commands, filesystem paths, credentials, or caller-selected
executables. Sensitive system administration remains outside this API until a
separate polkit-authorized helper is implemented.
"""

from __future__ import annotations

import json
import grp
import logging
import os
import pwd
import re
import signal
import socket
import socketserver
import stat
import struct
import sys
import threading
from pathlib import Path
from typing import Any

from shell.src.ui.native_services import ServiceError, SettingsService, SystemService

PROTOCOL_VERSION = 1
MAX_MESSAGE_BYTES = 65536
CLIENT_TIMEOUT_SECONDS = 1.5
LOG = logging.getLogger("pk-os-services")


class RequestError(ValueError):
    """Malformed or unauthorized service request."""


class AuthorizationError(RequestError):
    """Local peer credentials do not match the session that owns this service."""


def _object(params: Any, expected: set[str]) -> dict[str, Any]:
    if not isinstance(params, dict) or set(params) != expected:
        raise RequestError("Request parameters do not match this operation")
    return params


def _bool(params: Any, key: str) -> bool:
    value = _object(params, {key})[key]
    if type(value) is not bool:
        raise RequestError(f"{key} must be a boolean")
    return value


def _peer_uid(connection: socket.socket) -> int:
    if not hasattr(socket, "SO_PEERCRED"):
        raise RequestError("Peer credentials are unavailable on this system")
    raw = connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    _pid, uid, _gid = struct.unpack("3i", raw)
    return uid


def network_state() -> dict[str, Any]:
    """Return current kernel interfaces and addresses, plus NM radio state."""
    devices: list[dict[str, Any]] = []
    ip = shutil_which("ip")
    routes: list[dict[str, Any]] = []
    if ip:
        result = run_backend([ip, "-j", "address", "show"])
        if result.returncode == 0:
            try:
                for item in json.loads(result.stdout):
                    devices.append({
                        "name": str(item.get("ifname", "")),
                        "state": str(item.get("operstate", "unknown")).lower(),
                        "addresses": [entry.get("local") for entry in item.get("addr_info", [])
                                      if entry.get("local")],
                        "mac": item.get("address"),
                    })
            except (json.JSONDecodeError, TypeError, ValueError):
                devices = []
        route_result = run_backend([ip, "-j", "route", "show"])
        if route_result.returncode == 0:
            try:
                routes = [{key: route[key] for key in ("dst", "gateway", "dev", "protocol") if key in route}
                          for route in json.loads(route_result.stdout)]
            except (json.JSONDecodeError, TypeError, ValueError):
                routes = []
    manager = SettingsService.network_state()
    wifi_scan = ""
    if manager.get("available") and manager.get("wifi_enabled") and shutil_which("nmcli"):
        scan = run_backend(["nmcli", "--terse", "--escape", "yes", "--fields",
                            "IN-USE,SSID,SECURITY,SIGNAL", "device", "wifi", "list", "--rescan", "no"])
        if scan.returncode == 0:
            wifi_scan = scan.stdout.strip()
    return {
        "available": bool(manager.get("available")),
        "wifi_available": bool(manager.get("wifi_available")),
        "wifi_enabled": manager.get("wifi_enabled"),
        "manager_message": manager.get("message"),
        "manager_devices": manager.get("devices"),
        "interfaces": devices,
        "routes": routes,
        "wifi_scan": wifi_scan,
    }


def shutil_which(name: str) -> str | None:
    import shutil
    return shutil.which(name)


def run_backend(argv: list[str], timeout: float = 3.0):
    from shell.src.ui.native_services import _command
    return _command(argv, timeout=timeout)


def _block_devices() -> tuple[list[dict[str, Any]], str | None]:
    if not shutil_which("lsblk"):
        return [], "lsblk inventory tool is unavailable"
    result = run_backend(["lsblk", "--json", "--bytes", "--output",
                          "NAME,PATH,TYPE,RM,SIZE,MODEL,TRAN,FSTYPE,LABEL,UUID,MOUNTPOINTS"])
    if result.returncode:
        return [], result.stderr.strip() or "Block-device inventory failed"
    try:
        rows: list[dict[str, Any]] = []
        def usb_transport(item: dict[str, Any]) -> bool:
            if item.get("rm") is True or str(item.get("rm") or "") == "1" \
                    or str(item.get("tran") or "").lower() == "usb":
                return True
            path = item.get("path")
            if not isinstance(path, str) or not re.fullmatch(r"/dev/[A-Za-z0-9._/-]+", path):
                return False
            udevadm = shutil_which("udevadm")
            if not udevadm:
                return False
            result = run_backend([udevadm, "info", "--query=property", "--name", path], timeout=1.5)
            if result.returncode:
                return False
            properties = dict(line.partition("=")[::2] for line in result.stdout.splitlines() if "=" in line)
            return (properties.get("ID_BUS") == "usb"
                    or (properties.get("ID_USB_DRIVER") in {"usb-storage", "uas"}
                        and properties.get("ID_USB_TYPE") == "disk"))

        def visit(items):
            for item in items:
                row = {key: item.get(key) for key in
                       ("name", "path", "type", "rm", "size", "model", "tran", "fstype", "label", "uuid", "mountpoints")}
                row["usb"] = usb_transport(item)
                row["removable"] = row["usb"] or item.get("rm") is True or str(item.get("rm") or "") == "1"
                rows.append(row)
                visit(item.get("children") or [])
        visit(json.loads(result.stdout).get("blockdevices", []))
        return rows, None
    except (json.JSONDecodeError, TypeError, ValueError):
        return [], "Block-device inventory response was malformed"


def _removable_partition(device_uuid: str) -> dict[str, Any]:
    if not isinstance(device_uuid, str) or not re.fullmatch(r"[0-9A-Fa-f-]{8,64}", device_uuid):
        raise RequestError("A valid block-device UUID is required")
    devices, error = _block_devices()
    if error:
        raise ServiceError(error)
    row = next((item for item in devices if str(item.get("uuid") or "").casefold() == device_uuid.casefold()), None)
    if not row or row.get("type") != "part":
        raise ServiceError("The requested UUID is not a known partition")
    if not row.get("removable"):
        raise ServiceError("Only removable USB partitions may be mounted by PK-OS")
    return row


def dispatch(method: Any, params: Any) -> Any:
    """Execute one allowlisted operation after strict parameter validation."""
    if not isinstance(method, str):
        raise RequestError("Method must be a string")
    if params is None:
        params = {}
    system = SystemService()
    if method == "health.get":
        _object(params, set())
        return {"status": "ready", "protocol_version": PROTOCOL_VERSION,
                "uid": os.getuid(), "pid": os.getpid()}
    if method == "diagnostics.snapshot":
        _object(params, set())
        status = {}
        for name, unit, executable in (
            ("network_manager", "NetworkManager.service", "nmcli"),
            ("udisks", "udisks2.service", "udisksctl"),
            ("polkit", "polkit.service", "pkcheck"),
            ("pipewire", None, "wpctl"),
            ("display_manager", None, "wlr-randr"),
        ):
            entry = {"installed": shutil_which(executable) is not None,
                     "unit": unit or "user/session backend"}
            if unit and shutil_which("systemctl"):
                state = run_backend(["systemctl", "is-active", unit], timeout=1.5)
                entry["active"] = state.returncode == 0
                entry["state"] = state.stdout.strip() or state.stderr.strip() or "unknown"
            status[name] = entry
        status["logind"] = {"available": Path("/run/systemd/seats").exists()}
        status["service_uid"] = os.getuid()
        return status
    if method == "system.about":
        _object(params, set())
        return SettingsService.about_state()
    if method == "user.current":
        _object(params, set())
        user = pwd.getpwuid(os.getuid())
        groups = []
        for group_id in os.getgroups():
            try:
                groups.append(grp.getgrgid(group_id).gr_name)
            except KeyError:
                continue
        return {"username": user.pw_name, "uid": user.pw_uid, "gid": user.pw_gid,
                "home": user.pw_dir, "shell": user.pw_shell, "groups": sorted(set(groups)),
                "session_id": os.environ.get("XDG_SESSION_ID", "unavailable"),
                "session_type": os.environ.get("XDG_SESSION_TYPE", "unavailable")}
    if method == "user.enumerate":
        _object(params, set())
        # Read only the public passwd/group databases. Never return shadow data,
        # password hashes, authentication tokens, or home directory contents.
        rows = []
        groups_by_user: dict[str, set[str]] = {}
        for group in grp.getgrall():
            for member in group.gr_mem:
                groups_by_user.setdefault(member, set()).add(group.gr_name)
        for entry in pwd.getpwall():
            if entry.pw_uid < 1000 or entry.pw_shell.rsplit("/", 1)[-1] in {"false", "nologin"}:
                continue
            try:
                groups_by_user.setdefault(entry.pw_name, set()).add(grp.getgrgid(entry.pw_gid).gr_name)
            except KeyError:
                pass
            rows.append({"username": entry.pw_name, "uid": entry.pw_uid, "gid": entry.pw_gid,
                         "home": entry.pw_dir, "shell": entry.pw_shell,
                         "groups": sorted(groups_by_user.get(entry.pw_name, set()))})
        return sorted(rows, key=lambda row: (row["uid"], row["username"]))
    if method == "user.sessions":
        _object(params, set())
        loginctl = shutil_which("loginctl")
        if not loginctl:
            return {"available": False, "sessions": [], "message": "logind session discovery is unavailable"}
        result = run_backend([loginctl, "list-sessions", "--no-legend", "--no-pager"], timeout=2.0)
        if result.returncode:
            return {"available": False, "sessions": [],
                    "message": result.stderr.strip() or "logind session discovery failed"}
        sessions = []
        for line in result.stdout.splitlines():
            fields = line.split()
            if len(fields) < 3 or not fields[0].isalnum() or not fields[1].isdigit():
                continue
            if int(fields[1]) != os.getuid():
                continue
            sessions.append({"session_id": fields[0], "uid": int(fields[1]),
                             "username": fields[2], "seat": fields[3] if len(fields) > 3 else "",
                             "tty": fields[4] if len(fields) > 4 else ""})
        return {"available": True, "sessions": sessions}
    if method == "system.memory":
        _object(params, set())
        return system.memory()
    if method == "system.overview":
        _object(params, set())
        return system.overview()
    if method == "system.hardware":
        _object(params, set())
        return {**system.hardware(), "Logical CPUs": str(os.cpu_count() or "Unavailable")}
    if method == "network.state":
        _object(params, set())
        return network_state()
    if method == "network.set_wifi":
        SettingsService.set_wifi(_bool(params, "enabled"))
        return {"ok": True}
    if method == "audio.state":
        _object(params, set())
        return SettingsService.audio_state()
    if method == "audio.set_volume":
        value = _object(params, {"value"})["value"]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise RequestError("value must be a number")
        return SettingsService.set_volume(float(value))
    if method == "audio.toggle_microphone":
        _object(params, set())
        return SettingsService.toggle_microphone()
    if method == "audio.select_default":
        values = _object(params, {"direction", "node_id"})
        if values["direction"] not in {"input", "output"} or type(values["node_id"]) is not int:
            raise RequestError("Audio direction or node id is invalid")
        SettingsService.select_audio_device(values["direction"], values["node_id"])
        return {"selected": values["node_id"], "direction": values["direction"]}
    if method == "display.outputs":
        _object(params, set())
        available, report = SettingsService.display_outputs()
        return {"available": available, "report": report}
    if method == "display.set_mode":
        values = _object(params, {"output", "mode"})
        if not all(isinstance(values[k], str) for k in ("output", "mode")):
            raise RequestError("output and mode must be strings")
        SettingsService.set_display_mode(values["output"], values["mode"])
        return {"ok": True}
    if method == "display.set_scale":
        values = _object(params, {"output", "scale"})
        if not isinstance(values["output"], str) or isinstance(values["scale"], bool) or not isinstance(values["scale"], (int, float)):
            raise RequestError("output must be a string and scale a number")
        return SettingsService.set_display_scale(values["output"], float(values["scale"]))
    if method == "display.input_devices":
        _object(params, set())
        return SettingsService.input_devices()
    if method == "hardware.brightness_state":
        _object(params, set())
        return SettingsService.brightness_state()
    if method == "hardware.set_brightness":
        value = _object(params, {"percent"})["percent"]
        if type(value) is not int:
            raise RequestError("percent must be an integer")
        return SettingsService.set_brightness(value)
    if method == "bluetooth.state":
        _object(params, set())
        return SettingsService.bluetooth_state()
    if method == "bluetooth.set_power":
        SettingsService.set_bluetooth(_bool(params, "enabled"))
        return {"ok": True}
    if method == "notifications.dnd_state":
        _object(params, set())
        return SettingsService.dnd_state()
    if method == "notifications.set_dnd":
        SettingsService.set_dnd(_bool(params, "enabled"))
        return {"ok": True}
    if method == "storage.state":
        _object(params, set())
        mounts = SettingsService.storage_state()
        devices, error = _block_devices()
        return {"mounts": mounts, "devices": devices, **({"message": error} if error else {})}
    if method in {"storage.mount", "storage.unmount"}:
        device_uuid = _object(params, {"uuid"})["uuid"]
        row = _removable_partition(device_uuid)
        mounts = [str(path) for path in (row.get("mountpoints") or []) if path]
        if method == "storage.unmount":
            if not mounts:
                raise ServiceError("The removable partition is not mounted")
            target_mounts = [Path(path) for path in mounts]
            critical = (Path("/boot"), Path("/usr"), Path("/var"), Path("/etc"),
                        Path("/run"), Path("/tmp"))
            home = Path.home()
            if any(target == Path("/") or any(target == item or item in target.parents
                                               or target in item.parents for item in critical)
                   or target == home or home in target.parents for target in target_mounts):
                raise ServiceError("A system filesystem cannot be unmounted here")
            result = run_backend(["udisksctl", "unmount", "--block-device", f"/dev/disk/by-uuid/{device_uuid}"], timeout=8.0)
        else:
            if mounts:
                raise ServiceError("The removable partition is already mounted")
            result = run_backend(["udisksctl", "mount", "--block-device", f"/dev/disk/by-uuid/{device_uuid}"], timeout=12.0)
        if result.returncode:
            raise ServiceError(result.stderr.strip() or f"The removable device could not be {'unmounted' if method.endswith('unmount') else 'mounted'}")
        return {"message": result.stdout.strip() or "Storage operation completed"}
    if method == "power.state":
        _object(params, set())
        return SettingsService.power_state()
    if method == "power.action":
        action = _object(params, {"action"})["action"]
        if action not in {"poweroff", "reboot", "suspend"}:
            raise RequestError("Power action is not in the supported allowlist")
        if action == "suspend":
            try:
                supported = "mem" in Path("/sys/power/state").read_text().split()
            except OSError:
                supported = False
            if not supported:
                raise ServiceError("Suspend is unavailable on this system")
        result = run_backend(["systemctl", action], timeout=4.0)
        if result.returncode:
            raise ServiceError(result.stderr.strip() or f"System rejected the {action} request")
        return {"accepted": True, "action": action}
    raise RequestError("This service operation is not available")


class _Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        self.connection.settimeout(CLIENT_TIMEOUT_SECONDS)
        request_id: Any = None
        method = "invalid"
        try:
            line = self.rfile.readline(MAX_MESSAGE_BYTES + 1)
            if len(line) > MAX_MESSAGE_BYTES or not line.endswith(b"\n"):
                raise RequestError("Request is too large or incomplete")
            request = json.loads(line)
            if not isinstance(request, dict) or set(request) != {"version", "id", "method", "params"}:
                raise RequestError("Request envelope is invalid")
            if type(request["version"]) is not int or request["version"] != PROTOCOL_VERSION:
                raise RequestError("Protocol version is unsupported")
            request_id, method = request["id"], request["method"]
            if not isinstance(request_id, str) or not 1 <= len(request_id) <= 64:
                raise RequestError("Request id is invalid")
            if _peer_uid(self.connection) != os.getuid():
                raise AuthorizationError("Caller is not authorized for this user service")
            self.connection.settimeout(25.0)
            result = dispatch(method, request["params"])
            response = {"version": PROTOCOL_VERSION, "id": request_id, "ok": True, "result": result}
        except AuthorizationError as exc:
            response = {"version": PROTOCOL_VERSION, "id": request_id, "ok": False,
                        "error": {"code": "permission_denied", "message": str(exc)}}
        except RequestError as exc:
            response = {"version": PROTOCOL_VERSION, "id": request_id, "ok": False,
                        "error": {"code": "invalid_request", "message": str(exc)}}
        except (ServiceError, TimeoutError) as exc:
            response = {"version": PROTOCOL_VERSION, "id": request_id, "ok": False,
                        "error": {"code": "backend_error", "message": str(exc)}}
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            response = {"version": PROTOCOL_VERSION, "id": request_id, "ok": False,
                        "error": {"code": "invalid_json", "message": str(exc)}}
        except Exception as exc:  # service stays alive; never log request parameters
            LOG.error("operation %s failed (%s)", method, type(exc).__name__)
            response = {"version": PROTOCOL_VERSION, "id": request_id, "ok": False,
                        "error": {"code": "internal_error", "message": "The service operation failed"}}
        try:
            encoded = json.dumps(response, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
            self.wfile.write(encoded)
        except (OSError, TypeError, ValueError):
            return


class PKServiceServer(socketserver.ThreadingUnixStreamServer):
    """Bounded, single-user local broker. Backend calls have their own limits."""
    daemon_threads = True
    request_queue_size = 8

    def __init__(self, socket_path: Path):
        self._slots = threading.BoundedSemaphore(8)
        self.socket_path = socket_path
        socket_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(socket_path.parent, 0o700)
        if socket_path.exists() or socket_path.is_symlink():
            info = socket_path.lstat()
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
                raise RuntimeError("Refusing to replace an unexpected service socket path")
            socket_path.unlink()
        super().__init__(str(socket_path), _Handler)
        os.chmod(socket_path, 0o600)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()

    def server_close(self) -> None:
        super().server_close()
        try:
            self.socket_path.unlink(missing_ok=True)
        except OSError:
            pass


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    default_socket = Path(f"/run/pk-os/{os.getuid()}/services.sock")
    socket_path = Path(os.environ.get("PK_OS_SERVICE_SOCKET", default_socket))
    server = PKServiceServer(socket_path)
    for stop_signal in (signal.SIGTERM, signal.SIGINT):
        signal.signal(stop_signal, lambda _signum, _frame: threading.Thread(
            target=server.shutdown, daemon=True).start())
    LOG.info("service broker ready protocol=%s uid=%s", PROTOCOL_VERSION, os.getuid())
    try:
        server.serve_forever(poll_interval=0.2)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
