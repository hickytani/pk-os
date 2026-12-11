"""PK-OS Wayland desktop surfaces: dock, assistant, quick settings and menus."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Any

from shell.src.ui.dock_model import default_state_path, dock_entries, load_pins, read_desktop_entries, save_pins
from shell.src.ui.gui import PKIntelligenceClient, query_with_user_approval
from shell.src.services.client import PKServiceClient

try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, Gio, GLib, Gtk
    try:
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import GtkLayerShell
    except (ImportError, ValueError):
        GtkLayerShell = None
    GTK_AVAILABLE = True
except (ImportError, ValueError):
    GTK_AVAILABLE = False


ROOT = Path(__file__).resolve().parents[2]
APP_ROOTS = (Path("/usr/local/share/applications"), Path.home() / ".local/share/applications", Path("/usr/share/applications"))
WALLPAPER = Path("/usr/share/pk-os/wallpaper/pk-wallpaper.png")
PALETTE = {
    "bg": "#0d1115", "surface": "#141b20", "raised": "#1a2429", "hover": "#202d32",
    "border": "#2a373c", "focus": "#83e1da", "text": "#ecf1ef", "muted": "#a4b0b7",
    "cyan": "#70d7cf", "amber": "#e4b66b", "red": "#e88287",
}
STYLE_PROVIDER = None


def _run(argv: list[str], timeout: float = 2.0) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return subprocess.CompletedProcess(argv, 127, "", str(exc))


def _sway_tree() -> dict:
    result = _run(["swaymsg", "-r", "-t", "get_tree"])
    if result.returncode:
        return {}
    try:
        return json.loads(result.stdout)
    except ValueError:
        return {}


def _windows(node: dict):
    if node.get("type") == "con" and (node.get("app_id") or node.get("window_properties")):
        yield node
    for child in node.get("nodes", []) + node.get("floating_nodes", []):
        yield from _windows(child)


def _state_path(filename: str) -> Path:
    return Path.home() / ".config" / "pk-os" / filename


def _log_surface(message: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message.rstrip()}"
    try:
        path = Path.home() / ".local/state/pk-os/desktop-surface.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as log:
            log.write(line + "\n")
    except OSError:
        pass
    print(f"pk-desktop-surface: {line}", file=sys.stderr, flush=True)


def _spawn_interactive(argv: list[str]) -> int | None:
    """Start a user-facing application without the short backend-command timeout."""
    path = Path.home() / ".local/state/pk-os/desktop-surface.log"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        log = path.open("a", encoding="utf-8")
        try:
            child = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                     start_new_session=True)
        finally:
            log.close()
        _log_surface(f"spawned interactive command={argv!r} pid={child.pid}")
        return child.pid
    except OSError:
        _log_surface(traceback.format_exc())
        return None


def launch_application_menu() -> int | None:
    return _spawn_interactive(["/usr/bin/wofi", "--normal-window", "--show", "drun",
                               "--allow-images",
                               "--style", "/home/pkos/.config/pk-os/wofi.css"])


def load_preferences(path: Path | None = None) -> dict[str, Any]:
    try:
        data = json.loads((path or _state_path("desktop.json")).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {"theme": "dark", "scale": 1.0, "reduced_motion": False}


def save_preferences(values: dict[str, Any], path: Path | None = None) -> None:
    path = path or _state_path("desktop.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(values, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def sway_theme_content(theme: str) -> str:
    light = theme == "light"
    colors = ({"bg": "#f2f5f4", "surface": "#ffffff", "raised": "#e8eeec", "hover": "#dce6e3",
               "border": "#c5d2ce", "focus": "#087f79", "text": "#17211f", "muted": "#52615d", "accent": "#087f79"}
              if light else {"bg": "#0d1115", "surface": "#141b20", "raised": "#1a2429", "hover": "#202d32",
                             "border": "#2a373c", "focus": "#83e1da", "text": "#ecf1ef", "muted": "#a4b0b7", "accent": "#70d7cf"})
    return (f"set $pk_bg {colors['bg']}\nset $pk_surface {colors['surface']}\n"
            f"set $pk_raised {colors['raised']}\nset $pk_border {colors['border']}\n"
            f"set $pk_focus {colors['focus']}\nset $pk_text {colors['text']}\nset $pk_muted {colors['muted']}\n"
            f"set $pk_accent {colors['accent']}\n")


def write_sway_theme(theme: str) -> None:
    path = _state_path("sway-theme.conf")
    path.parent.mkdir(parents=True, exist_ok=True)
    content = sway_theme_content(theme)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(content, encoding="utf-8")
    os.replace(temporary, path)


def write_wofi_theme(theme: str) -> None:
    source = Path("/etc/pk-os/sway/wofi.css")
    if not source.is_file():
        source = ROOT / "src" / "compositor" / "sway" / "wofi.css"
    try:
        css = source.read_text(encoding="utf-8")
    except OSError:
        return
    if theme == "light":
        css = (css.replace("#0d1115", "#f2f5f4").replace("#141b20", "#ffffff")
               .replace("#1a2429", "#e8eeec").replace("#202d32", "#dce6e3")
               .replace("#2a373c", "#c5d2ce").replace("#ecf1ef", "#17211f")
               .replace("#70d7cf", "#087f79"))
    target = _state_path("wofi.css")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(css, encoding="utf-8")
    os.replace(temporary, target)


def network_status() -> tuple[str, bool]:
    state = PKServiceClient().network_state()
    if not state.get("available"):
        return str(state.get("message") or "Network service unavailable"), False
    if not state.get("wifi_available"):
        return "Wi-Fi unavailable (no wireless adapter)", False
    enabled = "enabled" if state.get("wifi_enabled") else "disabled"
    return f"Wi-Fi · {enabled}", True


def audio_status() -> tuple[str, bool, bool]:
    wpctl = shutil.which("wpctl")
    if not wpctl:
        return "Audio control unavailable", False, False
    sink = _run([wpctl, "inspect", "@DEFAULT_AUDIO_SINK@"])
    source = _run([wpctl, "inspect", "@DEFAULT_AUDIO_SOURCE@"])
    if sink.returncode:
        return "Audio output unavailable", False, False
    volume = _run([wpctl, "get-volume", "@DEFAULT_AUDIO_SINK@"])
    return (volume.stdout.strip() or "Audio ready", True, source.returncode == 0)


def battery_status() -> str:
    root = Path("/sys/class/power_supply")
    try:
        for item in root.iterdir():
            capacity = item / "capacity"
            if capacity.is_file():
                return f"Battery · {capacity.read_text().strip()}%"
        return "AC power · no battery detected"
    except OSError:
        return "Power status unavailable"


def responsive_surface_size(width: int, height: int, available_width: int, available_height: int) -> tuple[int, int]:
    """Keep floating PK surfaces within the usable area below panel/dock."""
    return min(width, max(300, available_width - 28)), min(height, max(260, available_height - 72))


def layer_exclusive_zone(dock: bool) -> int:
    """Reserve the dock's height and bottom margin so app windows stay clear."""
    return 96 if dock else 0


def notification_state() -> tuple[int | None, bool, str]:
    if not shutil.which("makoctl"):
        return None, False, "Notification service unavailable"
    listing = _run(["makoctl", "list"])
    modes = _run(["makoctl", "mode"])
    dnd = "do-not-disturb" in modes.stdout
    # Bookworm's makoctl exposes an active list and one-at-a-time history restore.
    # Do not turn text lines into a pretend notification count.
    return 0 if not listing.stdout.strip() else 1, dnd, listing.stdout.strip()


if GTK_AVAILABLE:
    ACTIVE_APPLICATION = None

    def _apply_style() -> None:
        global STYLE_PROVIDER
        if load_preferences().get("theme") == "light":
            PALETTE.update({"bg": "#f2f5f4", "surface": "#ffffff", "raised": "#e8eeec", "hover": "#dce6e3",
                            "border": "#c5d2ce", "focus": "#087f79", "text": "#17211f", "muted": "#52615d",
                            "cyan": "#087f79", "amber": "#94600a", "red": "#a82434"})
        else:
            PALETTE.update({"bg": "#0d1115", "surface": "#141b20", "raised": "#1a2429", "hover": "#202d32",
                            "border": "#2a373c", "focus": "#83e1da", "text": "#ecf1ef", "muted": "#a4b0b7",
                            "cyan": "#70d7cf", "amber": "#e4b66b", "red": "#e88287"})
        provider = STYLE_PROVIDER or Gtk.CssProvider()
        css = f"""
        * {{ font-family: Inter, 'DejaVu Sans', sans-serif; color: {PALETTE['text']}; }}
        window.pk-surface {{ background: transparent; }}
        .pk-card {{ background: {PALETTE['surface']}; border: 1px solid {PALETTE['border']}; border-radius: 14px; padding: 20px; }}
        .pk-dock {{ background: alpha({PALETTE['surface']}, .96); border: 1px solid {PALETTE['border']}; border-radius: 18px; padding: 8px 12px; }}
        .pk-title {{ font-size: 20px; font-weight: 700; }}
        .pk-muted {{ color: {PALETTE['muted']}; }}
        .pk-button, button {{ background: {PALETTE['raised']}; color: {PALETTE['text']}; border: 1px solid {PALETTE['border']}; border-radius: 9px; padding: 8px 12px; min-height: 32px; }}
        button:hover {{ background: {PALETTE['hover']}; border-color: {PALETTE['focus']}; }}
        button:focus {{ outline: 2px solid {PALETTE['focus']}; outline-offset: 2px; }}
        button:disabled {{ color: {PALETTE['muted']}; opacity: .68; }}
        entry, textview {{ background: {PALETTE['bg']}; color: {PALETTE['text']}; border: 1px solid {PALETTE['border']}; border-radius: 8px; padding: 8px; }}
        scale trough {{ background: {PALETTE['border']}; min-height: 6px; border-radius: 3px; }}
        scale highlight {{ background: {PALETTE['cyan']}; }}
        scale slider {{ background: {PALETTE['text']}; min-width: 18px; min-height: 18px; }}
        label.pk-accent {{ color: {PALETTE['cyan']}; }}
        """
        provider.load_from_data(css.encode("utf-8"))
        screen = Gdk.Screen.get_default()
        if screen and STYLE_PROVIDER is None:
            Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            STYLE_PROVIDER = provider


    def _layer_window(title: str, width: int = 420, height: int = 500, dock: bool = False) -> Gtk.Window:
        window = (Gtk.ApplicationWindow(application=ACTIVE_APPLICATION, title=title)
                  if ACTIVE_APPLICATION is not None else Gtk.Window(title=title))
        window.set_name("pk-desktop-surface")
        window.get_style_context().add_class("pk-surface")
        if not dock:
            display = Gdk.Display.get_default()
            monitor = display.get_primary_monitor() if display else None
            geometry = monitor.get_geometry() if monitor else None
            if geometry:
                width, height = responsive_surface_size(width, height, geometry.width, geometry.height)
        window.set_default_size(width, height)
        window.set_resizable(False if dock else True)
        if GtkLayerShell and Gdk.Display.get_default() and Gdk.Display.get_default().get_name().startswith("wayland"):
            GtkLayerShell.init_for_window(window)
            GtkLayerShell.set_layer(window, GtkLayerShell.Layer.TOP)
            GtkLayerShell.set_exclusive_zone(window, layer_exclusive_zone(dock))
            GtkLayerShell.set_keyboard_mode(window, GtkLayerShell.KeyboardMode.NONE if dock else GtkLayerShell.KeyboardMode.ON_DEMAND)
            if dock:
                for edge in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT, GtkLayerShell.Edge.BOTTOM):
                    GtkLayerShell.set_anchor(window, edge, True)
                GtkLayerShell.set_anchor(window, GtkLayerShell.Edge.TOP, False)
                GtkLayerShell.set_margin(window, GtkLayerShell.Edge.BOTTOM, 10)
            else:
                GtkLayerShell.set_anchor(window, GtkLayerShell.Edge.RIGHT, True)
                GtkLayerShell.set_anchor(window, GtkLayerShell.Edge.TOP, True)
                GtkLayerShell.set_anchor(window, GtkLayerShell.Edge.LEFT, False)
                GtkLayerShell.set_anchor(window, GtkLayerShell.Edge.BOTTOM, False)
                GtkLayerShell.set_margin(window, GtkLayerShell.Edge.RIGHT, 14)
                GtkLayerShell.set_margin(window, GtkLayerShell.Edge.TOP, 54)
        else:
            window.set_position(Gtk.WindowPosition.CENTER)
            if dock:
                window.set_type_hint(Gdk.WindowTypeHint.DOCK)
        return window


    def _wrap(window: Gtk.Window, body: Gtk.Widget, close_button: bool = True) -> Gtk.Box:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        card.get_style_context().add_class("pk-card")
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        header.pack_start(body, True, True, 0)
        if close_button:
            close = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.BUTTON)
            close.set_tooltip_text("Close this surface")
            close.connect("clicked", lambda _b: window.destroy())
            header.pack_end(close, False, False, 0)
        card.pack_start(header, False, False, 0)
        window.add(card)
        return card


    def _button(label: str, callback: Any, tooltip: str = "") -> Gtk.Button:
        button = Gtk.Button(label=label)
        button.get_style_context().add_class("pk-button")
        if tooltip:
            button.set_tooltip_text(tooltip)
        button.connect("clicked", callback)
        return button


    def _session_dialog(parent: Gtk.Window) -> None:
        dialog = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.QUESTION,
                                   buttons=Gtk.ButtonsType.CANCEL, text="Session power")
        dialog.format_secondary_text("Choose a system action. PK-OS will ask before sending it.")
        dialog.add_button("Restart", Gtk.ResponseType.APPLY)
        dialog.add_button("Power off", Gtk.ResponseType.ACCEPT)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        response = dialog.run()
        dialog.destroy()
        action = {Gtk.ResponseType.APPLY: "reboot", Gtk.ResponseType.ACCEPT: "poweroff"}.get(response)
        if action:
            try:
                PKServiceClient().power_action(action)
            except Exception as exc:
                error = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.ERROR,
                                          buttons=Gtk.ButtonsType.CLOSE, text="PK OS service")
                error.format_secondary_text(f"Could not request {action}: {exc}")
                error.run()
                error.destroy()


    def _launch_desktop(app: Any) -> bool:
        try:
            desktop = Gio.DesktopAppInfo.new(app.desktop_id)
            if desktop is None:
                desktop = Gio.DesktopAppInfo.new_from_filename(str(app.path))
            return bool(desktop and desktop.launch([], None))
        except Exception:
            return False


    def _focus_window(con_id: int) -> None:
        _run(["swaymsg", f"[con_id={int(con_id)}]", "focus"])


    def _context_menu(button: Gtk.Button, app: Any, ids: list[int], pinned: bool, changed: Any) -> None:
        menu = Gtk.Menu()
        if ids:
            item = Gtk.MenuItem(label="Focus running window")
            item.connect("activate", lambda _i: _focus_window(ids[-1]))
        else:
            item = Gtk.MenuItem(label="Open application")
            item.connect("activate", lambda _i: _launch_desktop(app))
        menu.append(item)
        pin_item = Gtk.MenuItem(label="Remove from dock" if pinned else "Pin to dock")
        pin_item.connect("activate", lambda _i: changed(app.desktop_id, not pinned))
        menu.append(pin_item)
        menu.show_all()
        menu.popup_at_widget(button, Gdk.Gravity.SOUTH_WEST, Gdk.Gravity.NORTH_WEST, None)


    def _dock_surface() -> Gtk.Window:
        window = _layer_window("PK Dock", 900, 86, dock=True)
        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        outer.set_halign(Gtk.Align.CENTER)
        dock = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        dock.get_style_context().add_class("pk-dock")
        display = Gdk.Display.get_default()
        monitor = display.get_primary_monitor() if display else None
        geometry = monitor.get_geometry() if monitor else None
        max_width = min(900, geometry.width - 32) if geometry else 900
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        scroll.set_min_content_width(min(420, max_width))
        scroll.set_max_content_width(max_width)
        scroll.set_size_request(min(420, max_width), 80)
        scroll.add(dock)
        outer.pack_start(scroll, False, False, 0)
        window.add(outer)
        applications = read_desktop_entries(APP_ROOTS)
        state_path = default_state_path()
        pins = load_pins(state_path)
        previous_key = None

        def update() -> bool:
            nonlocal pins, previous_key
            tree = _sway_tree()
            windows = list(_windows(tree))
            entries = dock_entries(pins, applications, windows)
            key = tuple((app.desktop_id, tuple(ids), pinned) for app, ids, pinned in entries)
            if key == previous_key:
                return True
            previous_key = key
            for child in dock.get_children():
                dock.remove(child)

            def change_pin(desktop_id: str, enabled: bool) -> None:
                nonlocal pins, previous_key
                if enabled and desktop_id not in pins:
                    pins.append(desktop_id)
                elif not enabled:
                    pins = [item for item in pins if item != desktop_id]
                pins = save_pins(state_path, pins)
                previous_key = None
                update()

            if not entries:
                empty = Gtk.Label(label="PK-OS")
                empty.get_style_context().add_class("pk-accent")
                dock.pack_start(empty, False, False, 6)
            for app, ids, pinned in entries:
                item = Gtk.Button()
                item.set_relief(Gtk.ReliefStyle.NONE)
                item.set_tooltip_text(f"{app.name}" + (" · running" if ids else " · pinned"))
                column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                image = Gtk.Image.new_from_icon_name(app.icon, Gtk.IconSize.DIALOG)
                image.set_pixel_size(30)
                column.pack_start(image, False, False, 0)
                marker = Gtk.Label(label="●" if ids else "·")
                marker.get_style_context().add_class("pk-accent" if ids else "pk-muted")
                column.pack_start(marker, False, False, 0)
                item.add(column)
                item.connect("clicked", lambda _b, a=app, identifiers=ids: _focus_window(identifiers[-1]) if identifiers else _launch_desktop(a))
                item.connect("button-press-event", lambda b, e, a=app, identifiers=ids, is_pinned=pinned:
                             (_context_menu(b, a, identifiers, is_pinned, change_pin) or True) if e.button == 3 else False)
                dock.pack_start(item, False, False, 0)
            launcher = Gtk.Button.new_from_icon_name("view-app-grid-symbolic", Gtk.IconSize.BUTTON)
            launcher.set_tooltip_text("Applications")
            launcher.connect("clicked", lambda _b: launch_application_menu())
            dock.pack_start(launcher, False, False, 0)
            dock.show_all()
            return True

        update()
        GLib.timeout_add_seconds(1, update)
        return window


    def _settings_surface() -> Gtk.Window:
        window = _layer_window("PK Settings", 440, 570)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        title = Gtk.Label(label="PK Settings", xalign=0)
        title.get_style_context().add_class("pk-title")
        body.pack_start(title, False, False, 4)
        intro = Gtk.Label(label="Appearance and session controls", xalign=0)
        intro.get_style_context().add_class("pk-muted")
        body.pack_start(intro, False, False, 0)
        preferences = load_preferences()
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.pack_start(Gtk.Label(label="Theme", xalign=0), True, True, 0)
        def apply_theme(value: str) -> None:
            preferences.update(theme=value)
            save_preferences(preferences)
            write_sway_theme(value)
            write_wofi_theme(value)
            _apply_style()
            if shutil.which("swaymsg"):
                _run(["swaymsg", "reload"])
                image_path = "/usr/share/pk-os/wallpaper/pk-wallpaper-light.png" if value == "light" else str(WALLPAPER)
                if Path(image_path).is_file():
                    _run(["swaymsg", "output", "*", "bg", image_path, "fill"])
            intro.set_text(f"{value.title()} theme applied to PK surfaces and panel.")
        for theme in ("dark", "light"):
            button = _button(theme.title(), lambda _b, value=theme: apply_theme(value))
            button.set_sensitive(theme != preferences.get("theme"))
            row.pack_start(button, False, False, 0)
        body.pack_start(row, False, False, 0)
        motion = Gtk.CheckButton(label="Reduce motion")
        motion.set_active(bool(preferences.get("reduced_motion")))
        def set_motion(widget: Gtk.CheckButton) -> None:
            preferences["reduced_motion"] = widget.get_active()
            save_preferences(preferences)
        motion.connect("toggled", set_motion)
        body.pack_start(motion, False, False, 0)
        wallpaper = Gtk.Label(label="Desktop background: PK constellation (system wallpaper)", xalign=0)
        wallpaper.set_line_wrap(True)
        body.pack_start(wallpaper, False, False, 0)
        display = Gtk.Label(label="Display scaling and brightness require a connected output backend.", xalign=0)
        display.get_style_context().add_class("pk-muted")
        display.set_line_wrap(True)
        body.pack_start(display, False, False, 0)
        for label, command in (("Display information", ["pk-desktop-surface", "display-info"]),
                               ("System information", ["pk-desktop-surface", "system-info"])):
            body.pack_start(_button(label, lambda _b, args=command: subprocess.Popen(args, start_new_session=True)), False, False, 0)
        body.pack_start(_button("Session controls", lambda _b: _session_dialog(window)), False, False, 0)
        _wrap(window, body)
        return window


    def _info_surface(display: bool = False) -> Gtk.Window:
        title_text = "Display information" if display else "System information"
        window = _layer_window(title_text, 460, 520)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        title = Gtk.Label(label=title_text, xalign=0)
        title.get_style_context().add_class("pk-title")
        body.pack_start(title, False, False, 0)
        if display:
            result = _run(["wlr-randr"])
            detail = result or "Display enumeration is unavailable; the current compositor did not return output details."
        else:
            try:
                mem = {}
                for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
                    if ":" in line:
                        key, value = line.split(":", 1)
                        mem[key] = int(value.split()[0])
                total = mem.get("MemTotal", 0) // 1024
                used = max(0, mem.get("MemTotal", 0) - mem.get("MemAvailable", 0)) // 1024
                uptime = float(Path("/proc/uptime").read_text().split()[0])
                mins = int(uptime // 60)
                load = Path("/proc/loadavg").read_text().split()[0]
                result = _run(["uname", "-sr"])
                detail = f"PK-OS desktop session\n{result}\n\nMemory in use · {used} MiB of {total} MiB\nSystem load · {load}\nUptime · {mins} minutes\n\nRendering · {os.environ.get('WLR_RENDERER', 'compositor-selected')}"
            except (OSError, ValueError, IndexError):
                detail = "System metrics are unavailable."
        text = Gtk.TextView()
        text.set_editable(False)
        text.set_cursor_visible(False)
        text.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        text.get_buffer().set_text(detail)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(text)
        body.pack_start(scroll, True, True, 0)
        _wrap(window, body)
        return window


    def _quick_surface() -> Gtk.Window:
        window = _layer_window("PK Quick Settings", 440, 610)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        title = Gtk.Label(label="Quick settings", xalign=0)
        title.get_style_context().add_class("pk-title")
        body.pack_start(title, False, False, 4)
        services = PKServiceClient()
        net_text, net_available = network_status()
        def toggle_wifi(button: Gtk.Button) -> None:
            try:
                state = services.network_state()
                if not state.get("wifi_available"):
                    button.set_label("Wi-Fi unavailable (no wireless adapter)")
                    button.set_sensitive(False)
                    return
                services.set_wifi(not bool(state.get("wifi_enabled")))
                button.set_label(network_status()[0])
            except ServiceError as exc:
                button.set_label(f"Wi-Fi unavailable: {exc}")
        net = _button(net_text, toggle_wifi, "Network status and Wi-Fi use NetworkManager")
        net.set_sensitive(net_available)
        body.pack_start(net, False, False, 0)
        sound_state = services.audio_state()
        volume_text = str(sound_state.get("volume") or sound_state.get("message") or "Audio output unavailable")
        output_available = bool(sound_state.get("available"))
        mic_available = bool(sound_state.get("microphone_available"))
        volume_label = Gtk.Label(label=volume_text, xalign=0)
        body.pack_start(volume_label, False, False, 0)
        volume = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 150, 5)
        try:
            actual_volume = float(volume_text.split("Volume:", 1)[1].strip().split()[0]) * 100
            volume.set_value(actual_volume)
        except (IndexError, ValueError):
            volume.set_value(0)
        volume.set_sensitive(output_available)
        volume.set_draw_value(True)
        volume.set_value_pos(Gtk.PositionType.RIGHT)
        def change_volume(scale: Gtk.Scale) -> None:
            if not output_available:
                return
            try:
                volume_label.set_text(services.set_volume(scale.get_value() / 100))
            except ServiceError as exc:
                volume_label.set_text(f"Volume control unavailable: {exc}")
        volume.connect("value-changed", change_volume)
        body.pack_start(volume, False, False, 0)
        mic_state_label = ("Microphone · muted" if sound_state.get("microphone_muted")
                           else "Microphone · live")
        def toggle_microphone(button: Gtk.Button) -> None:
            try:
                button.set_label("Microphone · muted" if services.toggle_microphone()
                                 else "Microphone · live")
            except ServiceError as exc:
                button.set_label(f"Microphone unavailable: {exc}")
        mic = _button(mic_state_label if mic_available else "Microphone control unavailable", toggle_microphone)
        mic.set_sensitive(mic_available)
        body.pack_start(mic, False, False, 0)
        brightness = _run(["brightnessctl", "max"]).stdout.strip() if shutil.which("brightnessctl") else ""
        if brightness.isdecimal():
            maximum = max(1, int(brightness))
            current = _run(["brightnessctl", "get"]).stdout.strip()
            level = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, maximum, max(1, maximum // 20))
            level.set_value(int(current) if current.isdecimal() else 0)
            level.set_tooltip_text("Display brightness")
            level.connect("value-changed", lambda scale: _run(["brightnessctl", "set", str(int(scale.get_value()))]))
            body.pack_start(Gtk.Label(label="Display brightness", xalign=0), False, False, 0)
            body.pack_start(level, False, False, 0)
        else:
            item = _button("Brightness · unavailable (no backlight device)", lambda _b: None)
            item.set_sensitive(False)
            body.pack_start(item, False, False, 0)
        bt_info = _run(["bluetoothctl", "show"]).stdout if shutil.which("bluetoothctl") else ""
        bt_available = "Powered:" in bt_info
        bt_powered = "Powered: yes" in bt_info
        def toggle_bluetooth(button: Gtk.Button) -> None:
            current = _run(["bluetoothctl", "show"]).stdout
            _run(["bluetoothctl", "power", "off" if "Powered: yes" in current else "on"])
            latest = _run(["bluetoothctl", "show"]).stdout
            button.set_label("Bluetooth · on" if "Powered: yes" in latest else "Bluetooth · off")
        bt = _button(("Bluetooth · on" if bt_powered else "Bluetooth · off") if bt_available else "Bluetooth · unavailable (no adapter)", toggle_bluetooth)
        bt.set_sensitive(bt_available)
        body.pack_start(bt, False, False, 0)
        night = _button("Night light · unavailable (no color-temperature service)", lambda _b: None)
        night.set_sensitive(False)
        body.pack_start(night, False, False, 0)
        body.pack_start(Gtk.Label(label=battery_status(), xalign=0), False, False, 4)
        for label, command in (("Display settings", ["pk-desktop-surface", "display-info"]), ("Notifications", ["pk-desktop-surface", "notifications"])):
            body.pack_start(_button(label, lambda _b, args=command: subprocess.Popen(args, start_new_session=True)), False, False, 0)
        _wrap(window, body)
        return window


    def _notifications_surface() -> Gtk.Window:
        window = _layer_window("PK Notifications", 440, 610)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        heading = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title = Gtk.Label(label="Notifications", xalign=0)
        title.get_style_context().add_class("pk-title")
        heading.pack_start(title, True, True, 0)
        body.pack_start(heading, False, False, 4)
        count, _reported_dnd, content = notification_state()
        services = PKServiceClient()
        dnd = services.dnd_state()
        if dnd is None:
            dnd = _reported_dnd
        summary = Gtk.Label(label=("Notification service unavailable" if count is None else f"{'Notifications available' if count else 'No active notifications'} · {'Do not disturb' if dnd else 'Alerts on'}"), xalign=0)
        summary.get_style_context().add_class("pk-muted")
        body.pack_start(summary, False, False, 0)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        listing = Gtk.TextView()
        listing.set_editable(False)
        listing.set_cursor_visible(False)
        listing.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        listing.get_buffer().set_text(content or "You're all caught up.\n\nDismissed notifications can be brought back one at a time with Restore latest.")
        scroll.add(listing)
        body.pack_start(scroll, True, True, 0)
        if count is not None:
            controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            def toggle_dnd(_b: Any) -> None:
                try:
                    services.set_dnd(not bool(dnd))
                    current = services.dnd_state()
                    summary.set_text(f"Notifications available · {'Do not disturb' if current else 'Alerts on'}")
                except ServiceError as exc:
                    summary.set_text(f"Notification control unavailable: {exc}")
            controls.pack_start(_button("Turn alerts on" if dnd else "Do not disturb", toggle_dnd), True, True, 0)
            controls.pack_start(_button("Restore latest", lambda _b: _run(["makoctl", "restore"])), True, True, 0)
            controls.pack_start(_button("Clear active", lambda _b: _run(["makoctl", "dismiss", "--all"])) , True, True, 0)
            body.pack_start(controls, False, False, 0)
        _wrap(window, body)
        return window


    def _assistant_surface() -> Gtk.Window:
        window = _layer_window("Hey PK", 450, 540)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        title = Gtk.Label(label="Hey PK", xalign=0)
        title.get_style_context().add_class("pk-title")
        body.pack_start(title, False, False, 0)
        state = Gtk.Label(label="Text assistant · deterministic local rules", xalign=0)
        state.get_style_context().add_class("pk-muted")
        body.pack_start(state, False, False, 0)
        privacy = Gtk.Label(label="Microphone access is off. This surface uses text only.", xalign=0)
        privacy.set_line_wrap(True)
        body.pack_start(privacy, False, False, 0)
        scroller = Gtk.ScrolledWindow()
        response = Gtk.TextView()
        response.set_editable(False)
        response.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        response.get_buffer().set_text("Ready when you are. I will ask before a gated system change.")
        scroller.add(response)
        body.pack_start(scroller, True, True, 0)
        entry = Gtk.Entry()
        entry.set_placeholder_text("Ask about this PK-OS session…")
        body.pack_start(entry, False, False, 0)
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cancel = threading.Event()
        def submit(_widget: Any = None) -> None:
            text = entry.get_text().strip()
            if not text:
                return
            cancel.clear()
            entry.set_sensitive(False)
            state.set_text("Processing · contacting the local PK assistant")
            response.get_buffer().set_text("Working on your request…")
            def worker(approved: bool = False) -> None:
                client = PKIntelligenceClient()
                result = client.query(text, user_approved=approved, timeout_sec=8)
                GLib.idle_add(finish, result, text)
            def finish(result: dict, query: str) -> bool:
                if cancel.is_set() or not window.get_visible():
                    return False
                if result.get("error") == "approval_required":
                    dialog = Gtk.MessageDialog(transient_for=window, modal=True, message_type=Gtk.MessageType.WARNING,
                                               buttons=Gtk.ButtonsType.NONE, text="Approve this system change?")
                    dialog.format_secondary_text(f"Request: {query}\n{result.get('detail', '')}\n\nNo action runs until you approve it.")
                    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
                    dialog.add_button("Approve once", Gtk.ResponseType.ACCEPT)
                    accepted = dialog.run() == Gtk.ResponseType.ACCEPT
                    dialog.destroy()
                    if accepted:
                        state.set_text("Approved · processing the requested action")
                        thread = threading.Thread(target=worker, args=(True,), daemon=True)
                        thread.start()
                    else:
                        state.set_text("Cancelled · no system change was made")
                        response.get_buffer().set_text("Request cancelled.")
                        entry.set_sensitive(True)
                    return False
                if result.get("ok"):
                    response.get_buffer().set_text(str(result.get("text") or json.dumps(result.get("result", {}), indent=2)))
                    state.set_text("Complete · deterministic local rules" + (f" · {result['model_used']}" if result.get("model_used") else " · no LLM inference"))
                else:
                    response.get_buffer().set_text(str(result.get("detail") or result.get("error") or "Assistant unavailable"))
                    state.set_text("Unavailable · no action was confirmed")
                entry.set_sensitive(True)
                return False
            threading.Thread(target=worker, daemon=True).start()
            entry.set_text("")
        entry.connect("activate", submit)
        actions.pack_start(_button("Ask", submit), False, False, 0)
        def cancel_request(_b: Any) -> None:
            cancel.set()
            entry.set_sensitive(True)
            state.set_text("Cancelled · waiting work will be ignored")
            response.get_buffer().set_text("Request cancelled in the desktop. A running daemon request may finish without changing this view.")
        actions.pack_start(_button("Cancel", cancel_request), False, False, 0)
        body.pack_start(actions, False, False, 0)
        _wrap(window, body)
        window.connect("destroy", lambda *_: cancel.set())
        return window


    def _calendar_surface() -> Gtk.Window:
        window = _layer_window("PK Calendar", 380, 360)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        title = Gtk.Label(label="Calendar", xalign=0)
        title.get_style_context().add_class("pk-title")
        body.pack_start(title, False, False, 0)
        body.pack_start(Gtk.Calendar(), True, True, 0)
        _wrap(window, body)
        return window


    def _menu_surface() -> Gtk.Window:
        window = _layer_window("PK Desktop", 360, 440)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        title = Gtk.Label(label="PK-OS", xalign=0)
        title.get_style_context().add_class("pk-title")
        body.pack_start(title, False, False, 4)
        for label, mode in (("Applications", "launcher"), ("Quick settings", "quick"), ("Notifications", "notifications"),
                            ("Hey PK", "assistant"), ("Calendar", "calendar"), ("Appearance and display", "native-settings")):
            command = ["pk-settings"] if mode == "native-settings" else ["pk-desktop-surface", mode]
            body.pack_start(_button(label, lambda _b, argv=command: subprocess.Popen(argv, start_new_session=True)), False, False, 0)
        _wrap(window, body)
        return window


    def main(argv: list[str] | None = None) -> int:
        global ACTIVE_APPLICATION
        args = argv or sys.argv[1:]
        mode = args[0] if args else "settings"
        broker_process = None
        try:
            if mode == "dock":
                from shell.src.services.session import ensure_broker
                broker_process = ensure_broker()
            _log_surface(f"starting mode={mode!r} uid={os.getuid()} DISPLAY={os.getenv('DISPLAY')!r} "
                         f"WAYLAND_DISPLAY={os.getenv('WAYLAND_DISPLAY')!r} "
                         f"XDG_RUNTIME_DIR={os.getenv('XDG_RUNTIME_DIR')!r} "
                         f"DBUS_SESSION_BUS_ADDRESS={os.getenv('DBUS_SESSION_BUS_ADDRESS')!r}")
            Gtk.init(None)
            _apply_style()
            surfaces = {"dock": _dock_surface, "settings": _settings_surface, "system-info": lambda: _info_surface(False),
                        "display-info": lambda: _info_surface(True), "quick": _quick_surface,
                        "notifications": _notifications_surface, "assistant": _assistant_surface,
                        "calendar": _calendar_surface, "desktop-menu": _menu_surface}
            if mode == "launcher":
                return 0 if launch_application_menu() is not None else 1
            factory = surfaces.get(mode)
            if not factory:
                _log_surface(f"unknown surface mode={mode!r}")
                print(f"Unknown PK desktop surface: {mode}", file=sys.stderr)
                return 2
            ACTIVE_APPLICATION = Gtk.Application(application_id=f"com.pkos.desktop.{mode}",
                                                 flags=Gio.ApplicationFlags.NON_UNIQUE)
            ACTIVE_APPLICATION.register(None)
            window = factory()
            window.show_all()
            window.present()
            _log_surface(f"mapped mode={mode!r} title={window.get_title()!r} "
                         f"size={window.get_size()!r} layer_shell={GtkLayerShell is not None}")
        except Exception:
            detail = traceback.format_exc()
            _log_surface(detail)
            print(detail, file=sys.stderr)
            if broker_process is not None:
                from shell.src.services.session import stop_broker
                stop_broker(broker_process)
            return 1
        Gtk.main()
        _log_surface(f"closed mode={mode!r}")
        if broker_process is not None:
            from shell.src.services.session import stop_broker
            stop_broker(broker_process)
        return 0
else:
    def main(argv: list[str] | None = None) -> int:
        print("PK desktop surfaces require GTK3 with a Wayland display.", file=sys.stderr)
        return 69


if __name__ == "__main__":
    raise SystemExit(main())
