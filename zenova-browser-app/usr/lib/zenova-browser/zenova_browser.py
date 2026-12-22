"""Zenova Browser — Safari-inspired GTK4 and WebKitGTK browser."""
from __future__ import annotations
import json
import re
from pathlib import Path
from urllib.parse import quote, urlparse
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("WebKit", "6.0")
from gi.repository import Adw, Gio, Gtk, WebKit

APP_ID = "name.zenova.Browser"
DATA_DIR = Path.home() / ".local/share/zenova-browser"

def normalise_address(value: str) -> str:
    value = value.strip()
    if not value:
        return "https://duckduckgo.com/"
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", value):
        return value
    if " " in value or "." not in value:
        return "https://duckduckgo.com/?q=" + quote(value)
    return "https://" + value

def read_json(name: str, fallback):
    try:
        value = json.loads((DATA_DIR / name).read_text(encoding="utf-8"))
        return value if isinstance(value, list) else fallback
    except (OSError, ValueError):
        return fallback

def write_json(name: str, value):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    target = DATA_DIR / name
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(value[-500:], indent=2), encoding="utf-8")
    temporary.replace(target)

class BrowserWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Zenova Browser", default_width=1200, default_height=780)
        self.history = read_json("history.json", [])
        self.bookmarks = read_json("bookmarks.json", [])
        self.private = False
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        header = Adw.HeaderBar()
        self.back = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text="Back")
        self.forward = Gtk.Button(icon_name="go-next-symbolic", tooltip_text="Forward")
        self.reload = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Reload")
        self.home = Gtk.Button(icon_name="go-home-symbolic", tooltip_text="Home")
        for button in (self.back, self.forward, self.reload, self.home):
            header.pack_start(button)
        self.address = Gtk.Entry(hexpand=True, placeholder_text="Search or enter website address")
        self.address.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "security-high-symbolic")
        header.set_title_widget(self.address)
        self.bookmark = Gtk.Button(icon_name="bookmark-new-symbolic", tooltip_text="Bookmark this page")
        self.private_button = Gtk.ToggleButton(label="Private")
        self.new_tab_button = Gtk.Button(icon_name="tab-new-symbolic", tooltip_text="New tab")
        header.pack_end(self.bookmark)
        header.pack_end(self.private_button)
        header.pack_end(self.new_tab_button)
        root.append(header)
        self.tabs = Gtk.Notebook(scrollable=True, hexpand=True, vexpand=True)
        root.append(self.tabs)
        self.status = Gtk.Label(label="Ready", xalign=0, margin_start=12, margin_top=4, margin_bottom=4, css_classes=["dim-label"])
        root.append(self.status)
        self.set_content(root)
        self.back.connect("clicked", lambda *_: self.active_view() and self.active_view().go_back())
        self.forward.connect("clicked", lambda *_: self.active_view() and self.active_view().go_forward())
        self.reload.connect("clicked", lambda *_: self.active_view() and self.active_view().reload())
        self.home.connect("clicked", lambda *_: self.navigate("https://duckduckgo.com/"))
        self.address.connect("activate", lambda entry: self.navigate(normalise_address(entry.get_text())))
        self.bookmark.connect("clicked", self.add_bookmark)
        self.new_tab_button.connect("clicked", lambda *_: self.new_tab())
        self.private_button.connect("toggled", self.toggle_private)
        self.new_tab()

    def active_view(self):
        page = self.tabs.get_nth_page(self.tabs.get_current_page())
        return page if page else None

    def new_tab(self, uri="https://duckduckgo.com/", private=None):
        private = self.private if private is None else private
        context = WebKit.WebContext.new_ephemeral() if private else WebKit.WebContext.get_default()
        view = WebKit.WebView.new_with_context(context)
        view.set_hexpand(True)
        view.set_vexpand(True)
        view.connect("load-changed", self.load_changed)
        view.connect("load-failed", self.load_failed)
        view.connect("download-started", self.download_started)
        label = Gtk.Label(label="Private tab" if private else "New tab")
        page = self.tabs.append_page(view, label)
        self.tabs.set_tab_reorderable(view, True)
        self.tabs.set_current_page(page)
        view.load_uri(uri)
        return view

    def navigate(self, uri):
        view = self.active_view()
        if view:
            view.load_uri(uri)

    def load_changed(self, view, event):
        uri = view.get_uri() or ""
        if event == WebKit.LoadEvent.COMMITTED:
            if self.tabs.get_current_page() >= 0:
                self.address.set_text(uri)
            if uri.startswith(("http://", "https://")) and not self.private:
                self.history.append({"uri": uri})
                write_json("history.json", self.history)
        elif event == WebKit.LoadEvent.FINISHED:
            title = view.get_title() or "Zenova Browser"
            index = self.tabs.page_num(view)
            tab_label = self.tabs.get_tab_label(view)
            if isinstance(tab_label, Gtk.Label):
                tab_label.set_text(title[:24])
            self.status.set_text(uri)

    def load_failed(self, _view, _event, uri, error):
        self.status.set_text(f"Could not load {uri}: {error.message}")
        return False

    def add_bookmark(self, *_):
        view = self.active_view()
        if not view or not view.get_uri():
            return
        item = {"title": view.get_title() or view.get_uri(), "uri": view.get_uri()}
        if item not in self.bookmarks:
            self.bookmarks.append(item)
            write_json("bookmarks.json", self.bookmarks)
            self.status.set_text("Bookmark saved.")

    def toggle_private(self, button):
        enabled = button.get_active()
        self.private = enabled
        self.status.set_text("Private mode: history and bookmarks are not saved for private tabs." if enabled else "Private mode off.")
        self.new_tab(private=enabled)

    def download_started(self, _view, download):
        downloads = Path.home() / "Downloads"
        downloads.mkdir(parents=True, exist_ok=True)
        download.connect("decide-destination", self.choose_download_destination)
        self.status.set_text("Download started.")

    def choose_download_destination(self, download, suggested):
        downloads = Path.home() / "Downloads"
        name = Path(suggested).name or "download"
        target = downloads / name
        stem, suffix, number = target.stem, target.suffix, 1
        while target.exists():
            target = downloads / f"{stem} ({number}){suffix}"
            number += 1
        download.set_destination(target.as_uri())
        return True

def main():
    app = Adw.Application(application_id=APP_ID)
    app.connect("activate", lambda a: (a.get_active_window() or BrowserWindow(a)).present())
    return app.run(None)

if __name__ == "__main__":
    raise SystemExit(main())
