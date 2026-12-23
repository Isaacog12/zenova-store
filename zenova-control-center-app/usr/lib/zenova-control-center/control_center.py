#!/usr/bin/python3
"""Zenova Control Center: lightweight GTK4 settings and system overview."""
from __future__ import annotations
import os
import platform
import shutil
import subprocess
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, Gtk


CSS = b"""
window { background: #f5f5f7; color: #1d1d1f; }
.navigation { background: #f2f2f4; padding: 14px 12px 12px; border-right: 1px solid #dedee3; }
.account-card { background: #e8e8ec; border: 1px solid #dedee3; border-radius: 10px; padding: 10px; color: #202024; }
.account-card:checked { background: #dcecff; border-color: #9bc8f7; color: #075fba; }
.account-name { font-size: 13px; font-weight: 700; }
.account-subtitle { color: #77777d; font-size: 11px; }
.navigation-arrow { background: transparent; border: 0; color: #77777d; padding: 5px; }
.navigation-arrow:hover { background: #ededf0; }
.nav-button { color: #333338; background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 6px 9px; min-height: 34px; font-weight: 550; }
.nav-button:checked { color: #ffffff; background: #0878e8; border: 1px solid #0878e8; }
.nav-title { color: #1d1d1f; font-size: 22px; font-weight: 800; padding: 10px 12px 3px; letter-spacing: .5px; }
.nav-subtitle { color: #77777d; font-size: 10px; font-weight: 700; letter-spacing: 1.4px; padding: 0 12px 18px; }
.nav-section { color: #8a8a90; font-size: 10px; font-weight: 800; letter-spacing: 1px; padding: 14px 12px 5px; }
.nav-button { color: #333338; background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 9px 12px; min-height: 38px; font-weight: 550; }
.nav-button:hover { color: #111114; background: #e6e6ea; }
.nav-button:checked { color: #ffffff; background: #0878e8; border: 1px solid #0878e8; }
.sidebar-footer { color: #88888e; font-size: 10px; padding: 12px; }
.main-area { background: #ffffff; }
.topbar { background: #ffffff; border-bottom: 1px solid #e7e7eb; padding: 16px 30px; }
.topbar-title { color: #202024; font-size: 12px; font-weight: 750; letter-spacing: 1px; }
.topbar-hint { color: #85858b; font-size: 11px; }
.content { padding: 30px 34px; }
.page-title { font-size: 29px; font-weight: 750; color: #1d1d1f; }
.page-subtitle { color: #6e6e73; font-size: 13px; }
.muted { color: #6e6e73; }
.panel { background: #f5f5f7; border: 1px solid #e5e5e9; border-radius: 13px; padding: 19px; }
.metric { font-size: 18px; font-weight: 650; color: #242428; }
.action { background: #0878e8; color: #ffffff; border: 1px solid #0878e8; border-radius: 9px; padding: 9px 15px; font-weight: 600; }
.action:hover { background: #0068d7; }
.card-label { color: #77777d; font-size: 10px; font-weight: 750; letter-spacing: .8px; }
section, .content separator { color: #e5e5e9; }
scale trough { background: #dedee3; border-radius: 99px; min-height: 6px; }
scale highlight { background: #0878e8; border-radius: 99px; }
scale slider { background: #ffffff; border: 2px solid #0878e8; min-width: 16px; min-height: 16px; }
switch:checked { background: #0878e8; }
entry, searchentry { background: #e9e9ed; color: #222226; border: 1px solid #dedee3; border-radius: 8px; }
scrolledwindow { background: transparent; }
""";


def read_mem_gib() -> str:
    try:
        values = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            values[key] = int(value.strip().split()[0])
        total = values["MemTotal"] / 1024 / 1024
        available = values.get("MemAvailable", values["MemFree"]) / 1024 / 1024
        return f"{available:.1f} / {total:.1f} GiB available"
    except (OSError, KeyError, ValueError):
        return "Unavailable"


def os_name() -> str:
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return "Zenova development image"


def service_state(service: str) -> str:
    try:
        result = subprocess.run(
            ["systemctl", "is-active", service],
            capture_output=True, text=True, timeout=3, check=False,
        )
        return result.stdout.strip() or "unknown"
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def launch(command: list[str]) -> None:
    try:
        subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass


class ControlCenter(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="name.zenova.ControlCenter")
        self.window = None
        self.stack = None

    def do_activate(self):
        if self.window:
            self.window.present()
            return
        display = Gdk.Display.get_default()
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        if display:
            Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.window = Gtk.ApplicationWindow(application=self, title="Zenova Control Center")
        self.window.set_default_size(1120, 760)
        self.window.set_size_request(760, 560)
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_wide_handle(True)

        nav = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        nav.add_css_class("navigation")
        nav.set_size_request(190, -1)

        # Search is deliberately the first sidebar item, followed by the account card.
        self.nav_search = Gtk.SearchEntry()
        self.nav_search.set_placeholder_text("Search")
        self.nav_search.connect("search-changed", self.filter_navigation)
        nav.append(self.nav_search)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(160)
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)

        page_specs = [
            ("google-account", "Google Account", "avatar-default-symbolic", "google account profile sign in", "account"),
            ("wifi", "Wi-Fi", "network-wireless-symbolic", "wireless internet hotspot", "connectivity"),
            ("bluetooth", "Bluetooth", "bluetooth-active-symbolic", "devices pairing", "connectivity"),
            ("network", "Network", "network-wired-symbolic", "ethernet vpn internet", "connectivity"),
            ("battery", "Battery", "battery-good-symbolic", "power energy", "connectivity"),
            ("general", "General", "preferences-system-symbolic", "system storage date language", "system"),
            ("accessibility", "Accessibility", "preferences-desktop-accessibility-symbolic", "vision hearing motor", "system"),
            ("appearance", "Appearance", "preferences-desktop-appearance-symbolic", "theme style", "system"),
            ("control-centre", "Control Centre", "preferences-system-symbolic", "menu bar controls", "system"),
            ("desktop-dock", "Desktop & Dock", "view-grid-symbolic", "dock desktop icons", "system"),
            ("displays", "Displays", "video-display-symbolic", "monitor resolution", "system"),
            ("screen-saver", "Screen Saver", "preferences-desktop-screensaver-symbolic", "idle lock", "system"),
            ("spotlight", "Spotlight", "system-search-symbolic", "search providers", "system"),
            ("wallpaper", "Wallpaper", "preferences-desktop-wallpaper-symbolic", "background desktop", "system"),
            ("notifications", "Notifications", "preferences-system-notifications-symbolic", "alerts", "notifications"),
            ("sound", "Sound", "audio-volume-high-symbolic", "audio output input", "notifications"),
            ("focus", "Focus", "preferences-system-notifications-symbolic", "do not disturb", "notifications"),
            ("screen-time", "Screen Time", "appointment-soon-symbolic", "usage limits", "notifications"),
            ("lock-screen", "Lock Screen", "system-lock-screen-symbolic", "screen lock", "security"),
            ("privacy-security", "Privacy & Security", "security-high-symbolic", "permissions firewall privacy", "security"),
            ("users-groups", "Users & Groups", "system-users-symbolic", "accounts users", "security"),
            ("internet-accounts", "Internet Accounts", "network-server-symbolic", "google online accounts", "security"),
            ("keyboard", "Keyboard", "input-keyboard-symbolic", "typing shortcuts", "hardware"),
            ("mouse", "Mouse", "input-mouse-symbolic", "pointer", "hardware"),
            ("trackpad", "Trackpad", "input-touchpad-symbolic", "touchpad gestures", "hardware"),
            ("printers-scanners", "Printers & Scanners", "printer-symbolic", "printing", "hardware"),
            ("software-update", "Software Update", "software-update-available-symbolic", "updates packages", "zenova"),
            ("about", "About", "help-about-symbolic", "version hardware zenova", "zenova"),
        ]
        self.nav_buttons = {}
        self.nav_search_terms = {}
        self.nav_page_titles = {name: title for name, title, _icon, _keywords, _group in page_specs}
        self.nav_group_labels = []
        self.nav_group_buttons = {}
        self.nav_group_order = [
            ("connectivity", "CONNECTIVITY"),
            ("system", "SYSTEM"),
            ("notifications", "NOTIFICATIONS & FOCUS"),
            ("security", "SECURITY"),
            ("hardware", "HARDWARE"),
            ("zenova", "ZENOVA"),
        ]

        account_page = self.google_account_page()
        account_scroller = Gtk.ScrolledWindow()
        account_scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        account_scroller.set_child(account_page)
        self.stack.add_named(account_scroller, "google-account")

        account_button = Gtk.ToggleButton()
        account_button.add_css_class("account-card")
        account_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        avatar = Gtk.Image.new_from_icon_name("avatar-default-symbolic")
        avatar.set_pixel_size(38)
        account_row.append(avatar)
        account_labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        account_name = Gtk.Label(label="Google Account")
        account_name.set_xalign(0)
        account_name.add_css_class("account-name")
        account_hint = Gtk.Label(label="Sign in or manage account")
        account_hint.set_xalign(0)
        account_hint.add_css_class("account-subtitle")
        account_labels.append(account_name)
        account_labels.append(account_hint)
        account_row.append(account_labels)
        account_button.set_child(account_row)
        account_button.connect("toggled", self.on_nav, "google-account")
        self.nav_buttons["google-account"] = account_button
        self.nav_search_terms["google-account"] = "google account profile sign in"

        nav_scroll = Gtk.ScrolledWindow()
        nav_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        nav_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        group_labels = dict(self.nav_group_order)
        for name, title, icon_name, keywords, group in page_specs:
            if name == "google-account":
                continue
            if group not in self.nav_group_buttons:
                heading = Gtk.Label(label=group_labels[group])
                heading.add_css_class("nav-section")
                heading.set_xalign(0)
                nav_list.append(heading)
                self.nav_group_labels.append((group, heading))
                self.nav_group_buttons[group] = []
            page = self.build_settings_page(name, title)
            page_scroller = Gtk.ScrolledWindow()
            page_scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            page_scroller.set_child(page)
            self.stack.add_named(page_scroller, name)

            button = Gtk.ToggleButton()
            button.add_css_class("nav-button")
            button.set_halign(Gtk.Align.FILL)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            icon = Gtk.Image.new_from_icon_name(icon_name)
            icon.set_pixel_size(20)
            row.append(icon)
            label = Gtk.Label(label=title)
            label.set_xalign(0)
            label.set_hexpand(True)
            row.append(label)
            button.set_child(row)
            button.connect("toggled", self.on_nav, name)
            self.nav_buttons[name] = button
            self.nav_search_terms[name] = f"{title.lower()} {keywords}"
            self.nav_group_buttons[group].append(name)
            nav_list.append(button)

        nav_scroll.set_child(nav_list)
        nav.append(account_button)
        nav.append(nav_scroll)

        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        main.add_css_class("main-area")
        main.set_hexpand(True)
        topbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        topbar.add_css_class("topbar")
        back = Gtk.Button.new_from_icon_name("go-previous-symbolic")
        back.set_tooltip_text("Previous page")
        back.add_css_class("navigation-arrow")
        back.connect("clicked", lambda _button: self.navigate_history(-1))
        forward = Gtk.Button.new_from_icon_name("go-next-symbolic")
        forward.set_tooltip_text("Next page")
        forward.add_css_class("navigation-arrow")
        forward.connect("clicked", lambda _button: self.navigate_history(1))
        topbar.append(back)
        topbar.append(forward)
        self.page_title_label = Gtk.Label(label="Google Account")
        self.page_title_label.add_css_class("topbar-title")
        self.page_title_label.set_hexpand(True)
        self.page_title_label.set_xalign(0.5)
        topbar.append(self.page_title_label)
        main.append(topbar)
        main.append(self.stack)

        paned.set_start_child(nav)
        paned.set_end_child(main)
        paned.set_shrink_start_child(False)
        paned.set_shrink_end_child(False)
        paned.set_position(270)
        self.window.set_child(paned)
        self.navigation_history = ["google-account"]
        self.navigation_history_index = 0
        self._history_navigation = False
        self.nav_buttons["google-account"].set_active(True)
        self.stack.set_visible_child_name("google-account")
        self.window.present()

    def on_nav(self, button, name):
        if button.get_active():
            self.stack.set_visible_child_name(name)
            self.page_title_label.set_text(self.nav_page_titles.get(name, name.replace("-", " ").title()))
            if not self._history_navigation and self.navigation_history[-1] != name:
                self.navigation_history = self.navigation_history[:self.navigation_history_index + 1]
                self.navigation_history.append(name)
                self.navigation_history_index = len(self.navigation_history) - 1
            for other_name, other_button in self.nav_buttons.items():
                if other_name != name and other_button.get_active():
                    other_button.set_active(False)

    def filter_navigation(self, entry):
        query = entry.get_text().strip().lower()
        for name, button in self.nav_buttons.items():
            button.set_visible(not query or query in self.nav_search_terms.get(name, name))
        for group, label in self.nav_group_labels:
            label.set_visible(not query or any(
                self.nav_buttons[name].get_visible()
                for name in self.nav_group_buttons.get(group, [])
            ))

    def navigate_history(self, direction):
        next_index = self.navigation_history_index + direction
        if 0 <= next_index < len(self.navigation_history):
            self.navigation_history_index = next_index
            name = self.navigation_history[next_index]
            self.stack.set_visible_child_name(name)
            self.page_title_label.set_text(self.nav_page_titles.get(name, name.replace("-", " ").title()))
            self._history_navigation = True
            self.nav_buttons[name].set_active(True)
            self._history_navigation = False

    def build_settings_page(self, name, title):
        if name == "wifi":
            return self.external_settings_page(title, "Join a wireless network and manage saved Wi-Fi connections.", "wifi")
        if name == "bluetooth":
            return self.external_settings_page(title, "Pair and manage Bluetooth devices.", "bluetooth")
        if name == "network":
            return self.network_page()
        if name == "battery":
            return self.external_settings_page(title, "Review power status and available power options.", "power")
        if name == "general":
            return self.info_page(title, "General information about this Zenova installation.", [
                ("Operating system", os_name()),
                ("Kernel", platform.release()),
                ("Architecture", platform.machine()),
                ("Memory", read_mem_gib()),
            ])
        if name == "accessibility":
            return self.external_settings_page(title, "Configure the accessibility features provided by GNOME.", "universal-access")
        if name == "appearance":
            return self.appearance_page()
        if name == "control-centre":
            return self.unavailable_settings_page(title)
        if name == "desktop-dock":
            return self.dock_page()
        if name == "displays":
            return self.external_settings_page(title, "Configure connected displays and screen resolution.", "display")
        if name == "screen-saver":
            return self.external_settings_page(title, "Configure screen blanking and screen lock options.", "screen")
        if name == "spotlight":
            return self.unavailable_settings_page(title)
        if name == "wallpaper":
            return self.external_settings_page(title, "Change the desktop background and wallpaper.", "background")
        if name == "notifications":
            return self.external_settings_page(title, "Choose which applications can send notifications.", "notifications")
        if name == "sound":
            return self.external_settings_page(title, "Configure audio input, output and volume.", "sound")
        if name in ("focus", "screen-time"):
            return self.unavailable_settings_page(title)
        if name == "lock-screen":
            return self.external_settings_page(title, "Configure screen locking and privacy while locked.", "privacy")
        if name == "privacy-security":
            return self.security_page()
        if name == "users-groups":
            return self.external_settings_page(title, "Manage local user accounts and permissions.", "user-accounts")
        if name == "internet-accounts":
            return self.external_settings_page(title, "Connect Google and other supported online accounts.", "online-accounts")
        if name == "keyboard":
            return self.external_settings_page(title, "Configure keyboard layout, input and shortcuts.", "keyboard")
        if name in ("mouse", "trackpad"):
            return self.external_settings_page(title, "Configure pointer speed, scrolling and available gestures.", "mouse")
        if name == "printers-scanners":
            return self.external_settings_page(title, "Manage available printers and scanners.", "printers")
        if name == "software-update":
            return self.software_page()
        if name == "about":
            return self.about_page()
        return self.unavailable_settings_page(title)

    def external_settings_page(self, title, description, panel):
        box = self.page(title, description)
        box.append(self.card("System settings", f"{title} is managed by GNOME on this build."))
        box.append(self.action_button(f"Open {title} Settings", ["gnome-control-center", panel]))
        return box

    def unavailable_settings_page(self, title):
        box = self.page(title, "Native Zenova controls for this feature have not been implemented yet.")
        box.append(self.card("Not available in this version", "This page is reserved for a future native implementation. No inactive or pretend controls are shown."))
        return box

    def google_account_page(self):
        box = self.page("Google Account", "Connect or manage your Google account using GNOME Online Accounts.")
        box.append(self.card("Google Account", "Zenova delegates account sign-in and token storage to the system account provider. Zenova Settings does not collect or store your Google password."))
        box.append(self.action_button("Open Internet Accounts", ["gnome-control-center", "online-accounts"]))
        return box


    def network_page(self):
        box = self.page("Network", "Manage Wi-Fi, wired connections, VPN and network devices.")
        box.append(self.card("Network settings", "Open the system network panel to connect to Wi-Fi, configure wired networking and manage VPN connections."))
        box.append(self.action_button("Open Network Settings", ["gnome-control-center", "wifi"]))
        return box

    def software_page(self):
        box = self.page("Software Update", "Keep Zenova, its desktop components and installed applications secure and up to date.")
        box.append(self.card("Zenova Update Manager", "Check configured software repositories, review available updates, read package descriptions and changelogs, and select exactly which updates to install."))
        box.append(self.action_button("Open Software Update", ["/usr/bin/python3", "/usr/lib/zenova/update_manager.py"]))
        return box

    def page(self, title: str, subtitle: str = ""):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.add_css_class("content")
        heading = Gtk.Label(label=title)
        heading.add_css_class("page-title")
        heading.set_xalign(0)
        box.append(heading)
        if subtitle:
            sub = Gtk.Label(label=subtitle)
            sub.add_css_class("page-subtitle")
            sub.set_xalign(0)
            sub.set_wrap(True)
            sub.set_max_width_chars(100)
            box.append(sub)
        return box

    def card(self, heading: str, detail: str):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        box.add_css_class("panel")
        title = Gtk.Label(label=heading.upper())
        title.set_xalign(0)
        title.add_css_class("card-label")
        value = Gtk.Label(label=detail)
        value.set_xalign(0)
        value.set_wrap(True)
        value.add_css_class("metric")
        box.append(title)
        box.append(value)
        return box

    def action_button(self, label: str, command: list[str]):
        button = Gtk.Button(label=label)
        button.add_css_class("action")
        button.set_tooltip_text(label)
        button.set_halign(Gtk.Align.START)
        button.connect("clicked", lambda _button: launch(command))
        return button

    def overview_page(self):
        box = self.page("Welcome to Zenova", "Your computer, your workspace. This development build is designed around a lightweight Wayland desktop.")
        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        grid.attach(self.card("Operating system", os_name()), 0, 0, 1, 1)
        grid.attach(self.card("Desktop session", os.environ.get("XDG_CURRENT_DESKTOP", "GNOME / Wayland")), 1, 0, 1, 1)
        grid.attach(self.card("Memory", read_mem_gib()), 0, 1, 1, 1)
        grid.attach(self.card("Architecture", platform.machine()), 1, 1, 1, 1)
        box.append(grid)
        label = Gtk.Label(label="Quick actions")
        label.set_xalign(0)
        label.add_css_class("page-title")
        box.append(label)
        actions = Gtk.FlowBox()
        actions.set_selection_mode(Gtk.SelectionMode.NONE)
        actions.set_column_spacing(10)
        actions.set_row_spacing(10)
        for text, command in [
            ("Software center", ["gnome-software"]),
            ("Open files", ["nautilus"]),
            ("Text editor", ["gnome-text-editor"]),
            ("Video player", ["mpv"]),
            ("PDF viewer", ["evince"]),
            ("Open terminal", ["gnome-terminal"]),
            ("Open browser", ["firefox-esr"]),
            ("Display settings", ["gnome-control-center", "display"]),
            ("Sound settings", ["pavucontrol"]),
            ("Network settings", ["gnome-control-center", "wifi"]),
            ("Bluetooth", ["gnome-control-center", "bluetooth"]),
        ]:
            actions.append(self.action_button(text, command))
        box.append(actions)
        return box

    def info_page(self, title, description, rows):
        box = self.page(title, description)
        for key, value in rows:
            box.append(self.card(key, value))
        return box

    def appearance_page(self):
        box = self.page(
            "Appearance",
            "Choose a Zenova wallpaper. Automatic mode follows the local time: dawn, daytime, sunset and night.",
        )
        box.append(self.card("Desktop style", "Zenova dark glass theme with a floating application dock"))
        title = Gtk.Label(label="Wallpaper")
        title.set_xalign(0)
        title.add_css_class("page-title")
        box.append(title)
        choices = Gtk.FlowBox()
        choices.set_selection_mode(Gtk.SelectionMode.NONE)
        choices.set_column_spacing(10)
        choices.set_row_spacing(10)
        for label, mode in [
            ("Automatic day / night", "auto"),
            ("Dawn", "dawn"),
            ("Day", "day"),
            ("Sunset", "dusk"),
            ("Night", "night"),
        ]:
            button = Gtk.Button(label=label)
            button.add_css_class("action")
            button.connect(
                "clicked",
                lambda _button, selected=mode: launch(
                    ["/usr/local/bin/zenova-wallpaper", "--set", selected]
                ),
            )
            choices.append(button)
        box.append(choices)
        note = Gtk.Label(
            label="Wallpaper selection is stored in your user settings. Automatic mode updates as the local time changes."
        )
        note.add_css_class("muted")
        note.set_wrap(True)
        note.set_xalign(0)
        box.append(note)
        return box

    def dock_page(self):
        """Live controls for the Dash2Dock Lite extension."""
        schema_id = "org.gnome.shell.extensions.dash2dock-lite"
        try:
            schema_dir = Path("/usr/share/gnome-shell/extensions/dash2dock-lite@icedman.github.com/schemas")
            schema_source = Gio.SettingsSchemaSource.new_from_directory(
                str(schema_dir),
                Gio.SettingsSchemaSource.get_default(),
                False,
            )
            schema = schema_source.lookup(schema_id, False)
            if schema is None:
                raise RuntimeError(f"Settings schema not found: {schema_id}")
            settings = Gio.Settings.new_full(schema, None, None)
        except Exception:
            box = self.page(
                "Dock",
                "The Zenova dock settings schema is not available. Make sure Dash2Dock Lite is installed.",
            )
            box.append(self.card("Dock settings unavailable", "The dock extension or its settings schema could not be found."))
            return box

        content = self.page(
            "Desktop & Dock",
            "Personalize the floating dock. Changes are saved immediately to your user settings.",
        )
        status = Gtk.Label(label="Changes apply immediately.")
        controls = []
        status.add_css_class("muted")
        status.set_xalign(0)
        content.append(status)

        def add_switch(title, description, key):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
            labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            labels.set_hexpand(True)
            name = Gtk.Label(label=title)
            name.set_xalign(0)
            detail = Gtk.Label(label=description)
            detail.set_xalign(0)
            detail.set_wrap(True)
            detail.add_css_class("muted")
            labels.append(name)
            labels.append(detail)
            control = Gtk.Switch()
            control.set_valign(Gtk.Align.CENTER)
            control.set_active(settings.get_boolean(key))
            controls.append((control, key, "boolean"))
            control.connect(
                "notify::active",
                lambda widget, _pspec, setting_key=key: (
                    settings.set_boolean(setting_key, widget.get_active()),
                    status.set_text("Saved."),
                ),
            )
            row.append(labels)
            row.append(control)
            content.append(row)
            content.append(Gtk.Separator())

        def add_scale(title, description, key, minimum, maximum, step, digits=2):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
            labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            labels.set_hexpand(True)
            name = Gtk.Label(label=title)
            name.set_xalign(0)
            detail = Gtk.Label(label=description)
            detail.set_xalign(0)
            detail.set_wrap(True)
            detail.add_css_class("muted")
            labels.append(name)
            labels.append(detail)
            control = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, minimum, maximum, step)
            control.set_digits(digits)
            control.set_draw_value(True)
            control.set_hexpand(False)
            control.set_size_request(220, -1)
            control.set_valign(Gtk.Align.CENTER)
            current_value = settings.get_double(key)
            control.set_value(current_value)
            controls.append((control, key, "double"))
            control.connect(
                "value-changed",
                lambda widget, setting_key=key: (
                    settings.set_double(setting_key, widget.get_value()),
                    status.set_text("Saved. The Dock extension receives this change immediately."),
                ),
            )
            row.append(labels)
            row.append(control)
            content.append(row)
            content.append(Gtk.Separator())

        # Position values are confirmed by Dash2Dock Lite's installed preferences UI:
        # 0=Bottom, 1=Left, 2=Right, 3=Top.
        position_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        position_labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        position_labels.set_hexpand(True)
        position_title = Gtk.Label(label="Dock position")
        position_title.set_xalign(0)
        position_detail = Gtk.Label(label="Choose which screen edge holds the Dock.")
        position_detail.set_xalign(0)
        position_detail.set_wrap(True)
        position_detail.add_css_class("muted")
        position_labels.append(position_title)
        position_labels.append(position_detail)
        position = Gtk.DropDown.new_from_strings(["Bottom", "Left", "Right", "Top"])
        position.set_selected(max(0, min(3, settings.get_int("dock-location"))))
        position.set_valign(Gtk.Align.CENTER)
        controls.append((position, "dock-location", "integer"))
        position.connect(
            "notify::selected",
            lambda widget, _pspec: (
                settings.set_int("dock-location", widget.get_selected()),
                status.set_text("Saved. The Dock is repositioned by the extension."),
            ),
        )
        position_row.append(position_labels)
        position_row.append(position)
        content.append(position_row)
        content.append(Gtk.Separator())

        add_scale("Icon size", "Smaller icons use less screen space. Recommended: 36–44 px.", "icon-size", 24, 64, 1, 0)
        add_scale("Hover magnification", "How much icons grow when the pointer moves over the dock.", "animation-magnify", 0, 0.8, 0.05)
        add_scale("Launch bounce", "Adjust the bounce height when opening an application.", "animation-bounce-height", 0, 1.5, 0.05)
        add_scale("Dock spacing", "Space between dock icons.", "icon-spacing", 0, 1.5, 0.05)
        add_scale("Dock padding", "Space around the icons inside the dock.", "dock-padding", 0, 1.5, 0.05)
        add_scale("Auto-hide speed", "How quickly the dock hides and appears.", "autohide-speed", 0.05, 1.0, 0.05)

        content.append(Gtk.Separator())
        add_switch("Enable dock animations", "Master switch for dock animations and effects.", "animate-icons")
        add_switch("Hover icon animation", "Animate and magnify icons when you point at them.", "animate-icons-unmute")
        add_switch("Application launch animation", "Play an animation when an application opens.", "open-app-animation")
        add_switch("Automatically hide dock", "Hide the dock until you move the pointer to its screen edge.", "autohide-dash")
        add_switch("Show trash icon", "Display the dynamic trash icon in the dock.", "trash-icon")

        reset = Gtk.Button(label="Restore dock defaults")
        reset.add_css_class("action")
        reset.set_halign(Gtk.Align.START)
        reset.connect("clicked", lambda _button: self.reset_dock_settings(settings, status, controls))
        content.append(reset)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_child(content)
        return scroller

    def reset_dock_settings(self, settings, status, controls):
        keys = [
            "icon-size", "animation-magnify", "animation-bounce-height",
            "icon-spacing", "dock-padding", "autohide-speed", "dock-location",
            "animate-icons", "animate-icons-unmute", "open-app-animation",
            "autohide-dash", "trash-icon",
        ]
        for key in keys:
            settings.reset(key)
        for widget, key, kind in controls:
            if kind == "boolean":
                widget.set_active(settings.get_boolean(key))
            elif kind == "integer":
                widget.set_selected(settings.get_int(key))
            else:
                widget.set_value(settings.get_double(key))
        status.set_text("Dock defaults restored.")

    def hardware_page(self):
        return self.info_page("Hardware", "Detected runtime information. Driver and device diagnostics will be expanded in later releases.", [
            ("Processor", platform.processor() or "Not reported"),
            ("Machine", platform.machine()),
            ("Kernel", platform.release()),
            ("Memory", read_mem_gib()),
            ("Root filesystem free space", f"{shutil.disk_usage('/').free / 1024**3:.1f} GiB"),
        ])

    def security_page(self):
        apparmor = service_state("apparmor.service")
        firewall = service_state("firewalld.service")
        box = self.page("Privacy & Security", "Zenova's development image includes AppArmor and firewalld. Verify these states on the installed system.")
        grid = Gtk.Grid(column_spacing=12, row_spacing=12)
        grid.attach(self.card("AppArmor service", apparmor), 0, 0, 1, 1)
        grid.attach(self.card("Firewall service", firewall), 1, 0, 1, 1)
        box.append(grid)
        note = Gtk.Label(label="This panel reports service state; it does not change firewall rules or security policy.")
        note.add_css_class("muted")
        note.set_wrap(True)
        note.set_xalign(0)
        box.append(note)
        return box

    def about_page(self):
        return self.info_page("About", "Zenova OS — A New Era of Computing.", [
            ("Release channel", "Development / pre-alpha"),
            ("Base system", "Debian 13 (Trixie)"),
            ("Desktop foundation", "GNOME Shell, Mutter and Wayland"),
            ("Project", "Zenova OS"),
        ])


def mac_style(app):
    def load(_app):
        from gi.repository import Gdk, Gtk
        display = Gdk.Display.get_default()
        Gtk.Settings.get_for_display(display).set_property("gtk-decoration-layout", "close,minimize,maximize:")
        css = Gtk.CssProvider()
        css.load_from_data(b"""
headerbar { min-height: 46px; box-shadow: none; background: mix(@window_bg_color, @window_fg_color, 0.05); border-bottom: 1px solid alpha(@window_fg_color, 0.12); }
windowcontrols > button { min-width: 12px; min-height: 12px; padding: 0; margin: 0 1px; }
windowcontrols > button > image { min-width: 12px; min-height: 12px; padding: 0; border-radius: 6px; color: transparent; -gtk-icon-size: 8px; }
windowcontrols > button.close > image { background: #ff5f57; }
windowcontrols > button.minimize > image { background: #febc2e; }
windowcontrols > button.maximize > image { background: #28c840; }
windowcontrols:hover > button > image { color: rgba(0,0,0,0.6); }
window { font-family: Inter, sans-serif; }
button:not(.circular) { border-radius: 7px; }
entry { border-radius: 8px; }
button.suggested-action { background: #007aff; color: white; }
list, .boxed-list { border-radius: 10px; }
""")
        Gtk.StyleContext.add_provider_for_display(display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    app.connect("startup", load)

if __name__ == "__main__":
    app = ControlCenter()
    mac_style(app)
    raise SystemExit(app.run())
