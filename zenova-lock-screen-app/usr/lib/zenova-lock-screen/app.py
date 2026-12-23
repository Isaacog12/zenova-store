#!/usr/bin/python3
"""Zenova Lock Screen settings application."""
from __future__ import annotations

from pathlib import Path
import subprocess

import gi
gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gio, GLib, Gtk

application_id = "name.zenova.LockScreen"
title = "Zenova Lock Screen"
EXTENSION_ID = "lockscreen@zenova"
EXTENSION_DIR = Path("/usr/share/gnome-shell/extensions") / EXTENSION_ID


class LockScreenApplication(Adw.Application):
    def __init__(self):
        super().__init__(
            application_id=application_id,
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )
        self.settings = Gio.Settings.new("org.gnome.shell")
        self.status = None
        self.switch_row = None

    def do_activate(self):
        window = self.props.active_window
        if window is not None:
            window.present()
            return

        window = Adw.ApplicationWindow(application=self, title=title)
        window.set_default_size(760, 650)
        window.set_size_request(520, 480)

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        toolbar.add_top_bar(header)

        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        page.set_margin_top(28)
        page.set_margin_bottom(32)
        page.set_margin_start(28)
        page.set_margin_end(28)

        hero = Adw.StatusPage(
            icon_name="system-lock-screen-symbolic",
            title="A more considered lock screen",
            description=(
                "A large clock, a clear date, useful at-a-glance widgets and "
                "a crisp wallpaper — integrated into the real GNOME lock screen."
            ),
        )
        hero.set_vexpand(False)
        page.append(hero)

        group = Adw.PreferencesGroup(
            title="Desktop integration",
            description="This changes the lock screen used by the system, not just this app.",
        )
        self.switch_row = Adw.SwitchRow(
            title="Use Zenova Lock Screen",
            subtitle="Enable the Zenova design whenever your session is locked.",
        )
        installed = (EXTENSION_DIR / "metadata.json").is_file()
        self.switch_row.set_sensitive(installed)
        self.switch_row.set_active(self._is_enabled() if installed else False)
        self.switch_row.connect("notify::active", self._on_switch_changed)
        group.add(self.switch_row)
        page.append(group)

        self.status = Gtk.Label(
            label=self._status_text(installed),
            xalign=0,
            wrap=True,
        )
        self.status.add_css_class("dim-label")
        page.append(self.status)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        lock_button = Gtk.Button(label="Lock this session")
        lock_button.add_css_class("suggested-action")
        lock_button.connect("clicked", self._lock_session)
        actions.append(lock_button)
        page.append(actions)

        security_note = Gtk.Label(
            label=(
                "Security stays with GNOME. Zenova changes the lock-screen "
                "presentation while GNOME continues to handle session locking "
                "and password authentication."
            ),
            xalign=0,
            wrap=True,
        )
        security_note.add_css_class("dim-label")
        page.append(security_note)

        clamp = Adw.Clamp(maximum_size=720)
        clamp.set_child(page)
        toolbar.set_content(clamp)
        window.set_content(toolbar)
        window.present()

    def _is_enabled(self) -> bool:
        try:
            return EXTENSION_ID in self.settings.get_strv("enabled-extensions")
        except (TypeError, GLib.Error):
            return False

    def _status_text(self, installed: bool) -> str:
        if not installed:
            return "The extension files are missing. Reinstall Zenova Lock Screen to restore desktop integration."
        if self._is_enabled():
            return "Active. The Zenova lock screen is enabled for this GNOME session."
        return "Installed but inactive. Turn on the switch to make it the system lock screen."

    def _on_switch_changed(self, row, _pspec):
        if not (EXTENSION_DIR / "metadata.json").is_file():
            row.set_active(False)
            self.status.set_text(self._status_text(False))
            return
        enabled = list(self.settings.get_strv("enabled-extensions"))
        if row.get_active():
            if EXTENSION_ID not in enabled:
                enabled.append(EXTENSION_ID)
        else:
            enabled = [item for item in enabled if item != EXTENSION_ID]
        if not self.settings.set_strv("enabled-extensions", enabled):
            row.set_active(not row.get_active())
            self.status.set_text("GNOME rejected the extension setting. No change was made.")
            return
        self.status.set_text(self._status_text(True))

    def _lock_session(self, _button):
        result = subprocess.run(
            ["loginctl", "lock-session"],
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode:
            self.status.set_text(
                "Could not request a session lock: " + (result.stderr.strip() or "loginctl failed.")
            )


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

def main() -> int:
    app = LockScreenApplication()
    mac_style(app)
    return app.run(None)


if __name__ == "__main__":
    raise SystemExit(main())
