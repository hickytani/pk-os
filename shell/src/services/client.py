"""Typed client for the PK service broker's bounded Unix-socket protocol."""

from __future__ import annotations

import json
import os
import socket
import uuid
from pathlib import Path
from typing import Any

from shell.src.ui.native_services import ServiceError

MAX_MESSAGE_BYTES = 65536
DEFAULT_TIMEOUT_SECONDS = 4.5


class ServiceUnavailable(ServiceError):
    """The local service is absent, timed out, or returned an invalid response."""


class PKServiceClient:
    """Calls allowlisted local service operations using structured JSON messages."""

    def __init__(self, socket_path: Path | None = None,
                 timeout: float = DEFAULT_TIMEOUT_SECONDS) -> None:
        configured = os.environ.get("PK_OS_SERVICE_SOCKET")
        runtime = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        if socket_path is not None:
            self.socket_path = socket_path
        elif configured:
            self.socket_path = Path(configured)
        else:
            self.socket_path = Path(runtime) / "pk-os" / "services.sock"
        self.timeout = timeout

    def call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        request_id = uuid.uuid4().hex
        request = {"version": 1, "id": request_id, "method": method, "params": params or {}}
        payload = json.dumps(request, separators=(",", ":"), ensure_ascii=False).encode("utf-8") + b"\n"
        if len(payload) > MAX_MESSAGE_BYTES:
            raise ServiceUnavailable("Service request exceeds the message size limit")
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
                connection.settimeout(self.timeout)
                connection.connect(str(self.socket_path))
                connection.sendall(payload)
                response = bytearray()
                while len(response) <= MAX_MESSAGE_BYTES:
                    chunk = connection.recv(min(4096, MAX_MESSAGE_BYTES + 1 - len(response)))
                    if not chunk:
                        break
                    response.extend(chunk)
                    if b"\n" in chunk:
                        break
        except (OSError, TimeoutError) as exc:
            raise ServiceUnavailable("PK OS service is unavailable or timed out") from exc
        if len(response) > MAX_MESSAGE_BYTES or b"\n" not in response:
            raise ServiceUnavailable("PK OS service returned an incomplete response")
        try:
            result = json.loads(bytes(response).split(b"\n", 1)[0])
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ServiceUnavailable("PK OS service returned an invalid response") from exc
        if not isinstance(result, dict) or result.get("id") != request_id:
            raise ServiceUnavailable("PK OS service response did not match the request")
        if result.get("ok") is True:
            return result.get("result")
        error = result.get("error")
        message = error.get("message") if isinstance(error, dict) else None
        raise ServiceUnavailable(str(message or "PK OS service operation failed"))

    # Stable application-facing methods; callers never construct shell commands.
    def audio_state(self) -> dict[str, Any]:
        try:
            return self.call("audio.state")
        except ServiceUnavailable as exc:
            return {"available": False, "message": str(exc), "microphone_available": False}

    def set_volume(self, value: float) -> str:
        return self.call("audio.set_volume", {"value": value})

    def toggle_microphone(self) -> bool:
        return self.call("audio.toggle_microphone")

    def select_audio_device(self, direction: str, node_id: int) -> dict[str, Any]:
        if direction not in {"input", "output"} or type(node_id) is not int:
            raise ServiceUnavailable("Audio device selection is invalid")
        return self.call("audio.select_default", {"direction": direction, "node_id": node_id})

    def network_state(self) -> dict[str, Any]:
        try:
            state = self.call("network.state")
        except ServiceUnavailable as exc:
            return {"available": False, "wifi_available": False, "wifi_enabled": None, "message": str(exc)}
        interfaces = state.get("interfaces", [])
        lines = []
        manager = state.get("manager_devices")
        if manager:
            lines.append(f"NetworkManager devices:\n{manager}")
        for device in interfaces:
            addresses = ", ".join(device.get("addresses", [])) or "no address"
            lines.append(f"{device.get('name', 'interface')}: {device.get('state', 'unknown')} · {addresses}")
        for route in state.get("routes", []):
            destination = route.get("dst", "default")
            gateway = route.get("gateway")
            interface = route.get("dev")
            detail = " via ".join([str(destination), str(gateway)]) if gateway else str(destination)
            lines.append(f"Route: {detail}" + (f" dev {interface}" if interface else ""))
        if state.get("manager_message"):
            lines.append(str(state["manager_message"]))
        if state.get("wifi_scan"):
            lines.append("Visible Wi-Fi networks (SSID/security/signal; no credentials):\n" + str(state["wifi_scan"]))
        return {"available": state.get("available", False),
                "wifi_available": state.get("wifi_available", False),
                "wifi_enabled": state.get("wifi_enabled"),
                "devices": "\n".join(lines) or "No network interfaces were reported",
                "message": state.get("manager_message")}

    def set_wifi(self, enabled: bool) -> None:
        self.call("network.set_wifi", {"enabled": enabled})

    def dnd_state(self) -> bool | None:
        return self.call("notifications.dnd_state")

    def set_dnd(self, enabled: bool) -> None:
        self.call("notifications.set_dnd", {"enabled": enabled})

    def bluetooth_state(self) -> dict[str, Any]:
        return self.call("bluetooth.state")

    def set_bluetooth(self, enabled: bool) -> None:
        self.call("bluetooth.set_power", {"enabled": enabled})

    def display_outputs(self) -> tuple[bool, str]:
        try:
            result = self.call("display.outputs")
            return bool(result["available"]), str(result["report"])
        except ServiceUnavailable as exc:
            return False, str(exc)

    def set_display_mode(self, output: str, mode: str) -> None:
        self.call("display.set_mode", {"output": output, "mode": mode})

    def set_display_scale(self, output: str, scale: float) -> float:
        return self.call("display.set_scale", {"output": output, "scale": scale})

    def brightness_state(self) -> dict[str, Any]:
        try:
            return self.call("hardware.brightness_state")
        except ServiceUnavailable as exc:
            return {"available": False, "message": str(exc)}

    def set_brightness(self, percent: int) -> int:
        return self.call("hardware.set_brightness", {"percent": percent})

    def storage_state(self) -> dict[str, Any]:
        try:
            return self.call("storage.state")
        except ServiceUnavailable as exc:
            return {"mounts": [], "devices": [], "message": str(exc)}

    def mount_removable(self, device_uuid: str) -> str:
        return self.call("storage.mount", {"uuid": device_uuid})["message"]

    def unmount_removable(self, device_uuid: str) -> str:
        return self.call("storage.unmount", {"uuid": device_uuid})["message"]

    def about_state(self) -> dict[str, str]:
        try:
            return self.call("system.about")
        except ServiceUnavailable as exc:
            return {"Service": str(exc)}

    def current_user(self) -> dict[str, Any]:
        try:
            return self.call("user.current")
        except ServiceUnavailable as exc:
            return {"username": "Unavailable", "message": str(exc)}

    def account_list(self) -> list[dict[str, Any]]:
        try:
            return self.call("user.enumerate")
        except ServiceUnavailable:
            return []

    def user_sessions(self) -> dict[str, Any]:
        try:
            return self.call("user.sessions")
        except ServiceUnavailable as exc:
            return {"available": False, "sessions": [], "message": str(exc)}

    def memory(self) -> dict[str, int | None]:
        try:
            return self.call("system.memory")
        except ServiceUnavailable:
            return {"total_kib": None, "used_kib": None, "swap_total_kib": None, "swap_used_kib": None}

    def overview(self) -> dict[str, str]:
        try:
            return self.call("system.overview")
        except ServiceUnavailable as exc:
            return {"Service": f"System measurements unavailable: {exc}"}

    def hardware(self) -> dict[str, str]:
        try:
            return self.call("system.hardware")
        except ServiceUnavailable as exc:
            return {"Hardware inventory": str(exc)}

    def diagnostics(self) -> dict[str, Any]:
        try:
            return self.call("diagnostics.snapshot")
        except ServiceUnavailable as exc:
            return {"service": str(exc)}

    def power_state(self) -> str:
        try:
            return self.call("power.state")
        except ServiceUnavailable as exc:
            return f"Power status unavailable: {exc}"

    def power_action(self, action: str) -> dict[str, Any]:
        if action not in {"poweroff", "reboot", "suspend"}:
            raise ServiceUnavailable("Power action is not supported")
        return self.call("power.action", {"action": action})

    def input_devices(self) -> str:
        try:
            return self.call("display.input_devices")
        except ServiceUnavailable as exc:
            return str(exc)

    def dnd_state(self) -> bool | None:
        try:
            return self.call("notifications.dnd_state")
        except ServiceUnavailable:
            return None

    def bluetooth_state(self) -> dict[str, Any]:
        try:
            return self.call("bluetooth.state")
        except ServiceUnavailable as exc:
            return {"available": False, "message": str(exc)}
