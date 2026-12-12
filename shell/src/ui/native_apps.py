"""GTK3 applications for PK Files, Settings, System Monitor and Store."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sys
import time
import traceback
from pathlib import Path

from shell.src.ui.native_services import FilesService, PackageService, ProcessInfo, ServiceError, SettingsService, SystemService
from shell.src.services.client import PKServiceClient

try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, Gio, GLib, Gtk, Pango
    GTK_AVAILABLE = True
except (ImportError, ValueError):
    GTK_AVAILABLE = False


LOG = logging.getLogger("pk.os.native-apps")
APP_IDS = {
    "files": "org.pkos.Files", "settings": "org.pkos.Settings",
    "monitor": "org.pkos.SystemMonitor", "store": "org.pkos.Store",
}


def _theme() -> tuple[dict[str, str], bool]:
    try:
        saved = json.loads((Path.home() / ".config/pk-os/desktop.json").read_text(encoding="utf-8"))
        light = saved.get("theme") == "light"
    except (OSError, ValueError, AttributeError):
        light = False
    if light:
        return ({"bg": "#f2f5f4", "surface": "#ffffff", "raised": "#e8eeec",
                 "border": "#c5d2ce", "focus": "#087f79", "text": "#17211f", "muted": "#52615d",
                 "accent": "#087f79", "danger": "#a82434"}, True)
    return ({"bg": "#0d1115", "surface": "#141b20", "raised": "#1a2429",
             "border": "#2a373c", "focus": "#83e1da", "text": "#ecf1ef", "muted": "#a4b0b7",
             "accent": "#70d7cf", "danger": "#e88287"}, False)


if GTK_AVAILABLE:
    class NativeApplication(Gtk.Application):
        def __init__(self, kind: str) -> None:
            super().__init__(application_id=APP_IDS[kind],
                             flags=Gio.ApplicationFlags.NON_UNIQUE)
            self.kind = kind
            self.window = None

        def do_activate(self) -> None:
            if self.window is None:
                builders = {"files": build_files, "settings": build_settings,
                            "monitor": build_monitor, "store": build_store}
                self.window = builders[self.kind](self)
            self.window.show_all()
            self.window.present()


    def _install_style() -> None:
        palette, light = _theme()
        settings = Gtk.Settings.get_default()
        if settings:
            settings.set_property("gtk-application-prefer-dark-theme", not light)
        css = f"""
        * {{ color: {palette['text']}; font-family: 'Inter', 'DejaVu Sans', sans-serif; font-size: 10pt; }}
        window.pk-app {{ background: {palette['bg']}; }}
        .pk-app-header {{ background: {palette['surface']}; border-bottom: 1px solid {palette['border']}; padding: 12px 16px; }}
        .pk-app-title {{ font-size: 18pt; font-weight: 700; }}
        .pk-app-muted {{ color: {palette['muted']}; }}
        .pk-app-card {{ background: {palette['surface']}; border: 1px solid {palette['border']}; border-radius: 10px; padding: 14px; }}
        button {{ background: {palette['raised']}; border: 1px solid {palette['border']}; border-radius: 6px; padding: 5px 9px; }}
        button:focus, entry:focus, treeview.view:focus {{ outline: 2px solid {palette['focus']}; outline-offset: 1px; }}
        entry, textview text, treeview.view {{ background: {palette['surface']}; }}
        .pk-app-accent {{ color: {palette['accent']}; }}
        """
        provider = Gtk.CssProvider()
        provider.load_from_data(css.encode())
        screen = Gdk.Screen.get_default()
        if screen:
            Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


    def _window(app: Gtk.Application, title: str, width: int = 980, height: int = 680) -> Gtk.ApplicationWindow:
        _install_style()
        window = Gtk.ApplicationWindow(application=app, title=title)
        window.set_name("pk-native-app")
        window.get_style_context().add_class("pk-app")
        window.set_default_size(width, height)
        # Keep this below half of an 800 px desktop so two tiled apps fit.
        # Three side-by-side windows on an 800 px desktop are about 266 px
        # wide. App toolbars reflow below 500 px, so keep the minimum usable.
        window.set_size_request(240, 200)
        window.set_icon_name("applications-system")
        window.set_position(Gtk.WindowPosition.CENTER)
        window.connect("delete-event", lambda *_args: False)
        accel = Gtk.AccelGroup()
        window.add_accel_group(accel)
        key, modifier = Gtk.accelerator_parse("<Primary>q")
        accel.connect(key, modifier, Gtk.AccelFlags.VISIBLE, lambda *_args: window.destroy() or True)
        return window


    def _header(title: str, subtitle: str = "") -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        name = Gtk.Label(label=title, xalign=0)
        name.get_style_context().add_class("pk-app-title")
        box.pack_start(name, False, False, 0)
        if subtitle:
            detail = Gtk.Label(label=subtitle, xalign=0)
            detail.set_line_wrap(True)
            detail.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            detail.get_style_context().add_class("pk-app-muted")
            box.pack_start(detail, False, False, 0)
        box.get_style_context().add_class("pk-app-header")
        return box


    def _button(label: str, callback, *, sensitive: bool = True, tooltip: str = "") -> Gtk.Button:
        item = Gtk.Button(label=label)
        item.set_sensitive(sensitive)
        if tooltip:
            item.set_tooltip_text(tooltip)
        item.connect("clicked", lambda button: _safe_callback(callback, button))
        return item


    def _safe_callback(callback, *args) -> None:
        try:
            callback(*args)
        except ServiceError as exc:
            _message(None, str(exc), error=True)
        except Exception:
            LOG.exception("Native application callback failed")
            _message(None, "The operation failed. See the PK application log for details.", error=True)


    def _message(parent, message: str, *, error: bool = False) -> None:
        dialog = Gtk.MessageDialog(transient_for=parent, modal=True,
                                   message_type=Gtk.MessageType.ERROR if error else Gtk.MessageType.INFO,
                                   buttons=Gtk.ButtonsType.CLOSE, text="PK-OS")
        dialog.format_secondary_text(message)
        dialog.run()
        dialog.destroy()


    def _confirm(parent, message: str) -> bool:
        dialog = Gtk.MessageDialog(transient_for=parent, modal=True,
                                   message_type=Gtk.MessageType.WARNING,
                                   buttons=Gtk.ButtonsType.CANCEL, text="Confirm action")
        dialog.format_secondary_text(message)
        dialog.add_button("Continue", Gtk.ResponseType.ACCEPT)
        answer = dialog.run() == Gtk.ResponseType.ACCEPT
        dialog.destroy()
        return answer


    def _name_dialog(parent, title: str, prompt: str, default: str = "") -> str | None:
        dialog = Gtk.Dialog(title=title, transient_for=parent, flags=Gtk.DialogFlags.MODAL)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Create", Gtk.ResponseType.OK)
        entry = Gtk.Entry()
        entry.set_text(default)
        entry.set_activates_default(True)
        dialog.set_default_response(Gtk.ResponseType.OK)
        area = dialog.get_content_area()
        area.set_spacing(8)
        area.pack_start(Gtk.Label(label=prompt, xalign=0), False, False, 8)
        area.pack_start(entry, False, False, 8)
        dialog.show_all()
        result = entry.get_text() if dialog.run() == Gtk.ResponseType.OK else None
        dialog.destroy()
        return result


    def _text_view(text: str, *, editable: bool = False) -> Gtk.Widget:
        view = Gtk.TextView()
        view.set_editable(editable)
        view.set_cursor_visible(editable)
        view.set_monospace(False)
        view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        view.get_buffer().set_text(text)
        return view


    def _path_selected(model, row) -> Path | None:
        try:
            return Path(model.get_value(row, 4))
        except (TypeError, ValueError):
            return None


    def build_files(app: Gtk.Application) -> Gtk.ApplicationWindow:
        service = FilesService()
        window = _window(app, "PK Files", 1050, 700)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.pack_start(_header("PK Files", "Browse and organize your files"), False, False, 0)
        compact_places = Gtk.ComboBoxText()
        compact_places.set_hexpand(True)
        compact_places.set_no_show_all(True)
        compact_places.set_margin_start(8)
        compact_places.set_margin_end(8)
        root.pack_start(compact_places, False, False, 0)
        compact_place_paths: list[Path] = []
        # Keep navigation controls reachable in three-window tiling. A single
        # horizontal row clips the path and Refresh button below 500 px.
        toolbar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        toolbar.set_border_width(10)
        navigation_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        location_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        current = {"path": service.home, "back": [], "forward": [], "sort": "name", "reverse": False,
                   "hidden": False, "query": "", "clipboard": [], "cut": False, "grid": False, "trash": False}
        address = Gtk.Entry()
        address.set_placeholder_text("Enter a folder path")
        address.set_width_chars(12)
        back = _button("←", lambda _b: navigate_history(-1), tooltip="Back")
        forward = _button("→", lambda _b: navigate_history(1), tooltip="Forward")
        up = _button("↑", lambda _b: navigate(current["path"].parent), tooltip="Up one folder")
        refresh = Gtk.Button()
        refresh.add(Gtk.Image.new_from_icon_name("view-refresh", Gtk.IconSize.BUTTON))
        refresh.set_tooltip_text("Refresh current folder")
        refresh.get_accessible().set_name("Refresh current folder")
        refresh.set_relief(Gtk.ReliefStyle.NONE)
        refresh.set_size_request(28, -1)
        refresh.connect("clicked", lambda _b: refresh_view())
        for item in (back, forward, up):
            navigation_row.pack_start(item, False, False, 0)
        navigation_row.pack_start(refresh, False, False, 0)
        location_row.pack_start(address, True, True, 0)
        toolbar.pack_start(navigation_row, False, False, 0)
        toolbar.pack_start(location_row, False, False, 0)
        root.pack_start(toolbar, False, False, 0)
        breadcrumb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        breadcrumb.set_margin_start(12)
        breadcrumb.set_margin_end(12)
        breadcrumb.set_margin_top(3)
        breadcrumb.set_margin_bottom(3)
        breadcrumb_scroll = Gtk.ScrolledWindow()
        breadcrumb_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        breadcrumb_scroll.add(breadcrumb)
        root.pack_start(breadcrumb_scroll, False, False, 0)
        searchbar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        searchbar.set_border_width(8)
        search = Gtk.SearchEntry()
        search.set_placeholder_text("Search this folder")
        searchbar.pack_start(search, True, True, 0)
        hidden = Gtk.CheckButton(label="Show hidden")
        searchbar.pack_start(hidden, False, False, 0)
        root.pack_start(searchbar, False, False, 0)
        actions = Gtk.FlowBox()
        actions.set_border_width(8)
        actions.set_selection_mode(Gtk.SelectionMode.NONE)
        actions.set_homogeneous(False)
        actions.set_min_children_per_line(1)
        # Two columns keep the action labels readable in narrow tiled windows.
        actions.set_max_children_per_line(2)
        actions.set_row_spacing(4)
        actions.set_column_spacing(5)
        action_scroll = Gtk.ScrolledWindow()
        action_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        action_scroll.set_size_request(-1, 144)
        action_scroll.add(actions)
        action_controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        action_controls.pack_start(action_scroll, True, True, 0)
        compact_actions = Gtk.MenuButton(label="File actions")
        compact_actions.set_tooltip_text("Create, organize, and manage selected files")
        compact_actions.set_no_show_all(True)
        compact_actions.set_margin_start(8)
        compact_actions.set_margin_end(8)
        action_controls.pack_start(compact_actions, True, True, 0)
        root.pack_start(action_controls, False, False, 0)
        sidebar = Gtk.ListBox()
        sidebar.set_selection_mode(Gtk.SelectionMode.NONE)
        side_scroll = Gtk.ScrolledWindow()
        side_scroll.set_size_request(125, -1)
        side_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        side_scroll.add(sidebar)
        model = Gtk.ListStore(str, str, str, str, str, int)
        tree = Gtk.TreeView(model=model)
        tree.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE)
        tree_columns = []
        for title, column, numeric in (("Name", 0, 0), ("Type", 1, 1), ("Size", 2, 5), ("Modified", 3, 3)):
            renderer = Gtk.CellRendererText()
            renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
            view_col = Gtk.TreeViewColumn(title, renderer, text=column)
            view_col.set_resizable(True)
            view_col.set_sort_column_id(numeric)
            minimums = {0: 110, 1: 62, 2: 72, 3: 128}
            view_col.set_min_width(minimums[column])
            view_col.set_expand(column == 0)
            tree.append_column(view_col)
            tree_columns.append(view_col)
        # Preserve the combined minimum column width inside the scroller so a
        # narrow tiled window gets a real horizontal adjustment and scrollbar.
        tree.set_size_request(372, -1)
        tree.set_tooltip_column(4)
        icon_view = Gtk.IconView(model=model)
        icon_view.set_text_column(0)
        icon_view.set_item_width(130)
        icon_view.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
        stack = Gtk.Stack()
        tree_scroll = Gtk.ScrolledWindow()
        tree_scroll.set_policy(Gtk.PolicyType.ALWAYS, Gtk.PolicyType.AUTOMATIC)
        tree_scroll.add(tree)
        grid_scroll = Gtk.ScrolledWindow()
        grid_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        grid_scroll.add(icon_view)
        stack.add_named(tree_scroll, "list")
        stack.add_named(grid_scroll, "grid")
        content = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        content.pack1(side_scroll, False, False)
        content.pack2(stack, True, False)
        root.pack_start(content, True, True, 0)
        status = Gtk.Label(xalign=0)
        status.set_margin_top(8)
        status.set_margin_bottom(8)
        status.set_margin_start(8)
        status.set_margin_end(8)
        status.get_style_context().add_class("pk-app-muted")
        root.pack_start(status, False, False, 0)
        window.add(root)

        def selected_paths() -> list[Path]:
            if current["grid"]:
                return [Path(model.get_value(iterator, 4)) for tree_path in icon_view.get_selected_items()
                        if (iterator := model.get_iter(tree_path))]
            selected_model, paths = tree.get_selection().get_selected_rows()
            return [Path(selected_model.get_value(row, 4)) for path in paths
                    if (row := selected_model.get_iter(path))]

        def navigate(path: Path, *, history: bool = True) -> None:
            target = service.canonical(path, must_exist=True)
            if not target.is_dir():
                raise ServiceError("The selected path is not a folder")
            if history and target != current["path"]:
                current["back"].append(current["path"])
                current["forward"].clear()
            current["path"] = target
            current["query"] = ""
            search.set_text("")
            address.set_text(str(target))
            for child in breadcrumb.get_children():
                breadcrumb.remove(child)
            chain = list(reversed((target, *target.parents)))
            for item in chain:
                button = Gtk.Button(label=item.name or "/")
                button.set_relief(Gtk.ReliefStyle.NONE)
                button.connect("clicked", lambda _b, path=item: _safe_callback(navigate, path))
                breadcrumb.pack_start(button, False, False, 0)
                if item != target:
                    breadcrumb.pack_start(Gtk.Label(label="/"), False, False, 0)
            refresh_view()

        def navigate_history(direction: int) -> None:
            source = "back" if direction < 0 else "forward"
            target_stack = current[source]
            if not target_stack:
                return
            other = "forward" if direction < 0 else "back"
            current[other].append(current["path"])
            navigate(target_stack.pop(), history=False)

        def refresh_view(*_args) -> None:
            model.clear()
            try:
                query = current["query"]
                if query:
                    items = []
                    for path in service.search(current["path"], query, show_hidden=current["hidden"]):
                        try:
                            info = path.lstat()
                            is_dir = path.is_dir() and not path.is_symlink()
                            items.append((path, info, is_dir))
                        except OSError:
                            continue
                else:
                    entries = service.list_directory(current["path"], show_hidden=current["hidden"],
                                                     sort_by=current["sort"], reverse=current["reverse"])
                    items = [(entry.path, entry, entry.kind == "Folder") for entry in entries]
                for path, info, is_dir in items:
                    size = info.size if hasattr(info, "size") else info.st_size
                    modified = info.modified if hasattr(info, "modified") else info.st_mtime
                    kind = info.kind if hasattr(info, "kind") else ("Folder" if is_dir else "File")
                    model.append([path.name, kind, _format_bytes(size) if not is_dir else "—",
                                  time.strftime("%Y-%m-%d %H:%M", time.localtime(modified)), str(path), size])
                status.set_text(f"{len(items)} items · {current['path']}")
            except (OSError, ServiceError) as exc:
                status.set_text(str(exc))
                _message(window, str(exc), error=True)

        def _open_path(path: Path) -> None:
            if path.is_dir() and not path.is_symlink():
                navigate(path)
                return
            try:
                Gio.AppInfo.launch_default_for_uri(path.as_uri(), None)
            except GLib.Error as exc:
                raise ServiceError(f"No installed application can open this file: {exc.message}") from exc

        def row_activated(_view, path, _column=None) -> None:
            iterator = model.get_iter(path)
            selected = Path(model.get_value(iterator, 4))
            _safe_callback(_open_path, selected)

        def icon_activated(_view, path) -> None:
            iterator = model.get_iter(path)
            _safe_callback(_open_path, Path(model.get_value(iterator, 4)))

        tree.connect("row-activated", row_activated)
        icon_view.connect("item-activated", icon_activated)
        address.connect("activate", lambda widget: _safe_callback(navigate, Path(widget.get_text())))
        search.connect("search-changed", lambda widget: (current.update(query=widget.get_text()), refresh_view()))
        hidden.connect("toggled", lambda widget: (current.update(hidden=widget.get_active()), refresh_view()))
        tree.connect("button-press-event", lambda _v, event: _file_context(event, selected_paths, window,
                    service, current, refresh_view) if event.button == 3 else False)
        action_definitions = []
        def add_action(label: str, callback, tooltip: str = "") -> None:
            action_definitions.append((label, callback, tooltip))

        def create(folder: bool) -> None:
            name = _name_dialog(window, "New folder" if folder else "New file", "Name")
            if name is None:
                return
            (service.create_folder if folder else service.create_file)(current["path"], name)
            refresh_view()

        def rename_selected(_button=None) -> None:
            paths = selected_paths()
            if len(paths) != 1:
                raise ServiceError("Select one item to rename")
            name = _name_dialog(window, "Rename", "New name", paths[0].name)
            if name is not None:
                service.rename(paths[0], name)
                refresh_view()

        def clipboard(copying: bool, _button=None) -> None:
            paths = selected_paths()
            if not paths:
                raise ServiceError("Select one or more items first")
            current["clipboard"], current["cut"] = paths, not copying
            status.set_text(f"{len(paths)} item(s) {'copied' if copying else 'cut'}")

        def paste(_button=None) -> None:
            paths = current["clipboard"]
            if not paths:
                raise ServiceError("The PK Files clipboard is empty")
            for path in paths:
                if current["cut"]:
                    service.move(path, current["path"])
                else:
                    service.copy(path, current["path"])
            if current["cut"]:
                current["clipboard"] = []
            refresh_view()

        def delete_selected(to_trash: bool = True) -> None:
            paths = selected_paths()
            if not paths:
                raise ServiceError("Select one or more items first")
            action = "move to Trash" if to_trash else "permanently delete"
            if not _confirm(window, f"{action.title()} {len(paths)} selected item(s)?"):
                return
            for path in paths:
                service.trash(path) if to_trash else service.delete(path)
            refresh_view()

        def properties(_button=None) -> None:
            paths = selected_paths()
            if len(paths) != 1:
                raise ServiceError("Select one item to view its properties")
            data = service.properties(paths[0])
            _message(window, "\n".join(f"{key}: {value}" for key, value in data.items()))

        def toggle_view(_button=None) -> None:
            current["grid"] = not current["grid"]
            stack.set_visible_child_name("grid" if current["grid"] else "list")

        def show_trash(_button=None) -> None:
            trash = service.data_home / "Trash" / "files"
            trash.mkdir(parents=True, exist_ok=True)
            current["trash"] = True
            navigate(trash)

        def restore(_button=None) -> None:
            paths = selected_paths()
            if len(paths) != 1:
                raise ServiceError("Select one trashed item to restore")
            target = service.restore_from_trash(paths[0].name)
            status.set_text(f"Restored to {target}")
            refresh_view()

        add_action("New folder", lambda _b: create(True))
        add_action("New file", lambda _b: create(False))
        add_action("Rename", rename_selected)
        add_action("Copy", lambda b: clipboard(True, b))
        add_action("Cut", lambda b: clipboard(False, b))
        add_action("Paste", paste)
        add_action("Duplicate", lambda _b: [service.duplicate(p) for p in selected_paths()] and refresh_view())
        add_action("Move to Trash", lambda _b: delete_selected(True))
        add_action("Permanently delete", lambda _b: delete_selected(False))
        add_action("Restore", restore)
        add_action("Properties", properties)
        add_action("Grid / List", toggle_view)
        add_action("Trash", show_trash)
        for label, callback, tooltip in action_definitions[:4]:
            actions.add(_button(label, callback, tooltip=tooltip))
        more_menu = Gtk.Menu()
        for label, callback, _tooltip in action_definitions[4:]:
            menu_item = Gtk.MenuItem(label=label)
            menu_item.connect("activate", lambda _item, cb=callback: _safe_callback(cb, None))
            more_menu.append(menu_item)
        more_menu.show_all()
        more_actions = Gtk.MenuButton(label="More actions")
        more_actions.set_popup(more_menu)
        more_actions.set_tooltip_text("More file actions")
        actions.add(more_actions)
        compact_menu = Gtk.Menu()
        for label, callback, _tooltip in action_definitions:
            menu_item = Gtk.MenuItem(label=label)
            menu_item.connect("activate", lambda _item, cb=callback: _safe_callback(cb, None))
            compact_menu.append(menu_item)
        compact_menu.show_all()
        compact_actions.set_popup(compact_menu)
        for label, place in service.places():
            compact_places.append_text(label)
            compact_place_paths.append(place)
            item = Gtk.ListBoxRow()
            button = Gtk.Button(label=label)
            button.set_relief(Gtk.ReliefStyle.NONE)
            button.connect("clicked", lambda _b, path=place: _safe_callback(navigate, path))
            item.add(button)
            sidebar.add(item)
        root_row = Gtk.ListBoxRow()
        compact_places.append_text("Filesystem")
        compact_place_paths.append(Path("/"))
        root_button = Gtk.Button(label="Filesystem")
        root_button.set_relief(Gtk.ReliefStyle.NONE)
        root_button.connect("clicked", lambda _b: _safe_callback(navigate, Path("/")))
        root_row.add(root_button)
        sidebar.add(root_row)
        try:
            volume_rows = PKServiceClient().storage_state().get("mounts", [])
        except ServiceError as exc:
            LOG.warning("Storage service unavailable for Files volume list: %s", exc)
            volume_rows = []
        for volume in volume_rows:
            mount, fs_type = str(volume["mount"]), str(volume["type"])
            if mount == "/":
                continue
            compact_places.append_text(f"{Path(mount).name or mount} · {fs_type}")
            compact_place_paths.append(Path(mount))
            row = Gtk.ListBoxRow()
            button = Gtk.Button(label=f"{Path(mount).name or mount} · {fs_type}")
            button.set_relief(Gtk.ReliefStyle.NONE)
            button.connect("clicked", lambda _b, path=Path(mount): _safe_callback(navigate, path))
            row.add(button)
            sidebar.add(row)
        window.connect("key-press-event", lambda _w, event: _files_shortcut(
            event, refresh_view, navigate_history, lambda: navigate(current["path"].parent),
            clipboard, paste, rename_selected, lambda: delete_selected(True),
            lambda: delete_selected(False)))
        compact_places.connect("changed", lambda widget: _safe_callback(
            navigate, compact_place_paths[widget.get_active()])
            if 0 <= widget.get_active() < len(compact_place_paths) else None)
        compact_places.set_active(0)
        def adapt_files(_widget, allocation) -> None:
            narrow = allocation.width < 690
            menu_only = allocation.width < 500
            compact_table = allocation.width < 300
            if narrow:
                side_scroll.hide()
                compact_places.show()
            else:
                compact_places.hide()
                side_scroll.show()
            if menu_only:
                action_scroll.hide()
                compact_actions.show()
            else:
                compact_actions.hide()
                action_scroll.show()
            # Keep table columns within a three-way tile; lower-priority
            # metadata columns return as the pane grows.
            tree_columns[-1].set_visible(not menu_only)
            tree_columns[2].set_visible(not compact_table)
        window.connect("size-allocate", adapt_files)
        navigate(service.home, history=False)
        sidebar.show_all()
        return window


    def _format_bytes(size: int) -> str:
        value = float(size)
        for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
            if value < 1024 or unit == "TiB":
                return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
            value /= 1024
        return f"{size} B"


    def _files_shortcut(event, refresh, history, up, clipboard, paste,
                        rename=None, move_to_trash=None, permanent_delete=None):
        state = event.state & Gtk.accelerator_get_default_mod_mask()
        if state & Gdk.ModifierType.CONTROL_MASK:
            key = Gdk.keyval_name(event.keyval).lower()
            if key == "r":
                refresh()
                return True
            if key == "c":
                clipboard(True)
                return True
            if key == "x":
                clipboard(False)
                return True
            if key == "v":
                paste()
                return True
        if event.keyval == Gdk.KEY_F2 and rename:
            rename()
            return True
        if event.keyval == Gdk.KEY_Delete and state & Gdk.ModifierType.SHIFT_MASK and permanent_delete:
            permanent_delete()
            return True
        if event.keyval == Gdk.KEY_Delete and move_to_trash:
            move_to_trash()
            return True
        if event.keyval == Gdk.KEY_BackSpace:
            up()
            return True
        if state & Gdk.ModifierType.MOD1_MASK and event.keyval in (Gdk.KEY_Left, Gdk.KEY_Right):
            history(-1 if event.keyval == Gdk.KEY_Left else 1)
            return True
        return False


    def _file_context(event, selected_paths, parent, service, state, refresh):
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return False
        paths = selected_paths()
        if not paths:
            return False
        menu = Gtk.Menu()
        for label, callback in (("Open", lambda: Gio.AppInfo.launch_default_for_uri(paths[0].as_uri(), None)),
                                ("Rename…", lambda: _message(parent, "Use Rename after selecting one item")),
                                ("Copy", lambda: state.update(clipboard=paths, cut=False)),
                                ("Move to Trash…", lambda: (_confirm(parent, f"Move {len(paths)} item(s) to Trash?") and [service.trash(p) for p in paths], refresh()))):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", lambda _i, action=callback: _safe_callback(action))
            menu.append(item)
        menu.show_all()
        menu.popup_at_pointer(event)
        return True


    def build_settings(app: Gtk.Application) -> Gtk.ApplicationWindow:
        window = _window(app, "PK Settings", 980, 680)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.pack_start(_header("PK Settings", "System preferences and device state"), False, False, 0)
        nav_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        nav_row.set_border_width(8)
        page_picker = Gtk.ComboBoxText()
        page_picker.set_hexpand(True)
        page_picker.set_no_show_all(True)
        refresh_page = _button("Refresh state", lambda _b: show_page(current_page["name"]))
        nav_row.pack_start(page_picker, True, True, 0)
        nav_row.pack_start(refresh_page, False, False, 0)
        outer.pack_start(nav_row, False, False, 0)
        body = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        sidebar = Gtk.ListBox()
        sidebar.set_selection_mode(Gtk.SelectionMode.SINGLE)
        sidebar.set_size_request(145, -1)
        sidebar_scroller = Gtk.ScrolledWindow()
        sidebar_scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sidebar_scroller.set_size_request(145, -1)
        sidebar_scroller.add(sidebar)
        body.pack1(sidebar_scroller, False, False)
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        body.pack2(scroller, True, False)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        content.set_border_width(12)
        scroller.add(content)
        outer.pack_start(body, True, True, 0)
        window.add(outer)
        services = PKServiceClient()
        pages: dict[str, callable] = {}
        current_page = {"name": "Appearance"}
        picker_sync = {"active": False}

        def clear() -> None:
            for child in content.get_children():
                content.remove(child)

        def section(title: str, detail: str = "") -> None:
            label = Gtk.Label(label=title, xalign=0)
            label.get_style_context().add_class("pk-app-title")
            content.pack_start(label, False, False, 0)
            if detail:
                text = Gtk.Label(label=detail, xalign=0)
                text.set_line_wrap(True)
                text.get_style_context().add_class("pk-app-muted")
                content.pack_start(text, False, False, 0)

        def plain_page(name: str, message: str) -> None:
            section(name, message)

        def add_page(name: str, draw) -> None:
            pages[name] = draw
            page_picker.append_text(name)
            row = Gtk.ListBoxRow()
            label = Gtk.Label(label=name, xalign=0)
            label.set_line_wrap(True)
            label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            label.set_margin_start(7)
            label.set_margin_end(7)
            label.set_margin_top(5)
            label.set_margin_bottom(5)
            button = Gtk.Button()
            button.add(label)
            button.set_relief(Gtk.ReliefStyle.NONE)
            button.set_halign(Gtk.Align.FILL)
            button.connect("clicked", lambda _b, page=name: show_page(page))
            row.add(button)
            sidebar.add(row)

        def show_page(name: str) -> None:
            current_page["name"] = name
            picker_sync["active"] = True
            page_picker.set_active(list(pages).index(name))
            picker_sync["active"] = False
            clear()
            try:
                pages[name]()
            except Exception:
                LOG.exception("Could not render settings page %s", name)
                plain_page(name, "This settings backend could not be read.")
            content.show_all()

        def appearance() -> None:
            from shell.src.ui.desktop_surface import load_preferences, save_preferences, write_sway_theme, write_wofi_theme
            section("Appearance", "The PK theme preference is saved for the next session as well.")
            prefs = load_preferences()
            current = prefs.get("theme", "dark")
            compact = window.get_allocated_width() < 360
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if compact else Gtk.Orientation.HORIZONTAL, spacing=8)
            theme_label = Gtk.Label(label=f"Current theme: {current.title()}", xalign=0)
            theme_label.set_line_wrap(True)
            row.pack_start(theme_label, False, False, 0)
            for theme in ("dark", "light"):
                def apply(_b, choice=theme):
                    state = load_preferences()
                    state["theme"] = choice
                    save_preferences(state)
                    write_sway_theme(choice)
                    write_wofi_theme(choice)
                    if shutil.which("swaymsg"):
                        result = __import__("subprocess").run(["swaymsg", "reload"], capture_output=True, text=True)
                        if result.returncode:
                            raise ServiceError(result.stderr.strip() or "Sway refused the theme reload")
                    _message(window, f"Saved the {choice} theme. Reopen Settings to refresh its colors.")
                    show_page("Appearance")
                row.pack_start(_button(theme.title(), apply, sensitive=theme != current), False, False, 0)
            content.pack_start(row, False, False, 0)

        def display() -> None:
            available, report = services.display_outputs()
            section("Display", report)
            if available:
                output_match = re.search(r"(?m)^([^\n\s]+)(?:\s|$)", report)
                output = output_match.group(1) if output_match else ""
                mode_values = list(dict.fromkeys(re.findall(r"(?m)^\s+(\d+x\d+)(?:\s+px|@)", report)))
                if output and mode_values:
                    section("Resolution", "Changes apply to the current Wayland session.")
                    modes = Gtk.ComboBoxText()
                    for mode in mode_values:
                        modes.append_text(mode)
                    modes.set_active(0)
                    content.pack_start(modes, False, False, 0)
                    content.pack_start(_button("Apply resolution", lambda _b: services.set_display_mode(output, modes.get_active_text())
                                               if modes.get_active_text() else None), False, False, 0)
                if output:
                    scale_row = Gtk.Box(spacing=8)
                    scales = Gtk.ComboBoxText()
                    scale_values = (0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0)
                    for value in scale_values:
                        scales.append_text(f"{value:g}×")
                    active_scale = re.search(r"(?m)^\s*Scale:\s*([0-9.]+)", report)
                    selected = float(active_scale.group(1)) if active_scale else 1.0
                    scales.set_active(scale_values.index(selected) if selected in scale_values else 1)
                    scale_row.pack_start(scales, False, False, 0)
                    scale_row.pack_start(_button("Apply scale", lambda _b: services.set_display_scale(
                        output, scale_values[max(0, scales.get_active())])), False, False, 0)
                    content.pack_start(scale_row, False, False, 0)
            brightness = services.brightness_state()
            if brightness.get("available"):
                section("Brightness", f"Current: {brightness['percent']}%")
                scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
                scale.set_value(int(brightness["percent"]))
                scale.connect("value-changed", lambda widget: _safe_callback(services.set_brightness, int(widget.get_value())))
                content.pack_start(scale, False, False, 0)
            else:
                section("Brightness", str(brightness.get("message")))
            if not available:
                section("Display modes", "Resolution and scale controls are disabled because no supported Wayland output backend is available.")

        def network() -> None:
            state = services.network_state()
            section("Network", str(state.get("devices", state.get("message", "Unavailable"))))
            if state.get("available") and not state.get("wifi_available"):
                section("Wi-Fi radio", "Unavailable because no wireless adapter is present.")
            elif state.get("available"):
                enabled = state.get("wifi_enabled")
                toggle = Gtk.CheckButton(label="Wi-Fi radio enabled")
                toggle.set_active(bool(enabled))
                toggle.set_sensitive(enabled is not None)
                toggle.connect("toggled", lambda widget: (_safe_callback(services.set_wifi, widget.get_active()), show_page("Network")))
                content.pack_start(toggle, False, False, 0)

        def sound() -> None:
            state = services.audio_state()
            if not state.get("available"):
                section("Sound", str(state.get("message")))
                return
            section("Sound", "Device and default output state are read from PipeWire/WirePlumber.")
            if state.get("devices"):
                section("Audio devices", str(state["devices"]))
            for title, direction, key in (("Default output", "output", "outputs"),
                                          ("Default input", "input", "inputs")):
                devices = state.get(key, [])
                if not devices:
                    continue
                selector = Gtk.ComboBoxText()
                for device in devices:
                    selector.append(str(device["id"]), str(device["name"]))
                    if device.get("default"):
                        selector.set_active_id(str(device["id"]))
                if selector.get_active_id() is None:
                    selector.set_active(0)
                content.pack_start(selector, False, False, 0)
                content.pack_start(_button(f"Set {title.lower()}", lambda _b, combo=selector, kind=direction:
                                            (_safe_callback(services.select_audio_device, kind,
                                                            int(combo.get_active_id() or 0)), show_page("Sound"))),
                                   False, False, 0)
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 150, 1)
            match = re.search(r"Volume:\s*([0-9.]+)", str(state.get("volume", "")))
            scale.set_value(float(match.group(1)) * 100 if match else 0)
            value = Gtk.Label(label=str(state.get("volume")), xalign=0)
            def set_volume(widget):
                try:
                    value.set_text(services.set_volume(widget.get_value() / 100))
                except ServiceError as exc:
                    value.set_text(f"Could not change volume: {exc}")
                    _message(window, str(exc), error=True)
            scale.connect("value-changed", set_volume)
            content.pack_start(scale, False, False, 0)
            content.pack_start(value, False, False, 0)
            if state.get("microphone_available"):
                mic = Gtk.CheckButton(label="Microphone muted")
                mic.set_active(bool(state.get("microphone_muted")))
                mic.connect("toggled", lambda _widget: (_safe_callback(services.toggle_microphone), show_page("Sound")))
                content.pack_start(mic, False, False, 0)
            else:
                section("Microphone", "No default input device is available")

        def microphone() -> None:
            state = services.audio_state()
            section("Microphone and privacy", "Microphone mute uses the PipeWire default source.")
            if state.get("microphone_available"):
                mic = Gtk.CheckButton(label="Microphone muted")
                mic.set_active(bool(state.get("microphone_muted")))
                mic.connect("toggled", lambda _widget: (_safe_callback(services.toggle_microphone), show_page("Microphone and privacy")))
                content.pack_start(mic, False, False, 0)
            else:
                section("Microphone", "No default source or PipeWire service is available")

        def bluetooth() -> None:
            state = services.bluetooth_state()
            section("Bluetooth and peripherals", str(state.get("message", "Controller state unavailable")))
            if state.get("available"):
                toggle = Gtk.CheckButton(label="Bluetooth powered")
                toggle.set_active(bool(state.get("powered")))
                toggle.connect("toggled", lambda widget: (_safe_callback(services.set_bluetooth, widget.get_active()), show_page("Bluetooth and peripherals")))
                content.pack_start(toggle, False, False, 0)

        def power() -> None:
            section("Power", services.power_state())
            section("Battery saver and suspend", "No configurable power-management backend is available. Unsupported actions are disabled.")

        def notifications() -> None:
            dnd = services.dnd_state()
            if dnd is None:
                section("Notifications", "Mako notification service is unavailable")
                return
            toggle = Gtk.CheckButton(label="Do not disturb")
            toggle.set_active(dnd)
            toggle.connect("toggled", lambda widget: (_safe_callback(services.set_dnd, widget.get_active()), show_page("Notifications")))
            content.pack_start(toggle, False, False, 0)
            section("Notification history", "Active notifications and history are managed by Mako.")

        def keyboard() -> None:
            state = services.input_devices()
            section("Keyboard and shortcuts", "Read-only input devices from Sway IPC. Configuration editing is not supported yet.")
            content.pack_start(_text_view(state), True, True, 0)

        def mouse() -> None:
            state = services.input_devices()
            section("Mouse and touchpad", "Read-only input devices from Sway IPC. Unsupported device controls are not shown as active.")
            content.pack_start(_text_view(state), True, True, 0)

        def users() -> None:
            user = services.current_user()
            accounts = services.account_list()
            sessions = services.user_sessions()
            section("Users and security",
                    f"Current user: {user.get('username', 'Unavailable')} · UID {user.get('uid', 'Unavailable')}\n"
                    f"Groups: {', '.join(user.get('groups', [])) or 'Unavailable'}\n"
                    "Password authentication and account administration remain with the guest OS; PK Settings does not handle credentials.")
            names = ", ".join(f"{entry.get('username')} (UID {entry.get('uid')})" for entry in accounts)
            section("Regular local accounts", names or "No regular local accounts reported")
            active = ", ".join(str(entry.get("session_id")) for entry in sessions.get("sessions", []))
            section("Active logind sessions", active or str(sessions.get("message") or "No active user sessions reported"))

        def storage() -> None:
            rows = services.storage_state()
            section("Storage", str(rows.get("message") or "Mounted filesystems and block devices reported by the PK service"))
            if not rows.get("mounts"):
                section("Volumes", "No readable mounted volumes were found")
            for row in rows.get("mounts", []):
                section(str(row["mount"]), f"{row['device']} · {row['type']} · {_format_bytes(row['used'])} used of {_format_bytes(row['total'])}")
            for device in rows.get("devices", []):
                if device.get("type") in ("disk", "part", "rom"):
                    details = " · ".join(str(device.get(key)) for key in
                                         ("type", "size", "model", "tran", "fstype", "label") if device.get(key))
                    section(str(device.get("name") or "Block device"), details or "Device properties unavailable")
                    removable = device.get("removable") is True or device.get("rm") is True or str(device.get("tran") or "").lower() == "usb"
                    device_uuid = device.get("uuid")
                    if removable and device_uuid:
                        mounted = bool(device.get("mountpoints"))
                        action = "Unmount removable device" if mounted else "Mount removable device"
                        callback = services.unmount_removable if mounted else services.mount_removable
                        content.pack_start(_button(action, lambda _b, uid=str(device_uuid), cb=callback:
                                                   (_safe_callback(cb, uid), show_page("Storage"))), False, False, 0)

        def about() -> None:
            section("About PK-OS", "System values are read through the PK OS service broker from the running guest.")
            for key, value in services.about_state().items():
                section(key, value)
            memory = services.memory()
            section("Memory", SystemService._memory_label(memory.get("used_kib"), memory.get("total_kib")))
            for key, value in services.hardware().items():
                section(key, value)
            section("PK service diagnostics", json.dumps(services.diagnostics(), indent=2, sort_keys=True))

        for page, draw in (("Appearance", appearance), ("Display", display), ("Network", network),
                           ("Sound", sound), ("Microphone and privacy", microphone),
                           ("Bluetooth and peripherals", bluetooth), ("Power", power),
                           ("Notifications", notifications), ("Keyboard and shortcuts", keyboard),
                           ("Mouse and touchpad", mouse), ("Users and security", users),
                           ("Storage", storage), ("About PK-OS", about)):
            add_page(page, draw)
        page_picker.connect("changed", lambda widget: show_page(widget.get_active_text())
                            if not picker_sync["active"] and widget.get_active_text() in pages else None)
        def adapt_settings(_widget, allocation) -> None:
            compact = allocation.width < 760
            nav_row.set_orientation(Gtk.Orientation.VERTICAL if compact else Gtk.Orientation.HORIZONTAL)
            if compact:
                sidebar_scroller.hide()
                page_picker.show()
            else:
                page_picker.hide()
                sidebar_scroller.show()
        window.connect("size-allocate", adapt_settings)
        sidebar.show_all()
        show_page("Appearance")
        return window


    def build_monitor(app: Gtk.Application) -> Gtk.ApplicationWindow:
        service = SystemService()
        window = _window(app, "PK System Monitor", 1000, 700)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.pack_start(_header("PK System Monitor", "Live measurements from the guest kernel"), False, False, 0)
        notebook = Gtk.Notebook()
        notebook.set_scrollable(True)
        root.pack_start(notebook, True, True, 0)
        window.add(root)
        overview = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        overview.set_border_width(18)
        labels: dict[str, Gtk.Label] = {}
        for metric in ("CPU", "Memory", "Swap", "Uptime", "Load average", "Root filesystem"):
            row = Gtk.Box(spacing=14)
            label = Gtk.Label(label=metric, xalign=0)
            label.set_width_chars(12)
            value = Gtk.Label(label="Reading…", xalign=0)
            value.set_line_wrap(True)
            value.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            labels[metric] = value
            row.pack_start(label, False, False, 0)
            row.pack_start(value, True, True, 0)
            overview.pack_start(row, False, False, 0)
        notebook.append_page(overview, Gtk.Label(label="Overview"))
        store = Gtk.ListStore(str, int, str, str, float, str, int)
        tree = Gtk.TreeView(model=store)
        for title, col in (("Process", 0), ("PID", 1), ("User", 2), ("State", 3), ("CPU %", 4), ("Memory KiB", 6), ("Command", 5)):
            renderer = Gtk.CellRendererText()
            renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
            view_col = Gtk.TreeViewColumn(title, renderer, text=col)
            view_col.set_resizable(True)
            view_col.set_sort_column_id(col)
            minimums = {0: 120, 1: 52, 2: 70, 3: 48, 4: 65, 6: 90, 5: 150}
            view_col.set_min_width(minimums[col])
            view_col.set_expand(col == 0)
            tree.append_column(view_col)
        tree.get_selection().set_mode(Gtk.SelectionMode.SINGLE)
        tree.connect("row-activated", lambda view, path, _column: show_process_details(view, path, window))
        proc_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        proc_page.set_border_width(12)
        controls = Gtk.FlowBox()
        controls.set_selection_mode(Gtk.SelectionMode.NONE)
        controls.set_homogeneous(False)
        controls.set_min_children_per_line(1)
        controls.set_max_children_per_line(3)
        controls.set_column_spacing(6)
        controls.set_row_spacing(4)
        process_search = Gtk.SearchEntry()
        process_search.set_placeholder_text("Filter processes")
        process_search.set_size_request(150, -1)
        controls.add(process_search)
        refresh = _button("Refresh now", lambda _b: refresh_all())
        terminate = _button("Request graceful exit", lambda _b: terminate_selected())
        controls.add(refresh)
        controls.add(terminate)
        proc_page.pack_start(controls, False, False, 0)
        scroller = Gtk.ScrolledWindow()
        # Process and package models can exceed a tiled window's width; keep
        # all columns reachable through a visible horizontal scrollbar.
        scroller.set_policy(Gtk.PolicyType.ALWAYS, Gtk.PolicyType.AUTOMATIC)
        filtered = store.filter_new()
        filter_query = {"text": ""}
        filtered.set_visible_func(lambda model, row, _data: filter_query["text"] in " ".join(
            str(model.get_value(row, col)).casefold() for col in (0, 1, 2, 3, 5)))
        tree.set_model(filtered)
        process_search.connect("search-changed", lambda widget: (filter_query.update(text=widget.get_text().casefold()), filtered.refilter()))
        scroller.add(tree)
        proc_page.pack_start(scroller, True, True, 0)
        note = Gtk.Label(label="Terminate sends SIGTERM only to a process owned by this user. No forced kill is performed.", xalign=0)
        note.get_style_context().add_class("pk-app-muted")
        proc_page.pack_start(note, False, False, 0)
        notebook.append_page(proc_page, Gtk.Label(label="Processes"))
        filesystems = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        filesystems.set_border_width(14)
        fs_text = Gtk.Label(xalign=0, yalign=0)
        fs_text.set_selectable(True)
        fs_text.set_line_wrap(True)
        fs_text.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        filesystems.pack_start(fs_text, True, True, 0)
        notebook.append_page(filesystems, Gtk.Label(label="Filesystems"))
        network_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        network_page.set_border_width(14)
        network_text = Gtk.Label(xalign=0, yalign=0)
        network_text.set_selectable(True)
        network_text.set_line_wrap(True)
        network_text.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        network_page.pack_start(network_text, True, True, 0)
        notebook.append_page(network_page, Gtk.Label(label="Network"))
        hardware_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        hardware_page.set_border_width(14)
        hardware_text = Gtk.Label(xalign=0, yalign=0)
        hardware_text.set_selectable(True)
        hardware_text.set_line_wrap(True)
        hardware_text.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        hardware_page.pack_start(hardware_text, True, True, 0)
        notebook.append_page(hardware_page, Gtk.Label(label="Hardware"))

        def refresh_all() -> None:
            metrics = PKServiceClient().overview()
            for key, value in metrics.items():
                labels[key].set_text(value)
            store.clear()
            for proc in sorted(service.processes(), key=lambda row: row.cpu_percent, reverse=True):
                store.append([proc.name, proc.pid, proc.user, proc.state, proc.cpu_percent, proc.command, proc.memory_kib])
            storage = PKServiceClient().storage_state()
            fs_text.set_text("\n".join(f"{item['mount']}  {item['used'] // (1024**2)} / {item['total'] // (1024**2)} MiB  ({item['type']})"
                                        for item in storage.get("mounts", [])) or "Filesystem usage unavailable")
            rates = service.network_rates()
            network_text.set_text("\n".join(f"{name}: receive {_format_bytes(int(rx))}/s · transmit {_format_bytes(int(tx))}/s"
                                              for name, (rx, tx) in rates.items()) or "No active non-loopback network interfaces reported")
            hardware_text.set_text("\n".join(f"{key}: {value}" for key, value in PKServiceClient().hardware().items()))

        def show_process_details(view, path, parent) -> None:
            visible_model = view.get_model()
            visible_iter = visible_model.get_iter(path)
            iterator = visible_model.convert_iter_to_child_iter(visible_iter)
            process_model = visible_model.get_model()
            details = (f"Name: {process_model.get_value(iterator, 0)}\n"
                       f"PID: {process_model.get_value(iterator, 1)}\n"
                       f"User: {process_model.get_value(iterator, 2)}\n"
                       f"State: {process_model.get_value(iterator, 3)}\n"
                       f"CPU: {process_model.get_value(iterator, 4)}%\n"
                       f"Memory: {process_model.get_value(iterator, 6)} KiB\n"
                       f"Command: {process_model.get_value(iterator, 5)}")
            _message(parent, details)

        def terminate_selected() -> None:
            selection = tree.get_selection()
            selected_model, row = selection.get_selected()
            if row is None:
                raise ServiceError("Select a process first")
            model = selected_model.get_model()
            child_iter = selected_model.convert_iter_to_child_iter(row)
            pid = int(model.get_value(child_iter, 1))
            name = model.get_value(child_iter, 0)
            if _confirm(window, f"Send SIGTERM to {name} (PID {pid})? Processes owned by another user and critical processes are protected."):
                service.terminate_user_process(pid)
                GLib.timeout_add(250, lambda: (refresh_all(), False)[1])

        refresh_all()
        GLib.timeout_add_seconds(2, lambda: (refresh_all(), True)[1])
        return window


    def build_store(app: Gtk.Application) -> Gtk.ApplicationWindow:
        service = PackageService()
        window = _window(app, "PK Store", 1000, 680)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        root.pack_start(_header("PK Store", "Explore installed software and configured APT repositories"), False, False, 0)
        search = Gtk.SearchEntry()
        search.set_placeholder_text("Search package names and descriptions")
        search.set_margin_start(12)
        search.set_margin_end(12)
        root.pack_start(search, False, False, 0)
        notice = Gtk.Label(label="Package changes are disabled. Preview runs are read-only; no privileged helper is installed.", xalign=0)
        notice.set_line_wrap(True)
        notice.set_margin_start(12)
        notice.set_margin_end(12)
        notice.get_style_context().add_class("pk-app-muted")
        root.pack_start(notice, False, False, 0)
        actions = Gtk.FlowBox()
        actions.set_border_width(8)
        actions.set_selection_mode(Gtk.SelectionMode.NONE)
        actions.set_homogeneous(False)
        actions.set_min_children_per_line(1)
        actions.set_max_children_per_line(3)
        actions.set_row_spacing(4)
        actions.set_column_spacing(6)
        installed_only = Gtk.CheckButton(label="Installed packages")
        installed_only.set_active(True)
        actions.add(installed_only)
        refresh = _button("Search", lambda _b: update())
        actions.add(refresh)
        root.pack_start(actions, False, False, 0)
        model = Gtk.ListStore(str, str, str, str, str)
        tree = Gtk.TreeView(model=model)
        for title, col in (("Package", 0), ("Version", 1), ("Installed", 2), ("Description", 3), ("Source", 4)):
            cell = Gtk.CellRendererText()
            cell.set_property("ellipsize", Pango.EllipsizeMode.END)
            view = Gtk.TreeViewColumn(title, cell, text=col)
            view.set_resizable(True)
            view.set_sort_column_id(col)
            minimums = {0: 118, 1: 82, 2: 66, 3: 180, 4: 140}
            view.set_min_width(minimums[col])
            view.set_expand(col in (0, 3))
            tree.append_column(view)
        scroll = Gtk.ScrolledWindow()
        scroll.set_border_width(8)
        scroll.set_policy(Gtk.PolicyType.ALWAYS, Gtk.PolicyType.AUTOMATIC)
        scroll.add(tree)
        root.pack_start(scroll, True, True, 0)
        footer = Gtk.FlowBox()
        footer.set_border_width(8)
        footer.set_selection_mode(Gtk.SelectionMode.NONE)
        footer.set_homogeneous(False)
        footer.set_min_children_per_line(1)
        footer.set_max_children_per_line(2)
        footer.set_row_spacing(4)
        footer.set_column_spacing(6)
        preview_install = _button("Preview install", lambda _b: preview("install"))
        preview_remove = _button("Preview remove", lambda _b: preview("remove"))
        preview_upgrade = _button("Preview upgrade", lambda _b: preview("upgrade"))
        footer.add(preview_install)
        footer.add(preview_remove)
        footer.add(preview_upgrade)
        details_button = _button("Package details", lambda _b: show_details())
        footer.add(details_button)
        root.pack_start(footer, False, False, 0)
        window.add(root)

        def update(*_args) -> None:
            model.clear()
            query = search.get_text().strip()
            try:
                rows = service.installed(query) if installed_only.get_active() else service.search(query)
                for row in rows:
                    model.append([row.name, row.version, "Yes" if row.installed else "No", row.description, row.source])
                if not rows and query:
                    notice.set_text(f"No packages match ‘{query}’ in the selected catalog. Clear the search to restore the full list.")
                else:
                    notice.set_text(f"{len(rows)} package record(s). Metadata comes from the local dpkg database or configured signed APT indexes. Changes remain disabled.")
            except ServiceError as exc:
                notice.set_text(str(exc))

        def preview(action: str) -> None:
            selection = tree.get_selection()
            selected_model, row = selection.get_selected()
            if row is None:
                raise ServiceError("Select a package first")
            name = selected_model.get_value(row, 0)
            details = service.preview(name, action=action)
            dialog = Gtk.Dialog(title="APT transaction preview", transient_for=window, flags=Gtk.DialogFlags.MODAL)
            dialog.add_button("Close", Gtk.ResponseType.CLOSE)
            dialog.set_default_size(560, 420)
            dialog.set_size_request(360, 280)
            box = dialog.get_content_area()
            commands = {"install": f"apt-get -s install -- {name}",
                        "remove": f"apt-get -s remove -- {name}",
                        "upgrade": f"apt-get -s install --only-upgrade -- {name}"}
            box.pack_start(Gtk.Label(label=f"Read-only preview: {commands[action]}", xalign=0), False, False, 8)
            view = Gtk.TextView()
            view.set_editable(False)
            view.set_monospace(True)
            view.get_buffer().set_text(details)
            scrollview = Gtk.ScrolledWindow()
            scrollview.add(view)
            box.pack_start(scrollview, True, True, 8)
            dialog.show_all()
            dialog.run()
            dialog.destroy()

        def show_details(*_args) -> None:
            selection = tree.get_selection()
            selected_model, row = selection.get_selected()
            if row is None:
                raise ServiceError("Select a package first")
            name = selected_model.get_value(row, 0)
            package_details = service.details(name)
            dialog = Gtk.Dialog(title=f"Package details · {name}", transient_for=window,
                                flags=Gtk.DialogFlags.MODAL)
            dialog.add_button("Close", Gtk.ResponseType.CLOSE)
            dialog.set_default_size(600, 460)
            dialog.set_size_request(360, 280)
            view = Gtk.TextView()
            view.set_editable(False)
            view.set_monospace(True)
            view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
            view.get_buffer().set_text("\n".join(f"{key}: {value}" for key, value in package_details.items()))
            details_scroll = Gtk.ScrolledWindow()
            details_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
            details_scroll.add(view)
            dialog.get_content_area().pack_start(details_scroll, True, True, 8)
            dialog.show_all()
            dialog.run()
            dialog.destroy()

        tree.connect("row-activated", lambda *_args: _safe_callback(show_details))

        search_timer = {"source": 0}
        def schedule_search(_widget) -> None:
            if search_timer["source"]:
                GLib.source_remove(search_timer["source"])
            def run_search() -> bool:
                search_timer["source"] = 0
                update()
                return GLib.SOURCE_REMOVE
            search_timer["source"] = GLib.timeout_add(350, run_search)
        search.connect("search-changed", schedule_search)
        search.connect("activate", lambda _w: update())
        installed_only.connect("toggled", lambda _w: update())
        update()
        return window


def run_app(kind: str, argv: list[str] | None = None) -> int:
    if kind not in APP_IDS:
        print(f"Unknown PK application: {kind}", file=sys.stderr)
        return 2
    log_path = Path.home() / ".local/state/pk-os/native-apps.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    try:
        logging.basicConfig(level=logging.INFO,
                            format="%(asctime)s %(levelname)s %(name)s %(message)s",
                            filename=str(log_path))
    except OSError:
        # A read-only or mis-owned home must not prevent an application from
        # opening; preserve diagnostics on stderr when the state log is unwritable.
        logging.basicConfig(level=logging.INFO,
                            format="%(asctime)s %(levelname)s %(name)s %(message)s",
                            stream=sys.stderr)
    if not GTK_AVAILABLE:
        print("PK native applications require GTK 3 and PyGObject.", file=sys.stderr)
        return 69
    try:
        app = NativeApplication(kind)
        return app.run([sys.argv[0], *(argv or [])])
    except Exception:
        LOG.error("Application %s failed to start: %s", kind, traceback.format_exc())
        print(f"PK {kind.title()} could not start; see ~/.local/state/pk-os/native-apps.log", file=sys.stderr)
        return 1
