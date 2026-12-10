"""Desktop metadata and launch wrappers for the native PK applications."""

from __future__ import annotations

import configparser
import unittest
from pathlib import Path



ROOT = Path(__file__).resolve().parents[2]
APPS = ROOT / "shell" / "apps"


class TestNativeApplicationEntries(unittest.TestCase):
    def test_each_native_app_has_one_desktop_entry_and_executable_wrapper(self):
        entries = {"pk-files": "pk-files.desktop", "pk-settings": "pk-control-center.desktop",
                   "pk-system-monitor": "pk-system-monitor.desktop", "pk-store": "pk-store.desktop",
                   "pk-text-editor": "pk-text-editor.desktop"}
        for name, desktop_name in entries.items():
            with self.subTest(app=name):
                entry_path = APPS / desktop_name
                executable = APPS / name
                self.assertTrue(entry_path.is_file())
                self.assertTrue(executable.is_file())
                parser = configparser.ConfigParser(interpolation=None)
                parser.read(entry_path, encoding="utf-8")
                entry = parser["Desktop Entry"]
                self.assertEqual(entry.get("Type"), "Application")
                expected_exec = f"/usr/bin/{name} %F" if name == "pk-text-editor" else f"/usr/bin/{name}"
                self.assertEqual(entry.get("Exec"), expected_exec)
                self.assertEqual(entry.get("TryExec"), f"/usr/bin/{name}")
                self.assertEqual(entry.getboolean("Terminal"), False)
                self.assertTrue(entry.get("Name", "").startswith("PK "))
                self.assertTrue(entry.get("GenericName"))
                self.assertTrue(entry.get("Keywords"))
                self.assertTrue(entry.get("Icon"))
                self.assertTrue(entry.get("Categories"))
                self.assertTrue(entry.get("StartupWMClass"))

    def test_settings_alias_is_the_only_visible_pk_settings_launcher_entry(self):
        visible = []
        for path in APPS.glob("*.desktop"):
            parser = configparser.ConfigParser(interpolation=None)
            parser.read(path, encoding="utf-8")
            if parser.has_section("Desktop Entry") and parser["Desktop Entry"].get("Name") == "PK Settings":
                visible.append(path.name)
        self.assertEqual(visible, ["pk-control-center.desktop"])
        self.assertEqual(configparser.ConfigParser(interpolation=None).read(APPS / visible[0]), [str(APPS / visible[0])])

    def test_text_editor_is_a_terminal_application_for_text_types(self):
        parser = configparser.ConfigParser(interpolation=None)
        parser.read(APPS / "pk-text-editor.desktop", encoding="utf-8")
        entry = parser["Desktop Entry"]
        self.assertEqual(entry.get("Exec"), "/usr/bin/pk-text-editor %F")
        self.assertIn("text/plain;", entry.get("MimeType", ""))
        self.assertIn("/usr/bin/nano", (APPS / "pk-text-editor").read_text(encoding="utf-8"))

    def test_graphical_units_export_xdg_application_paths(self):
        units = (ROOT / "shell" / "src" / "compositor" / "pk-session.service",
                 ROOT / "shell" / "src" / "compositor" / "pk-sway-session.service")
        for unit in units:
            with self.subTest(unit=unit.name):
                text = unit.read_text(encoding="utf-8")
                self.assertIn("Environment=XDG_DATA_HOME=/home/pkos/.local/share", text)
                self.assertIn("Environment=XDG_DATA_DIRS=/usr/local/share:/usr/share", text)

    def test_native_layouts_reflow_and_scroll_at_tiled_sizes(self):
        source = (ROOT / "shell" / "src" / "ui" / "native_apps.py").read_text(encoding="utf-8")
        self.assertIn("window.set_size_request(240, 200)", source)
        self.assertIn("actions = Gtk.FlowBox()", source)
        self.assertIn("actions.set_max_children_per_line(2)", source)
        self.assertIn('Gtk.MenuButton(label="More actions")', source)
        self.assertIn("action_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)", source)
        self.assertIn("action_scroll.set_size_request(-1, 144)", source)
        self.assertIn('add_action("Permanently delete", lambda _b: delete_selected(False))', source)
        self.assertIn('narrow = allocation.width < 690', source)
        self.assertIn('menu_only = allocation.width < 500', source)
        self.assertIn('navigation_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)', source)
        self.assertIn('location_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)', source)
        self.assertIn('searchbar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)', source)
        self.assertIn('address.set_width_chars(12)', source)
        self.assertIn('tree.set_size_request(372, -1)', source)
        self.assertIn('tree_columns[-1].set_visible(not menu_only)', source)
        self.assertIn('tree_columns[2].set_visible(not compact_table)', source)
        self.assertIn('Gdk.ModifierType.MOD1_MASK', source)
        self.assertNotIn('Gdk.ModifierType.ALT_MASK', source)
        self.assertIn('refresh.add(Gtk.Image.new_from_icon_name("view-refresh", Gtk.IconSize.BUTTON))', source)
        self.assertIn('navigation_row.pack_start(refresh, False, False, 0)', source)
        self.assertIn('tree_scroll.set_policy(Gtk.PolicyType.ALWAYS, Gtk.PolicyType.AUTOMATIC)', source)
        self.assertIn('grid_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)', source)
        self.assertIn('compact = allocation.width < 760', source)
        self.assertIn("compact_places.set_active(0)", source)
        self.assertIn('page_picker.connect("changed"', source)
        self.assertIn('nav_row.set_orientation(Gtk.Orientation.VERTICAL if compact else Gtk.Orientation.HORIZONTAL)', source)
        self.assertIn('window.get_allocated_width() < 360', source)
        self.assertIn('detail.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)', source)
        self.assertIn('value.set_text(services.set_volume(widget.get_value() / 100))', source)
        self.assertNotIn('lambda widget: (set_volume(widget), show_page("Sound"))', source)
        self.assertIn("sidebar_scroller = Gtk.ScrolledWindow()", source)
        self.assertIn("notebook.set_scrollable(True)", source)
        self.assertIn('set_property("ellipsize", Pango.EllipsizeMode.END)', source)
        self.assertIn("scroll.set_policy(Gtk.PolicyType.ALWAYS, Gtk.PolicyType.AUTOMATIC)", source)
        self.assertIn("scroller.set_policy(Gtk.PolicyType.ALWAYS, Gtk.PolicyType.AUTOMATIC)", source)

    def test_settings_window_uses_compositor_work_area_at_all_resolutions(self):
        config = (ROOT / "shell" / "src" / "compositor" / "sway" / "config").read_text(encoding="utf-8")
        self.assertNotIn('for_window [title="PK Settings"]', config)

    def test_store_offers_only_simulated_package_transactions(self):
        source = (ROOT / "shell" / "src" / "ui" / "native_apps.py").read_text(encoding="utf-8")
        service = (ROOT / "shell" / "src" / "ui" / "native_services.py").read_text(encoding="utf-8")
        self.assertIn('_button("Preview upgrade", lambda _b: preview("upgrade"))', source)
        self.assertIn('"upgrade": f"apt-get -s install --only-upgrade -- {name}"', source)
        self.assertIn('"apt-get", "-s", "install", "--only-upgrade", "--", name', service)
        self.assertIn('if result.returncode:', service)


if __name__ == "__main__":
    unittest.main()
