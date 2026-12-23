#!/usr/bin/python3
from __future__ import annotations
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gio, Gtk

APP_ID = "name.zenova.DesktopWidgets"
SCHEMA_ID = "org.gnome.shell.extensions.zenova-desktop-widgets"
SCHEMA_DIR = "/usr/share/gnome-shell/extensions/desktop-widgets@zenova/schemas"

def settings():
    source = Gio.SettingsSchemaSource.new_from_directory(
        SCHEMA_DIR, Gio.SettingsSchemaSource.get_default(), False
    )
    schema = source.lookup(SCHEMA_ID, True)
    if schema is None:
        raise RuntimeError("Desktop Widgets settings schema is missing.")
    return Gio.Settings.new_full(schema, None, None)

class DesktopWidgets(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="name.zenova.DesktopWidgets")
        self.config = None

    def do_activate(self):
        if self.get_active_window():
            self.get_active_window().present()
            return
        self.config = settings()
        window = Gtk.ApplicationWindow(application=self, title="Zenova Desktop Widgets")
        window.set_default_size(520, 540)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16,
                      margin_top=24, margin_bottom=24, margin_start=26, margin_end=26)
        heading = Gtk.Label(label="Desktop Widgets")
        heading.add_css_class("title-1")
        heading.set_xalign(0)
        box.append(heading)
        intro = Gtk.Label(
            label="Choose which lightweight widgets appear on your desktop. "
                  "Changes apply immediately and persist between logins.",
            wrap=True, xalign=0
        )
        intro.add_css_class("dim-label")
        box.append(intro)
        for key, title, subtitle in [
            ("show-clock", "Clock", "A live 12/24-hour desktop clock"),
            ("show-date", "Date", "Today's date beneath the clock"),
            ("show-notes", "Sticky note", "A small personal note on the desktop"),
        ]:
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            label = Gtk.Label(label=title, xalign=0)
            row.append(label)
            hint = Gtk.Label(label=subtitle, xalign=0)
            hint.add_css_class("dim-label")
            row.append(hint)
            switch = Gtk.Switch(active=self.config.get_boolean(key),
                                halign=Gtk.Align.END, valign=Gtk.Align.CENTER)
            switch.connect("notify::active",
                           lambda control, _pspec, setting=key:
                           self.config.set_boolean(setting, control.get_active()))
            item = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            item.append(row)
            item.append(switch)
            box.append(item)
        box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        box.append(Gtk.Label(label="Sticky note text", xalign=0))
        self.note = Gtk.TextView()
        self.note.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.note.get_buffer().set_text(self.config.get_string("note-text"))
        scroll = Gtk.ScrolledWindow(min_content_height=110, child=self.note)
        box.append(scroll)
        save = Gtk.Button(label="Save Note")
        save.add_css_class("suggested-action")
        save.connect("clicked", self.save_note)
        box.append(save)
        box.append(Gtk.Label(label="Desktop position", xalign=0))
        self.position = Gtk.DropDown.new_from_strings(
            ["Top left", "Top right", "Bottom left", "Bottom right"]
        )
        positions = ["top-left", "top-right", "bottom-left", "bottom-right"]
        current = self.config.get_string("position")
        self.position.set_selected(positions.index(current) if current in positions else 1)
        self.position.connect("notify::selected", self.save_position)
        box.append(self.position)
        window.set_child(box)
        window.present()

    def save_note(self, *_):
        buffer = self.note.get_buffer()
        start, end = buffer.get_bounds()
        self.config.set_string("note-text", buffer.get_text(start, end, True))
    def save_position(self, *_):
        self.config.set_string("position", ["top-left", "top-right", "bottom-left", "bottom-right"][self.position.get_selected()])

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
    app = DesktopWidgets()
    mac_style(app)
    raise SystemExit(app.run(None))
