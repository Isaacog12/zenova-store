"""GTK4/Libadwaita user interface for Zenova Store."""
from __future__ import annotations

import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, Gtk

from .catalog import App, search_apps


class StoreWindow(Adw.ApplicationWindow):
    def __init__(self, application: Adw.Application) -> None:
        super().__init__(application=application, title="Zenova Store")
        self.set_default_size(1120, 740)
        self.set_size_request(760, 520)
        self._apps: list[App] = []

        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.set_content(outer)

        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sidebar.set_size_request(224, -1)
        sidebar.add_css_class("sidebar")
        sidebar.set_margin_top(20)
        sidebar.set_margin_bottom(20)
        sidebar.set_margin_start(12)
        sidebar.set_margin_end(12)
        outer.append(sidebar)

        brand = Gtk.Label(label="Zenova Store", xalign=0)
        brand.add_css_class("title-2")
        brand.set_margin_start(12)
        brand.set_margin_bottom(18)
        sidebar.append(brand)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        outer.append(self.stack)

        for page in ("Discover", "Categories", "Installed", "Updates"):
            button = Gtk.Button(label=page)
            button.set_has_frame(False)
            button.set_halign(Gtk.Align.FILL)
            button.connect("clicked", self._show_page, page)
            sidebar.append(button)
            self.stack.add_named(self._build_page(page), page.lower())

        self.stack.set_visible_child_name("discover")
        self._refresh()

    def _build_page(self, page: str) -> Gtk.Widget:
        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        container.set_margin_top(26)
        container.set_margin_bottom(24)
        container.set_margin_start(30)
        container.set_margin_end(30)

        heading = Gtk.Label(label=page, xalign=0)
        heading.add_css_class("title-1")
        container.append(heading)

        if page == "Discover":
            self.search_entry = Gtk.SearchEntry(placeholder_text="Search applications")
            self.search_entry.set_hexpand(True)
            self.search_entry.connect("search-changed", self._search_changed)
            container.append(self.search_entry)
            self.result_count = Gtk.Label(xalign=0)
            self.result_count.add_css_class("dim-label")
            container.append(self.result_count)
            self.results = Gtk.ListBox()
            self.results.set_selection_mode(Gtk.SelectionMode.NONE)
            self.results.add_css_class("boxed-list")
            scroller = Gtk.ScrolledWindow()
            scroller.set_vexpand(True)
            scroller.set_child(self.results)
            container.append(scroller)
        elif page == "Categories":
            self.category_list = Gtk.ListBox()
            self.category_list.set_selection_mode(Gtk.SelectionMode.NONE)
            self.category_list.add_css_class("boxed-list")
            scroller = Gtk.ScrolledWindow()
            scroller.set_vexpand(True)
            scroller.set_child(self.category_list)
            container.append(scroller)
        else:
            message = (
                "Installed application detection is being implemented."
                if page == "Installed"
                else "Update discovery is being implemented."
            )
            note = Gtk.Label(label=message, xalign=0, wrap=True)
            note.add_css_class("dim-label")
            container.append(note)
        return container

    def _show_page(self, _button: Gtk.Button, page: str) -> None:
        self.stack.set_visible_child_name(page.lower())

    def _search_changed(self, entry: Gtk.SearchEntry) -> None:
        self._populate(entry.get_text())

    def _refresh(self) -> None:
        self._apps = search_apps()
        self._populate("")
        self._populate_categories()

    def _populate(self, query: str) -> None:
        while child := self.results.get_first_child():
            self.results.remove(child)
        apps = search_apps(query)
        self.result_count.set_text(f"{len(apps)} applications found in the local AppStream catalogue")
        for app in apps:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
            row.set_margin_top(12)
            row.set_margin_bottom(12)
            row.set_margin_start(14)
            row.set_margin_end(14)
            image = Gtk.Image.new_from_icon_name(app.icon if "/" not in app.icon else "application-x-executable")
            image.set_pixel_size(40)
            row.append(image)
            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            text_box.set_hexpand(True)
            title = Gtk.Label(label=app.name, xalign=0)
            title.add_css_class("heading")
            summary = Gtk.Label(label=app.summary or app.app_id, xalign=0, wrap=True)
            summary.add_css_class("dim-label")
            text_box.append(title)
            text_box.append(summary)
            row.append(text_box)
            details = Gtk.Button(label="Details")
            details.connect("clicked", self._show_details, app)
            row.append(details)
            self.results.append(row)
        if not apps:
            empty = Gtk.Label(
                label="No matching applications were found in the local AppStream catalogue.",
                xalign=0,
                wrap=True,
            )
            empty.add_css_class("dim-label")
            empty.set_margin_top(18)
            empty.set_margin_start(14)
            self.results.append(empty)

    def _populate_categories(self) -> None:
        while child := self.category_list.get_first_child():
            self.category_list.remove(child)
        counts: dict[str, int] = {}
        for app in self._apps:
            for category in app.categories:
                counts[category] = counts.get(category, 0) + 1
        for category, count in sorted(counts.items(), key=lambda item: item[0].casefold()):
            button = Gtk.Button(label=f"{category}  ·  {count}")
            button.set_has_frame(False)
            button.set_halign(Gtk.Align.FILL)
            button.connect("clicked", self._show_category, category)
            self.category_list.append(button)
        if not counts:
            self.category_list.append(Gtk.Label(
                label="No categories are available in the local AppStream catalogue.",
                xalign=0,
            ))

    def _show_category(self, _button: Gtk.Button, category: str) -> None:
        self.search_entry.set_text("")
        self._populate_category_results(category)
        self.stack.set_visible_child_name("discover")

    def _populate_category_results(self, category: str) -> None:
        while child := self.results.get_first_child():
            self.results.remove(child)
        apps = search_apps(category=category)
        self.result_count.set_text(f"{len(apps)} applications in {category}")
        for app in apps:
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            row.set_margin_top(10)
            row.set_margin_bottom(10)
            row.set_margin_start(14)
            row.set_margin_end(14)
            title = Gtk.Label(label=app.name, xalign=0)
            title.add_css_class("heading")
            summary = Gtk.Label(label=app.summary or app.app_id, xalign=0, wrap=True)
            summary.add_css_class("dim-label")
            row.append(title)
            row.append(summary)
            details = Gtk.Button(label="Details")
            details.set_halign(Gtk.Align.START)
            details.connect("clicked", self._show_details, app)
            row.append(details)
            self.results.append(row)

    def _show_details(self, _button: Gtk.Button, app: App) -> None:
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading=app.name,
            body=app.summary or "No summary is provided by AppStream.",
        )
        details = Gtk.Label(
            label=f"Application ID: {app.app_id}\nPackage: {app.package or 'Not specified'}\nCategories: {', '.join(app.categories) or 'Not specified'}",
            xalign=0,
            selectable=True,
            wrap=True,
        )
        dialog.set_extra_child(details)
        dialog.add_response("close", "Close")
        dialog.set_default_response("close")
        dialog.present()


class StoreApplication(Adw.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id="name.zenova.Store",
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )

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
