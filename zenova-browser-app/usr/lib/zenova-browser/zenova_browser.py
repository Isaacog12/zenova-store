"""Zenova Browser — Safari-style GTK4 and WebKitGTK browser."""
from __future__ import annotations
import html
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
        return "https://www.google.com/"
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", value):
        parsed = urlparse(value)
        if parsed.scheme.lower() in {"http", "https"} and parsed.netloc:
            return value
        return "https://www.google.com/search?q=" + quote(value)
    if " " in value or "." not in value:
        return "https://www.google.com/search?q=" + quote(value)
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

START_URI = "zenova:start"
FAVOURITES = [("Google", "https://www.google.com/"), ("YouTube", "https://www.youtube.com/"),
              ("Wikipedia", "https://www.wikipedia.org/"), ("GitHub", "https://github.com/")]
CSS = """
.toolbar { padding: 6px 10px; min-height: 40px; }
.chrome { background: mix(@window_bg_color, @window_fg_color, 0.05); border-bottom: 1px solid alpha(@window_fg_color, 0.14); }
.toolbar button { min-height: 28px; min-width: 28px; padding: 0 4px; }
.lights button { min-width: 12px; min-height: 12px; padding: 0; margin: 0 4px; }
.lights button image { min-width: 12px; min-height: 12px; padding: 0; border-radius: 6px; color: transparent; -gtk-icon-size: 8px; }
.lights button.close image { background: #ff5f57; }
.lights button.minimize image { background: #febc2e; }
.lights button.maximize image { background: #28c840; }
.lights:hover button image { color: rgba(0,0,0,0.6); }
.address { border-radius: 8px; min-height: 30px; background: alpha(@window_fg_color, 0.08); }
.private .address { background: #3a3a3c; color: white; }
.tabbar { padding: 0 6px 5px; }
.tab { border-radius: 7px; min-height: 26px; }
.tab.selected { background: @view_bg_color; box-shadow: 0 1px 2px rgba(0,0,0,0.18); }
.tab button { background: none; box-shadow: none; min-height: 24px; padding: 0 4px; font-weight: normal; }
.side { border-right: 1px solid alpha(@window_fg_color, 0.14); padding: 8px; }
"""

def start_page(history, private: bool) -> str:
    def tiles(items):
        return "".join(
            f'<a href="{html.escape(u)}"><b>{html.escape(t[:1].upper())}</b>{html.escape(t[:24])}</a>'
            for t, u in items)
    recent = {i["uri"]: i.get("title") or i["uri"] for i in reversed(history) if i.get("uri")}
    body = ("<h2>Private Browsing</h2><p>Pages you visit in this window are not saved.</p>" if private
            else f"<h2>Favourites</h2><div>{tiles(FAVOURITES)}</div>")
    if recent and not private:
        body += f"<h2>Recently Visited</h2><div>{tiles([(t, u) for u, t in list(recent.items())[:8]])}</div>"
    return ("<!doctype html><meta charset=utf-8><title>Start Page</title><style>"
            ":root{color-scheme:light dark}body{font:13px system-ui;max-width:640px;margin:56px auto;padding:0 24px}"
            "div{display:grid;grid-template-columns:repeat(auto-fill,88px);gap:18px}"
            "a{color:inherit;text-decoration:none;text-align:center;overflow:hidden}"
            "b{display:flex;align-items:center;justify-content:center;width:64px;height:64px;margin:0 auto 6px;"
            "border-radius:14px;background:rgba(127,127,127,.18);font-size:26px}</style>" + body)

def icon_button(icon, tip, callback):
    button = Gtk.Button(icon_name=icon, tooltip_text=tip)
    button.add_css_class("flat")
    button.connect("clicked", lambda *_: callback())
    return button

class BrowserWindow(Adw.ApplicationWindow):
    def __init__(self, app, private=False):
        super().__init__(application=app, title="Zenova Browser", default_width=1200, default_height=780)
        self.private = private
        self.history = read_json("history.json", [])
        self.bookmarks = read_json("bookmarks.json", [])
        self.session = WebKit.NetworkSession.new_ephemeral() if private else WebKit.NetworkSession.get_default()
        self.session.connect("download-started", self.download_started)
        self.tabs = []  # (view, tab widget, title button)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        chrome = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        chrome.add_css_class("chrome")
        if private:
            chrome.add_css_class("private")
        bar = Gtk.Box(spacing=4)
        bar.add_css_class("toolbar")
        lights = Gtk.WindowControls(side=Gtk.PackType.START)
        lights.set_decoration_layout("close,minimize,maximize:")
        lights.add_css_class("lights")
        bar.append(lights)
        bar.append(icon_button("sidebar-show-symbolic", "Sidebar (Ctrl+Shift+L)", self.toggle_sidebar))
        self.back = icon_button("go-previous-symbolic", "Back", lambda: self.view().go_back())
        self.forward = icon_button("go-next-symbolic", "Forward", lambda: self.view().go_forward())
        bar.append(self.back)
        bar.append(self.forward)
        self.address = Gtk.Entry(hexpand=True, xalign=0.5,
                                 placeholder_text="Search or enter website name")
        self.address.add_css_class("address")
        self.address.connect("activate", self.address_entered)
        self.address.connect("icon-press", lambda *_: self.reload_or_stop())
        clamp = Adw.Clamp(maximum_size=600, hexpand=True, child=self.address)
        bar.append(clamp)
        bar.append(icon_button("bookmark-new-symbolic", "Bookmark (Ctrl+D)", self.add_bookmark))
        bar.append(icon_button("edit-copy-symbolic", "Copy link", self.copy_link))
        bar.append(icon_button("list-add-symbolic", "New tab (Ctrl+T)", self.new_tab))
        chrome.append(Gtk.WindowHandle(child=bar))
        self.tabbar = Gtk.Box(homogeneous=True, spacing=4, visible=False)
        self.tabbar.add_css_class("tabbar")
        chrome.append(self.tabbar)
        root.append(chrome)

        middle = Gtk.Box(vexpand=True)
        self.side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=False, width_request=240)
        self.side.add_css_class("side")
        middle.append(self.side)
        self.stack = Gtk.Stack(hexpand=True, vexpand=True)
        middle.append(self.stack)
        root.append(middle)
        self.set_content(root)

        for name, keys, callback in (
            ("tab", ["<Control>t"], self.new_tab), ("close", ["<Control>w"], lambda: self.close_tab(self.view())),
            ("location", ["<Control>l"], self.address.grab_focus), ("reload", ["<Control>r", "F5"], lambda: self.view().reload()),
            ("bookmark", ["<Control>d"], self.add_bookmark), ("sidebar", ["<Control><Shift>l"], self.toggle_sidebar),
            ("back", ["<Control>bracketleft", "<Alt>Left"], lambda: self.view().go_back()),
            ("forward", ["<Control>bracketright", "<Alt>Right"], lambda: self.view().go_forward()),
            ("zoomin", ["<Control>plus", "<Control>equal"], lambda: self.zoom(0.1)),
            ("zoomout", ["<Control>minus"], lambda: self.zoom(-0.1)), ("zoomreset", ["<Control>0"], lambda: self.zoom(0)),
            ("private", ["<Control><Shift>n"], lambda: BrowserWindow(app, True).present()),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, run=callback: run())
            self.add_action(action)
            app.set_accels_for_action(f"win.{name}", keys)
        self.new_tab()

    def view(self):
        return self.stack.get_visible_child()

    def new_tab(self, uri=START_URI, related=None):
        if related:
            view = WebKit.WebView(related_view=related)
        else:
            view = WebKit.WebView(network_session=self.session)
        tab = Gtk.Box()
        tab.add_css_class("tab")
        close = icon_button("window-close-symbolic", "Close tab", lambda: self.close_tab(view))
        title = Gtk.Button(hexpand=True, child=Gtk.Label(label="Start Page", ellipsize=3))
        title.connect("clicked", lambda *_: self.select(view))
        tab.append(close)
        tab.append(title)
        self.tabbar.append(tab)
        self.stack.add_child(view)
        self.tabs.append((view, tab, title))
        for name in ("title", "uri", "estimated-load-progress", "is-loading"):
            view.connect(f"notify::{name}", lambda *_: self.refresh(view))
        view.connect("load-changed", self.load_changed)
        view.connect("create", lambda source, _nav: self.new_tab(None, source))
        view.connect("close", lambda source: self.close_tab(source))
        self.select(view)
        if uri == START_URI:
            view.load_html(start_page(self.history, self.private), None)
            self.address.grab_focus()
        elif uri:
            view.load_uri(uri)
        return view

    def select(self, view):
        self.stack.set_visible_child(view)
        for other, tab, _title in self.tabs:
            (tab.add_css_class if other is view else tab.remove_css_class)("selected")
        self.tabbar.set_visible(len(self.tabs) > 1)
        self.refresh(view)

    def close_tab(self, view):
        index = next((i for i, t in enumerate(self.tabs) if t[0] is view), None)
        if index is None:
            return
        if len(self.tabs) == 1:
            self.close()
            return
        current = self.view()
        _view, tab, _title = self.tabs.pop(index)
        self.tabbar.remove(tab)
        self.stack.remove(view)
        self.select(self.tabs[max(index - 1, 0)][0] if current is view else current)

    def refresh(self, view):
        for other, _tab, title in self.tabs:
            if other is view:
                title.get_child().set_label(view.get_title() or "Start Page")
        if view is not self.view():
            return
        uri = view.get_uri() or ""
        uri = "" if uri == "about:blank" else uri
        if not (self.address.get_state_flags() & Gtk.StateFlags.FOCUS_WITHIN):
            self.address.set_text(uri)
        loading = view.is_loading()
        self.address.set_progress_fraction(view.get_estimated_load_progress() if loading else 0)
        self.address.set_icon_from_icon_name(Gtk.EntryIconPosition.PRIMARY,
            "channel-secure-symbolic" if uri.startswith("https://") else "system-search-symbolic")
        self.address.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY,
            "process-stop-symbolic" if loading else "view-refresh-symbolic")
        self.back.set_sensitive(view.can_go_back())
        self.forward.set_sensitive(view.can_go_forward())
        self.set_title(view.get_title() or "Zenova Browser")

    def address_entered(self, entry):
        view = self.view()
        address = normalise_address(entry.get_text())
        view.grab_focus()
        view.load_uri(address)

    def reload_or_stop(self):
        view = self.view()
        view.stop_loading() if view.is_loading() else view.reload()

    def load_changed(self, view, event):
        uri = view.get_uri() or ""
        if event == WebKit.LoadEvent.FINISHED and not self.private and uri.startswith(("http://", "https://")):
            self.history = read_json("history.json", [])
            self.history.append({"title": view.get_title() or uri, "uri": uri})
            write_json("history.json", self.history)

    def add_bookmark(self):
        view = self.view()
        uri = view.get_uri() or ""
        if not uri.startswith(("http://", "https://")):
            return
        self.bookmarks = read_json("bookmarks.json", [])
        if all(item.get("uri") != uri for item in self.bookmarks):
            self.bookmarks.append({"title": view.get_title() or uri, "uri": uri})
            write_json("bookmarks.json", self.bookmarks)
        if self.side.get_visible():
            self.fill_sidebar()

    def copy_link(self):
        self.get_clipboard().set(self.view().get_uri() or "")

    def zoom(self, step):
        view = self.view()
        view.set_zoom_level(min(3.0, max(0.5, view.get_zoom_level() + step)) if step else 1.0)

    def toggle_sidebar(self):
        self.side.set_visible(not self.side.get_visible())
        if self.side.get_visible():
            self.fill_sidebar()

    def fill_sidebar(self):
        while child := self.side.get_first_child():
            self.side.remove(child)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        for heading, name in (("Bookmarks", "bookmarks.json"), ("History", "history.json")):
            box.append(Gtk.Label(label=heading, xalign=0, margin_top=8, css_classes=["heading"]))
            for item in reversed(read_json(name, [])[-60:]):
                uri = item.get("uri", "")
                label = Gtk.Label(label=item.get("title") or uri, xalign=0, ellipsize=3, max_width_chars=26)
                row = Gtk.Button(child=label)
                row.add_css_class("flat")
                row.connect("clicked", lambda _b, address=uri: self.view().load_uri(address))
                box.append(row)
        self.side.append(Gtk.ScrolledWindow(vexpand=True, child=box,
                                            hscrollbar_policy=Gtk.PolicyType.NEVER))

    def download_started(self, _session, download):
        download.connect("decide-destination", self.choose_download_destination)

    def choose_download_destination(self, download, suggested):
        downloads = Path.home() / "Downloads"
        downloads.mkdir(parents=True, exist_ok=True)
        target = downloads / (Path(suggested).name or "download")
        stem, suffix, number = target.stem, target.suffix, 1
        while target.exists():
            target = downloads / f"{stem} ({number}){suffix}"
            number += 1
        download.set_destination(str(target))
        return True

def load_styles(_app):
    from gi.repository import Gdk
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS.encode())
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                              Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

def main():
    app = Adw.Application(application_id="name.zenova.Browser")
    app.connect("startup", load_styles)
    app.connect("activate", lambda a: (a.get_active_window() or BrowserWindow(a)).present())
    return app.run(None)

if __name__ == "__main__":
    raise SystemExit(main())
