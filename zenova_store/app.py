"""GTK4/Libadwaita interface for the Zenova application store."""
from __future__ import annotations

import json
import os
import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

from .catalog import App, cache_app_icon, cache_app_screenshots, load_catalogue
from .transactions import (
    execute_install, execute_remove, package_installed,
    prepare_install, prepare_remove,
)


NAV_ITEMS = (
    ("Discover", "view-grid-symbolic"),
    ("Categories", "applications-science-symbolic"),
    ("Installed", "emblem-ok-symbolic"),
    ("Updates", "software-update-available-symbolic"),
)


class StoreWindow(Adw.ApplicationWindow):
    """Main store window with GNOME title-bar controls and a visual catalogue."""

    def __init__(self, application: Adw.Application) -> None:
        super().__init__(application=application, title="Zenova Store")
        self.set_default_size(1280, 820)
        self.set_size_request(820, 600)
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        self._load_styles()
        self.set_decorated(True)
        self._apps: list[App] = []
        self._installed_packages: set[str] = set()
        self._catalogue_error = ""
        self._icon_records: list[tuple[Gtk.FlowBox, Gtk.Widget, Gtk.Image, App]] = []
        self._icon_load_started: set[int] = set()
        self._active_category = ""
        self._transaction_busy = False

        self._build_titlebar()

        # AdwApplicationWindow manages its own decorations. Put the header bar
        # in an Adw.ToolbarView instead of calling Gtk.Window.set_titlebar().
        self.toolbar_view = Adw.ToolbarView()
        self.toolbar_view.add_top_bar(self.headerbar)
        self.set_content(self.toolbar_view)

        self.shell = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.shell.set_wide_handle(True)
        self.shell.set_resize_start_child(False)
        self.shell.set_shrink_start_child(False)
        self.shell.set_resize_end_child(True)
        self.shell.set_shrink_end_child(True)
        self.toolbar_view.set_content(self.shell)

        self.sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.sidebar.set_size_request(150, -1)
        self.sidebar.add_css_class("sidebar")
        self.sidebar.set_margin_top(12)
        self.sidebar.set_margin_bottom(12)
        self.sidebar.set_margin_start(8)
        self.sidebar.set_margin_end(8)
        self.shell.set_start_child(self.sidebar)

        brand_row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        brand_row.set_halign(Gtk.Align.CENTER)
        brand_row.set_margin_top(4)
        brand_row.set_margin_bottom(14)
        brand_icon = Gtk.Image.new_from_file(
            "/usr/share/icons/hicolor/scalable/apps/name.zenova.Store.svg"
        )
        brand_icon.set_pixel_size(48)
        brand_icon.add_css_class("store-brand-icon")
        brand_row.append(brand_icon)
        brand = Gtk.Label(label="Zenova Store", xalign=0.5)
        brand.add_css_class("title-2")
        brand_row.append(brand)
        tagline = Gtk.Label(label="Discover  •  Install  •  Enjoy", xalign=0.5)
        tagline.add_css_class("dim-label")
        tagline.add_css_class("caption")
        brand_row.append(tagline)
        self.sidebar.append(brand_row)

        self.nav_buttons: dict[str, Gtk.ToggleButton] = {}
        for index, (label, icon_name) in enumerate(NAV_ITEMS):
            button = Gtk.ToggleButton()
            button.set_has_frame(False)
            button.set_halign(Gtk.Align.FILL)
            button.add_css_class("flat")
            button.add_css_class("store-nav-button")
            content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            content.set_margin_top(5)
            content.set_margin_bottom(5)
            content.set_margin_start(8)
            content.set_margin_end(8)
            icon = Gtk.Image.new_from_icon_name(icon_name)
            icon.set_pixel_size(18)
            text = Gtk.Label(label=label, xalign=0)
            text.set_hexpand(True)
            content.append(icon)
            content.append(text)
            button.set_child(content)
            button.connect("toggled", self._navigation_toggled, label)
            self.sidebar.append(button)
            self.nav_buttons[label] = button
        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        self.sidebar.append(spacer)
        footer = Gtk.Label(label="Built for a better experience", xalign=0.5)
        footer.add_css_class("dim-label")
        footer.add_css_class("caption")
        footer.set_margin_start(8)
        footer.set_margin_end(8)
        footer.set_margin_bottom(12)
        self.sidebar.append(footer)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        self.shell.set_end_child(self.stack)
        self.shell.set_position(self._load_sidebar_width())
        self.shell.connect("notify::position", self._sidebar_position_changed)

        self._build_discover_page()
        self._build_categories_page()
        self._build_installed_page()
        self._build_placeholder_page(
            "Updates",
            "Available application updates will appear here.",
            "software-update-available-symbolic",
        )

        self._refresh_catalogue()
        # Activate navigation only after the stack and all pages exist; the
        # toggled callback switches the visible stack child immediately.
        self.nav_buttons["Discover"].set_active(True)

    @staticmethod
    def _sidebar_settings_path() -> str:
        return os.path.join(GLib.get_user_config_dir(), "zenova-store", "settings.json")

    def _load_sidebar_width(self) -> int:
        """Restore the user's preferred sidebar width, defaulting to 210 px."""
        try:
            with open(self._sidebar_settings_path(), encoding="utf-8") as settings_file:
                settings = json.load(settings_file)
            width = int(settings.get("sidebar_width", 210))
            return max(150, min(width, 420))
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return 210

    def _sidebar_position_changed(self, paned: Gtk.Paned, _param) -> None:
        """Persist the draggable sidebar divider position for the next launch."""
        width = paned.get_position()
        if width < 150:
            return
        path = self._sidebar_settings_path()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as settings_file:
                json.dump({"sidebar_width": width}, settings_file)
        except OSError:
            # Resizing should still work if the config directory is read-only.
            pass

    def _load_styles(self) -> None:
        """Load the Store's bundled visual theme without making it mandatory."""
        css_path = "/usr/share/zenova-store/style.css"
        if os.path.exists(css_path):
            provider = Gtk.CssProvider()
            provider.load_from_path(css_path)
            display = Gdk.Display.get_default()
            if display is not None:
                Gtk.StyleContext.add_provider_for_display(
                    display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
                )
            self._css_provider = provider

    def _build_titlebar(self) -> None:
        """Build a compact search-led header with native window controls."""
        header = Adw.HeaderBar()
        header.add_css_class("store-header")
        header.set_show_start_title_buttons(True)
        header.set_show_end_title_buttons(True)
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Search apps…")
        self.search_entry.set_size_request(420, -1)
        self.search_entry.set_hexpand(True)
        self.search_entry.add_css_class("store-search")
        self.search_entry.connect("search-changed", self._search_changed)
        header.set_title_widget(self.search_entry)
        self.headerbar = header

    def _page_container(self) -> Gtk.Box:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        page.set_margin_top(18)
        page.set_margin_bottom(18)
        page.set_margin_start(22)
        page.set_margin_end(22)
        return page

    def _section_heading(self, title: str, subtitle: str = "") -> Gtk.Widget:
        group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        heading = Gtk.Label(label=title, xalign=0)
        heading.add_css_class("title-1")
        group.append(heading)
        if subtitle:
            description = Gtk.Label(label=subtitle, xalign=0, wrap=True)
            description.add_css_class("dim-label")
            group.append(description)
        return group

    def _build_discover_page(self) -> None:
        page = self._page_container()
        welcome = Gtk.Label(label="Welcome to Zenova Store", xalign=0)
        welcome.add_css_class("title-1")
        page.append(welcome)

        heading = Gtk.Label(label="Discover apps", xalign=0)
        heading.add_css_class("title-2")
        page.append(heading)

        status_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.catalogue_spinner = Gtk.Spinner()
        self.catalogue_spinner.set_spinning(True)
        status_row.append(self.catalogue_spinner)
        self.catalogue_status = Gtk.Label(label="Loading available apps…", xalign=0)
        self.catalogue_status.set_hexpand(True)
        self.catalogue_status.add_css_class("dim-label")
        status_row.append(self.catalogue_status)
        self.retry_button = Gtk.Button(label="Retry")
        self.retry_button.add_css_class("flat")
        self.retry_button.set_visible(False)
        self.retry_button.connect("clicked", lambda *_: self._refresh_catalogue())
        status_row.append(self.retry_button)
        page.append(status_row)

        self.results = Gtk.FlowBox()
        self.results.set_selection_mode(Gtk.SelectionMode.NONE)
        self.results.set_homogeneous(True)
        self.results.set_min_children_per_line(2)
        self.results.set_max_children_per_line(3)
        self.results.set_row_spacing(10)
        self.results.set_column_spacing(10)
        self.results.set_activate_on_single_click(False)

        self.results_scroller = Gtk.ScrolledWindow()
        self.results_scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.results_scroller.set_vexpand(True)
        self.results_clamp = Adw.Clamp()
        self.results_clamp.set_maximum_size(1140)
        self.results_clamp.set_child(self.results)
        self.results_scroller.set_child(self.results_clamp)
        self.results_scroller.get_vadjustment().connect(
            "value-changed", lambda *_: GLib.idle_add(self._load_visible_icons, self.results)
        )
        page.append(self.results_scroller)
        self.stack.add_named(page, "discover")

    def _build_categories_page(self) -> None:
        page = self._page_container()
        page.append(self._section_heading(
            "Explore categories",
            "Browse the categories provided by applications in your system catalogue.",
        ))
        self.category_grid = Gtk.FlowBox()
        self.category_grid.set_selection_mode(Gtk.SelectionMode.NONE)
        self.category_grid.set_homogeneous(True)
        self.category_grid.set_min_children_per_line(1)
        self.category_grid.set_max_children_per_line(3)
        self.category_grid.set_row_spacing(12)
        self.category_grid.set_column_spacing(12)
        category_scroller = Gtk.ScrolledWindow()
        category_scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        category_scroller.set_max_content_height(230)
        category_scroller.set_propagate_natural_height(True)
        category_scroller.set_child(self.category_grid)
        page.append(category_scroller)

        self.category_results_heading = Gtk.Label(
            label="Choose a category to browse its apps", xalign=0
        )
        self.category_results_heading.add_css_class("title-2")
        page.append(self.category_results_heading)
        self.category_results = Gtk.FlowBox()
        self.category_results.set_selection_mode(Gtk.SelectionMode.NONE)
        self.category_results.set_homogeneous(True)
        self.category_results.set_min_children_per_line(2)
        self.category_results.set_max_children_per_line(3)
        self.category_results.set_row_spacing(10)
        self.category_results.set_column_spacing(10)
        self.category_results_scroller = Gtk.ScrolledWindow()
        self.category_results_scroller.set_policy(
            Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC
        )
        self.category_results_scroller.set_vexpand(True)
        category_clamp = Adw.Clamp()
        category_clamp.set_maximum_size(1140)
        category_clamp.set_child(self.category_results)
        self.category_results_scroller.set_child(category_clamp)
        self.category_results_scroller.get_vadjustment().connect(
            "value-changed",
            lambda *_: GLib.idle_add(
                self._load_visible_icons, self.category_results
            ),
        )
        page.append(self.category_results_scroller)
        self.stack.add_named(page, "categories")

    def _build_installed_page(self) -> None:
        page = self._page_container()
        page.append(self._section_heading(
            "Installed apps",
            "Applications currently installed on this laptop.",
        ))
        self.installed_status = Gtk.Label(label="Checking installed apps…", xalign=0)
        self.installed_status.add_css_class("dim-label")
        page.append(self.installed_status)
        self.installed_results = Gtk.FlowBox()
        self.installed_results.set_selection_mode(Gtk.SelectionMode.NONE)
        self.installed_results.set_homogeneous(True)
        self.installed_results.set_min_children_per_line(2)
        self.installed_results.set_max_children_per_line(3)
        self.installed_results.set_row_spacing(10)
        self.installed_results.set_column_spacing(10)
        self.installed_scroller = Gtk.ScrolledWindow()
        self.installed_scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.installed_scroller.set_vexpand(True)
        self.installed_clamp = Adw.Clamp()
        self.installed_clamp.set_maximum_size(1140)
        self.installed_clamp.set_child(self.installed_results)
        self.installed_scroller.set_child(self.installed_clamp)
        self.installed_scroller.get_vadjustment().connect(
            "value-changed", lambda *_: GLib.idle_add(self._load_visible_icons, self.installed_results)
        )
        page.append(self.installed_scroller)
        self.stack.add_named(page, "installed")

    def _build_placeholder_page(self, name: str, message: str, icon_name: str) -> None:
        page = self._page_container()
        page.append(self._section_heading(name))
        center = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        center.set_valign(Gtk.Align.CENTER)
        center.set_vexpand(True)
        center.set_halign(Gtk.Align.CENTER)
        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.set_pixel_size(48)
        icon.add_css_class("dim-label")
        center.append(icon)
        label = Gtk.Label(label=message, wrap=True, justify=Gtk.Justification.CENTER)
        label.add_css_class("dim-label")
        center.append(label)
        page.append(center)
        self.stack.add_named(page, name.lower())

    def _navigation_toggled(self, button: Gtk.ToggleButton, page: str) -> None:
        if not button.get_active():
            return
        for label, other in self.nav_buttons.items():
            if label != page:
                other.set_active(False)
                other.remove_css_class("store-nav-active")
        self.stack.set_visible_child_name(page.lower())
        button.add_css_class("store-nav-active")
        if page == "Discover":
            # Discover always means the full, unfiltered catalogue.
            self._active_category = ""
            self._populate_apps(self.search_entry.get_text())

    def _search_changed(self, entry: Gtk.SearchEntry) -> None:
        self._active_category = ""
        self._populate_apps(entry.get_text())

    def _refresh_catalogue(self) -> None:
        self.catalogue_status.set_text("Loading available apps…")
        self.catalogue_spinner.start()
        self.retry_button.set_visible(False)
        threading.Thread(target=self._load_catalogue_worker, daemon=True).start()

    @staticmethod
    def _is_zenova_app(app: App) -> bool:
        return app.package.startswith("zenova-") or app.app_id.startswith("name.zenova.")

    def _load_catalogue_worker(self) -> None:
        try:
            apps, error = load_catalogue()
            installed = {
                app.package for app in apps
                if app.package and self._is_zenova_app(app) and package_installed(app.package)
            }
        except Exception as exc:
            apps, installed, error = [], set(), str(exc)
        GLib.idle_add(self._catalogue_loaded, apps, installed, error)

    def _catalogue_loaded(self, apps: list[App], installed: set[str], error: str = ""):
        self._apps = apps
        self._installed_packages = installed
        self._catalogue_error = error
        self.catalogue_spinner.stop()
        available = sum(
            1 for app in apps if app.download_url and app.package not in installed
        )
        self.retry_button.set_visible(bool(error) or available == 0)
        if error:
            self.catalogue_status.set_text(
                "Offline or app feed unavailable — showing locally available information. Retry to refresh."
            )
        else:
            self.catalogue_status.set_text(f"{available} apps available to get")
        self._populate_apps(self.search_entry.get_text())
        self._populate_categories()
        self._populate_category_apps(self._active_category)
        self._populate_installed()
        GLib.idle_add(self._load_visible_icons, self.results)
        GLib.idle_add(self._load_visible_icons, self.category_results)
        GLib.idle_add(self._load_visible_icons, self.installed_results)
        return GLib.SOURCE_REMOVE

    def _populate_installed(self) -> None:
        self._clear_flow(self.installed_results)
        apps = [
            app for app in self._apps
            if self._is_zenova_app(app) and app.package in self._installed_packages
        ]
        self.installed_status.set_text(
            f"{len(apps)} installed app" + ("" if len(apps) == 1 else "s")
        )
        for app in apps:
            self._append_app_card(self.installed_results, app, installed=True)
        if not apps:
            empty = Gtk.Label(
                label="No Zenova apps are installed yet.",
                wrap=True,
                justify=Gtk.Justification.CENTER,
            )
            empty.add_css_class("dim-label")
            empty.set_margin_top(36)
            self.installed_results.append(empty)
        return None

    def _clear_flow(self, flow: Gtk.FlowBox) -> None:
        removed = [record for record in self._icon_records if record[0] is flow]
        self._icon_load_started.difference_update(id(record[2]) for record in removed)
        self._icon_records = [record for record in self._icon_records if record[0] is not flow]
        while child := flow.get_first_child():
            flow.remove(child)

    def _append_app_card(self, flow: Gtk.FlowBox, app: App, installed: bool = False) -> None:
        card = self._app_card(app, installed)
        icon = card.get_first_child()
        flow.append(card)
        child = flow.get_last_child()
        if child is not None and isinstance(icon, Gtk.Image):
            self._icon_records.append((flow, child, icon, app))

    def _app_card(self, app: App, installed: bool = False) -> Gtk.Widget:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.add_css_class("app-row")
        row.set_size_request(280, 80)
        row.set_hexpand(True)
        row.set_valign(Gtk.Align.CENTER)

        initial_icon = (
            app.icon if not app.icon_asset_url and app.icon and "/" not in app.icon
            else "application-x-executable"
        )
        icon = Gtk.Image.new_from_icon_name(initial_icon)
        icon.set_pixel_size(64)
        icon.set_size_request(64, 64)
        icon.add_css_class("app-row-icon")
        row.append(icon)

        labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        labels.set_hexpand(True)
        labels.set_valign(Gtk.Align.CENTER)
        name = Gtk.Label(label=app.name, xalign=0)
        name.add_css_class("app-row-name")
        name.set_ellipsize(Pango.EllipsizeMode.END)
        name.set_single_line_mode(True)
        summary = Gtk.Label(
            label=app.summary or "No description available.",
            xalign=0,
        )
        summary.add_css_class("app-row-summary")
        summary.add_css_class("dim-label")
        summary.set_ellipsize(Pango.EllipsizeMode.END)
        summary.set_single_line_mode(True)
        category = Gtk.Label(
            label=app.categories[0] if app.categories else "Applications",
            xalign=0,
        )
        category.add_css_class("app-row-category")
        category.add_css_class("dim-label")
        category.set_ellipsize(Pango.EllipsizeMode.END)
        category.set_single_line_mode(True)
        labels.append(name)
        labels.append(summary)
        labels.append(category)
        row.append(labels)

        action = Gtk.Button(label="Open" if installed else "Get")
        action.add_css_class("app-row-button")
        action.set_valign(Gtk.Align.CENTER)
        if installed:
            action.connect("clicked", self._open_app, app)
        else:
            action.connect("clicked", self._start_app_action, app)
        row.append(action)
        click = Gtk.GestureClick()
        click.connect("released", lambda *_: self._show_details(None, app))
        row.add_controller(click)
        return row

    def _load_visible_icons(self, flow: Gtk.FlowBox) -> bool:
        scroller = flow.get_parent()
        while scroller is not None and not isinstance(scroller, Gtk.ScrolledWindow):
            scroller = scroller.get_parent()
        if scroller is None:
            return GLib.SOURCE_REMOVE
        viewport_height = scroller.get_height()
        for record_flow, child, icon, app in tuple(self._icon_records):
            if record_flow is not flow or id(icon) in self._icon_load_started:
                continue
            if not child.get_mapped():
                continue
            try:
                ok, bounds = child.compute_bounds(scroller)
                if not ok:
                    continue
                top = bounds.get_y()
                bottom = top + bounds.get_height()
                if bottom < 0 or top > viewport_height:
                    continue
            except (AttributeError, TypeError):
                continue
            self._icon_load_started.add(id(icon))
            threading.Thread(
                target=self._load_icon_worker, args=(icon, app), daemon=True
            ).start()
        return GLib.SOURCE_REMOVE

    def _load_icon_worker(self, icon: Gtk.Image, app: App) -> None:
        try:
            icon_path = cache_app_icon(app)
            if icon_path is not None:
                texture = Gdk.Texture.new_from_filename(str(icon_path))
                GLib.idle_add(self._set_icon_texture, icon, texture)
                return
        except Exception:
            pass
        fallback = (
            app.icon if not app.icon_asset_url and app.icon and "/" not in app.icon
            else "application-x-executable"
        )
        GLib.idle_add(icon.set_from_icon_name, fallback)

    @staticmethod
    def _set_icon_texture(icon: Gtk.Image, texture: Gdk.Texture):
        icon.set_from_paintable(texture)
        return GLib.SOURCE_REMOVE

    def _open_app(self, _button: Gtk.Button, app: App) -> None:
        desktop_app = Gio.DesktopAppInfo.new(f"{app.app_id}.desktop")
        if desktop_app is None:
            self.catalogue_status.set_text(f"Could not find the launcher for {app.name}.")
            return
        try:
            desktop_app.launch([], None)
        except GLib.Error as exc:
            self.catalogue_status.set_text(f"Could not open {app.name}: {exc}")

    def _populate_apps(self, query: str, category: str = "") -> None:
        self._clear_flow(self.results)
        needle = query.casefold().strip()
        selected_category = category.casefold().strip()
        apps = [
            app for app in self._apps
            if app.download_url
            and app.package not in self._installed_packages
            and (not needle or needle in " ".join(
                (app.app_id, app.name, app.summary, app.package)
            ).casefold())
            and (not selected_category or selected_category in {
                item.casefold() for item in app.categories
            })
        ]
        for app in apps:
            self._append_app_card(self.results, app, installed=False)
        if not apps:
            message = (
                "The online app feed is unavailable. Check your connection and retry."
                if self._catalogue_error else
                ("No matching apps found. Try another search." if needle else
                 ("No apps are available yet." if not self._apps else
                  "All available apps are already installed."))
            )
            empty = Gtk.Label(label=message, wrap=True, justify=Gtk.Justification.CENTER)
            empty.add_css_class("dim-label")
            empty.set_margin_top(30)
            self.results.append(empty)
        GLib.idle_add(self._load_visible_icons, self.results)

    def _populate_categories(self) -> None:
        self._clear_flow(self.category_grid)
        counts: dict[str, int] = {}
        for app in self._apps:
            if not app.download_url or app.package in self._installed_packages:
                continue
            for category in app.categories:
                counts[category] = counts.get(category, 0) + 1

        for category, count in sorted(counts.items(), key=lambda item: item[0].casefold()):
            tile = Gtk.Button()
            tile.add_css_class("card")
            tile.add_css_class("category-tile")
            tile.set_size_request(180, 92)
            content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            icon = Gtk.Image.new_from_icon_name("folder-symbolic")
            icon.set_pixel_size(28)
            content.append(icon)
            labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            labels.set_halign(Gtk.Align.START)
            name = Gtk.Label(label=category, xalign=0)
            name.add_css_class("heading")
            total = Gtk.Label(label=f"{count} applications", xalign=0)
            total.add_css_class("dim-label")
            total.add_css_class("caption")
            labels.append(name)
            labels.append(total)
            content.append(labels)
            tile.set_child(content)
            tile.connect("clicked", self._show_category, category)
            self.category_grid.append(tile)

        if not counts:
            note = Gtk.Label(
                label="No categories are available in the local AppStream catalogue.",
                wrap=True,
            )
            note.add_css_class("dim-label")
            self.category_grid.append(note)

    def _populate_category_apps(self, category: str) -> None:
        self._clear_flow(self.category_results)
        if not category:
            self.category_results_heading.set_text(
                "Choose a category to browse its apps"
            )
            note = Gtk.Label(
                label="Select any category above to see matching applications here.",
                wrap=True,
            )
            note.add_css_class("dim-label")
            note.set_margin_top(24)
            self.category_results.append(note)
            return

        self.category_results_heading.set_text(f"{category} apps")
        selected = category.casefold().strip()
        apps = [
            app for app in self._apps
            if app.download_url
            and app.package not in self._installed_packages
            and selected in {item.casefold() for item in app.categories}
        ]
        for app in apps:
            self._append_app_card(self.category_results, app, installed=False)
        if not apps:
            empty = Gtk.Label(
                label=f"No available apps in {category} right now.",
                wrap=True,
            )
            empty.add_css_class("dim-label")
            empty.set_margin_top(24)
            self.category_results.append(empty)
        GLib.idle_add(self._load_visible_icons, self.category_results)

    def _show_category(self, _button: Gtk.Button, category: str) -> None:
        # Clear search before assigning the category because search-changed
        # resets the Discover filter.
        self.search_entry.set_text("")
        self._active_category = category
        self._populate_category_apps(category)

    def _start_app_action(self, button: Gtk.Button, app: App) -> None:
        if self._transaction_busy:
            return
        self._transaction_busy = True
        button.set_sensitive(False)
        installed = package_installed(app.package)
        self.catalogue_status.set_text(
            f"Preparing {'removal' if installed else 'installation'} for {app.name}…"
        )
        worker = self._prepare_remove_worker if installed else self._prepare_install_worker
        threading.Thread(target=worker, args=(app,), daemon=True).start()

    def _prepare_install_worker(self, app: App) -> None:
        try:
            path, plan = prepare_install(app)
            GLib.idle_add(self._confirm_install, app, path, plan)
        except Exception as exc:
            GLib.idle_add(self._transaction_finished, False, str(exc))

    def _prepare_remove_worker(self, app: App) -> None:
        try:
            plan = prepare_remove(app.package)
            GLib.idle_add(self._confirm_remove, app, plan)
        except Exception as exc:
            GLib.idle_add(self._transaction_finished, False, str(exc))

    def _confirm_install(self, app: App, path: str, plan: str):
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading=f"Install {app.name}?",
            body="Review the APT transaction below. Installation will not continue unless you approve it.",
        )
        details = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        details.get_buffer().set_text(plan)
        scroller = Gtk.ScrolledWindow()
        scroller.set_min_content_height(180)
        scroller.set_child(details)
        dialog.set_extra_child(scroller)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("install", "Install")
        dialog.set_response_appearance("install", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("cancel")
        dialog.connect("response", self._install_response, app, path, plan)
        dialog.present()
        return GLib.SOURCE_REMOVE

    def _install_response(self, dialog, response: str, app: App, path: str, plan: str) -> None:
        dialog.close()
        if response != "install":
            try:
                os.unlink(path)
            except OSError:
                pass
            self._transaction_finished(False, "Installation cancelled.")
            return
        self.catalogue_status.set_text(f"Installing {app.name}…")
        threading.Thread(target=self._install_worker, args=(app, path, plan), daemon=True).start()

    def _install_worker(self, app: App, path: str, plan: str) -> None:
        try:
            output = execute_install(path, plan)
            GLib.idle_add(self._transaction_finished, True, f"{app.name} installed successfully.\n{output}")
        except Exception as exc:
            GLib.idle_add(self._transaction_finished, False, str(exc))
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

    def _confirm_remove(self, app: App, plan: str):
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading=f"Remove {app.name}?",
            body="APT must remove only this application. Review the plan before approving removal.",
        )
        details = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        details.get_buffer().set_text(plan)
        scroller = Gtk.ScrolledWindow()
        scroller.set_min_content_height(180)
        scroller.set_child(details)
        dialog.set_extra_child(scroller)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("remove", "Remove")
        dialog.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.connect("response", self._remove_response, app, plan)
        dialog.present()
        return GLib.SOURCE_REMOVE

    def _remove_response(self, dialog, response: str, app: App, plan: str) -> None:
        dialog.close()
        if response != "remove":
            self._transaction_finished(False, "Removal cancelled.")
            return
        self.catalogue_status.set_text(f"Removing {app.name}…")
        threading.Thread(target=self._remove_worker, args=(app, plan), daemon=True).start()

    def _remove_worker(self, app: App, plan: str) -> None:
        try:
            output = execute_remove(app.package, plan)
            GLib.idle_add(self._transaction_finished, True, f"{app.name} removed successfully.\n{output}")
        except Exception as exc:
            GLib.idle_add(self._transaction_finished, False, str(exc))

    def _transaction_finished(self, success: bool, message: str):
        self._transaction_busy = False
        self._refresh_catalogue()
        self.catalogue_status.set_text(message)
        return GLib.SOURCE_REMOVE

    def _show_details(self, _button: Gtk.Button, app: App) -> None:
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading=app.name,
            body=app.description or app.summary or "No description is available.",
        )
        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        details.set_margin_top(8)
        app_icon = Gtk.Image.new_from_icon_name("application-x-executable")
        app_icon.set_pixel_size(64)
        app_icon.set_halign(Gtk.Align.START)
        details.append(app_icon)
        threading.Thread(target=self._load_icon_worker, args=(app_icon, app), daemon=True).start()
        if app.screenshots:
            picture = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, height_request=260, width_request=440)
            picture.set_visible(False)
            details.append(picture)

            def load_screenshot() -> None:
                paths = cache_app_screenshots(app)
                if paths:
                    GLib.idle_add(lambda: (picture.set_filename(str(paths[0])), picture.set_visible(True), False)[-1])
            threading.Thread(target=load_screenshot, daemon=True).start()

        metadata = (
            ("Application ID", app.app_id),
            ("Package", app.package or "Not specified by catalogue"),
            ("Version", app.version or "Not specified"),
            ("Categories", ", ".join(app.categories) or "Not specified"),
        )
        for label_text, value_text in metadata:
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            label = Gtk.Label(label=label_text, xalign=0)
            label.add_css_class("caption")
            label.add_css_class("dim-label")
            value = Gtk.Label(label=value_text, xalign=0, wrap=True, selectable=True)
            row.append(label)
            row.append(value)
            details.append(row)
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
