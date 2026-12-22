"""GTK4/Libadwaita desktop interface for Zenova Notes."""
from __future__ import annotations
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, Gtk, GLib, Pango
from zenova_notes.storage import NotesStore

class NotesWindow(Adw.ApplicationWindow):
    def __init__(self, application):
        super().__init__(application=application, title="Zenova Notes")
        self.set_default_size(1040, 700)
        self.store = NotesStore()
        self.current_id = None
        self._loading = False

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.set_title_widget(Gtk.Label(label="Zenova Notes"))
        toolbar.add_top_bar(header)
        self.set_content(toolbar)

        shell = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        toolbar.set_content(shell)
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        sidebar.set_size_request(280, -1)
        sidebar.set_margin_top(14)
        sidebar.set_margin_bottom(14)
        sidebar.set_margin_start(14)
        sidebar.set_margin_end(10)
        sidebar.add_css_class("sidebar")
        shell.append(sidebar)

        top = Gtk.Box(spacing=8)
        heading = Gtk.Label(label="Your Notes", xalign=0)
        heading.add_css_class("title-2")
        heading.set_hexpand(True)
        top.append(heading)
        new_button = Gtk.Button.new_from_icon_name("list-add-symbolic")
        new_button.set_tooltip_text("Create a new note")
        new_button.add_css_class("suggested-action")
        new_button.connect("clicked", self._new_note)
        top.append(new_button)
        sidebar.append(top)

        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text("Search your notes…")
        self.search.connect("search-changed", self._refresh_list)
        sidebar.append(self.search)

        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        self.note_list = Gtk.ListBox()
        self.note_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.note_list.add_css_class("navigation-sidebar")
        self.note_list.connect("row-selected", self._selected)
        scroller.set_child(self.note_list)
        sidebar.append(scroller)

        editor = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        editor.set_hexpand(True)
        editor.set_margin_top(24)
        editor.set_margin_bottom(18)
        editor.set_margin_start(22)
        editor.set_margin_end(22)
        shell.append(editor)

        actions = Gtk.Box(spacing=8)
        actions.set_halign(Gtk.Align.END)
        self.status = Gtk.Label(label="Saved locally")
        self.status.add_css_class("dim-label")
        self.status.set_hexpand(True)
        self.status.set_xalign(0)
        actions.append(self.status)
        self.export_button = Gtk.Button(label="Export Markdown")
        self.export_button.connect("clicked", self._export)
        actions.append(self.export_button)
        self.delete_button = Gtk.Button(label="Delete")
        self.delete_button.add_css_class("destructive-action")
        self.delete_button.connect("clicked", self._delete)
        actions.append(self.delete_button)
        editor.append(actions)

        self.title_entry = Gtk.Entry()
        self.title_entry.set_placeholder_text("Note title")
        self.title_entry.add_css_class("title-1")
        self.title_entry.connect("changed", self._changed)
        editor.append(self.title_entry)

        text_scroll = Gtk.ScrolledWindow()
        text_scroll.set_vexpand(True)
        self.body_view = Gtk.TextView()
        self.body_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.body_view.set_top_margin(14)
        self.body_view.set_bottom_margin(14)
        self.body_view.set_left_margin(14)
        self.body_view.set_right_margin(14)
        self.body_view.add_css_class("zenova-note-editor")
        self.body_view.get_buffer().connect("changed", self._changed)
        text_scroll.set_child(self.body_view)
        editor.append(text_scroll)

        self.hint = Gtk.Label(label="Your notes stay on this device. No account or internet required.")
        self.hint.add_css_class("dim-label")
        self.hint.set_xalign(0)
        editor.append(self.hint)

        self._refresh_list()
        notes = self.store.list_notes()
        if notes:
            self._load_note(notes[0]["id"])
        else:
            self._new_note()

    def _refresh_list(self, *_):
        selected = self.current_id
        while row := self.note_list.get_first_child():
            self.note_list.remove(row)
        for note in self.store.list_notes(self.search.get_text()):
            row = Gtk.ListBoxRow()
            row.note_id = note["id"]
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            box.set_margin_top(10); box.set_margin_bottom(10)
            box.set_margin_start(12); box.set_margin_end(12)
            title = Gtk.Label(label=note["title"] or "Untitled", xalign=0)
            title.add_css_class("heading")
            preview = Gtk.Label(label=(note["body"].strip().splitlines() or ["No additional text"])[0][:72], xalign=0)
            preview.add_css_class("dim-label")
            preview.add_css_class("caption")
            preview.set_ellipsize(Pango.EllipsizeMode.END)
            box.append(title); box.append(preview)
            row.set_child(box)
            self.note_list.append(row)
            if note["id"] == selected:
                self.note_list.select_row(row)

    def _load_note(self, note_id):
        note = self.store.get(note_id)
        if not note:
            return
        self._loading = True
        self.current_id = note_id
        self.title_entry.set_text(note["title"])
        self.body_view.get_buffer().set_text(note["body"])
        self._loading = False
        self.status.set_text("Saved locally")
        self.delete_button.set_sensitive(True)
        self.export_button.set_sensitive(True)

    def _selected(self, _list, row):
        if row is not None and hasattr(row, "note_id") and row.note_id != self.current_id:
            self._load_note(row.note_id)

    def _new_note(self, *_):
        note_id = self.store.create()
        self.current_id = None
        self._refresh_list()
        self._load_note(note_id)
        self.title_entry.grab_focus()
        self.title_entry.select_region(0, -1)

    def _changed(self, *_):
        if self._loading or self.current_id is None:
            return
        start, end = self.body_view.get_buffer().get_bounds()
        body = self.body_view.get_buffer().get_text(start, end, True)
        self.store.save(self.current_id, self.title_entry.get_text(), body)
        self.status.set_text("Saved locally")
        self._refresh_list()

    def _delete(self, *_):
        if self.current_id is None:
            return
        self.store.delete(self.current_id)
        self.current_id = None
        self._refresh_list()
        notes = self.store.list_notes()
        if notes:
            self._load_note(notes[0]["id"])
        else:
            self._new_note()

    def _export(self, *_):
        if self.current_id is None:
            return
        dialog = Gtk.FileChooserNative.new(
            "Export note", self, Gtk.FileChooserAction.SAVE, "Save", "Cancel"
        )
        dialog.set_current_name("note.md")
        dialog.connect("response", self._export_response)
        dialog.show()

    def _export_response(self, dialog, response):
        if response == Gtk.ResponseType.ACCEPT:
            file = dialog.get_file()
            if file is not None and file.get_path():
                try:
                    content = self.store.export_markdown(self.current_id)
                    with open(file.get_path(), "w", encoding="utf-8") as stream:
                        stream.write(content)
                    self.status.set_text("Markdown exported")
                except (OSError, KeyError) as error:
                    self.status.set_text(f"Export failed: {error}")
        dialog.destroy()

class NotesApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id="name.zenova.Notes", flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
    def do_activate(self):
        window = self.props.active_window or NotesWindow(self)
        window.present()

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

def main():
    app = NotesApp()
    mac_style(app)
    return app.run(None)
