"""GTK4/Libadwaita user interface for Zenova Store."""
from __future__ import annotations

import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, Gtk

from .catalog import search_apps


class StoreWindow(Adw.ApplicationWindow):
    def __init__(self, application: Adw.Application) -> None:
        super().__init__(application=application, title="Zenova Store")
        self.set_default_size(1100, 720)
        self.set_size_request(720, 480)

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.set_content(root)

        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sidebar.set_size_request(220, -1)
        sidebar.add_css_class("sidebar")
        sidebar.set_margin_top(18)
        sidebar.set_margin_bottom(18)
        sidebar.set_margin_start(12)
        sidebar.set_margin_end(12)
        root.append(sidebar)

        brand = Gtk.Label(label="Zenova Store", xalign=0)
        brand.add_css_class("title-2")
        brand.set_margin_start(12)
        brand.set_margin_bottom(16)
        sidebar.append(brand)

        self.content_stack = Gtk.Stack()
        self.content_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.content_stack.set_hexpand(True)
        self.content_stack.set_vexpand(True)
        root.append(self.content_stack)

        for page in ("Discover", "Categories", "Installed", "Updates"):
            button = Gtk.Button(label=page)
            button.set_has_frame(False)
            button.connect("clicked", self._show_page, page)
            sidebar.append(button)
            page_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            page_box.set_margin_top(24)
            page_box.set_margin_start(28)
            page_box.set_margin_end(28)
            heading = Gtk.Label(label=page, xalign=0)
            heading.add_css_class("title-1")
            page_box.append(heading)
            self.content_stack.add_named(page_box, page.lower())

        discover = self.content_stack.get_child_by_name("discover")
        self.search_entry = Gtk.SearchEntry(placeholder_text="Search applications")
        self.search_entry.connect("search-changed", self._search_changed)
        discover.append(self.search_entry)
        self.results = Gtk.ListBox()
        self.results.set_selection_mode(Gtk.SelectionMode.NONE)
        self.results.add_css_class("boxed-list")
        discover.append(self.results)
        self._populate("")

        self.content_stack.set_visible_child_name("discover")

    def _show_page(self, _button: Gtk.Button, page: str) -> None:
        self.content_stack.set_visible_child_name(page.lower())

    def _search_changed(self, entry: Gtk.SearchEntry) -> None:
        self._populate(entry.get_text())

    def _populate(self, query: str) -> None:
        while child := self.results.get_first_child():
            self.results.remove(child)
        apps = search_apps(query)
        for app in apps:
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            row.set_margin_top(10)
            row.set_margin_bottom(10)
            row.set_margin_start(12)
            row.set_margin_end(12)
            title = Gtk.Label(label=app.name, xalign=0)
            title.add_css_class("heading")
            summary = Gtk.Label(label=app.summary or app.app_id, xalign=0)
            summary.add_css_class("dim-label")
            summary.set_wrap(True)
            row.append(title)
            row.append(summary)
            self.results.append(row)
        if not apps:
            empty = Gtk.Label(
                label="No matching applications in the local AppStream catalogue.",
                xalign=0,
            )
            empty.add_css_class("dim-label")
            empty.set_margin_top(12)
            self.results.append(empty)


class StoreApplication(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id="name.zenova.Store", flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self) -> None:
        window = self.props.active_window
        if window is None:
            window = StoreWindow(self)
        window.present()


def main() -> int:
    app = StoreApplication()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
