#!/usr/bin/python3
from __future__ import annotations
from pathlib import Path
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gio, Gtk

APP_ID = "name.zenova.MissionControl"
SCHEMA_ID = "org.gnome.shell.extensions.zenova-mission-control"
SCHEMA_DIR = "/usr/share/gnome-shell/extensions/mission-control@zenova/schemas"
DEFAULT_ACCEL = "<Super>Up"

def load_settings():
    source = Gio.SettingsSchemaSource.new_from_directory(
        SCHEMA_DIR, Gio.SettingsSchemaSource.get_default(), False
    )
    schema = source.lookup(SCHEMA_ID, True)
    if schema is None:
        raise RuntimeError("Mission Control settings schema is unavailable.")
    return Gio.Settings.new_full(schema, None, None)

class MissionControl(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="name.zenova.MissionControl")
        self.settings = None

    def do_activate(self):
        window = self.get_active_window()
        if window:
            window.present()
            return
        self.settings = load_settings()
        window = Gtk.ApplicationWindow(application=self, title="Zenova Mission Control")
        window.set_default_size(560, 420)
        window.set_resizable(False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16,
                      margin_top=28, margin_bottom=28, margin_start=30, margin_end=30)
        title = Gtk.Label(label="Mission Control")
        title.add_css_class("title-1")
        title.set_xalign(0)
        box.append(title)
        description = Gtk.Label(
            label="Use GNOME's native overview to see open windows and workspaces. "
                  "This app configures the keyboard shortcut; it does not replace "
                  "the desktop compositor or workspace manager.",
            wrap=True, xalign=0
        )
        description.add_css_class("dim-label")
        box.append(description)
        box.append(Gtk.Label(label="Show overview shortcut", xalign=0))
        self.shortcut = Gtk.Entry()
        self.shortcut.set_text(self.settings.get_string("show-overview"))
        self.shortcut.set_placeholder_text("<Super>Up")
        box.append(self.shortcut)
        self.status = Gtk.Label(label="Changes apply immediately after you save.", xalign=0)
        self.status.add_css_class("dim-label")
        box.append(self.status)
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        apply_button = Gtk.Button(label="Save Shortcut")
        apply_button.add_css_class("suggested-action")
        apply_button.connect("clicked", self.save_shortcut)
        reset_button = Gtk.Button(label="Restore Default")
        reset_button.connect("clicked", self.restore_default)
        actions.append(apply_button)
        actions.append(reset_button)
        box.append(actions)
        window.set_child(box)
        window.present()

    def save_shortcut(self, *_args):
        value = self.shortcut.get_text().strip()
        if value:
            parsed = Gtk.accelerator_parse(value)
            if not parsed or not parsed[0]:
                self.status.set_text("That shortcut is not valid. Try <Super>Up.")
                return
        self.settings.set_string("show-overview", value)
        self.status.set_text("Shortcut saved. Leave it blank to disable the shortcut.")

    def restore_default(self, *_args):
        self.shortcut.set_text(DEFAULT_ACCEL)
        self.settings.set_string("show-overview", DEFAULT_ACCEL)
        self.status.set_text("Default shortcut restored.")

def main():
    return MissionControl().run(None)

if __name__ == "__main__":
    raise SystemExit(main())
