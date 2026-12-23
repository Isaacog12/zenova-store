"""Zenova Files — lightweight GTK4 file manager."""
from __future__ import annotations
import os
import shutil
import time
from pathlib import Path
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, Gtk

try:
    from gi.repository import GLib
except ImportError:
    GLib = None

APP_ID = "name.zenova.Files"

def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return "—"

def open_path(path: Path) -> None:
    Gio.AppInfo.launch_default_for_uri(path.as_uri(), None)

def copy_or_move(source: Path, destination: Path, move: bool = False) -> Path:
    source = source.resolve(strict=True)
    destination = destination.resolve()
    if source == destination or destination.exists():
        raise FileExistsError("The destination already exists or is the source itself.")
    if source.is_dir() and destination.is_relative_to(source):
        raise ValueError("A folder cannot be copied or moved inside itself.")
    if move:
        shutil.move(str(source), str(destination))
    elif source.is_dir():
        shutil.copytree(source, destination, symlinks=True)
    else:
        shutil.copy2(source, destination, follow_symlinks=False)
    return destination

CSS = """
.side { background: mix(@window_bg_color, @window_fg_color, 0.06); border-right: 1px solid alpha(@window_fg_color, 0.12); padding: 0 10px 10px; }
.side list { background: none; }
.side row { border-radius: 6px; padding: 4px 8px; }
.side row:selected { background: alpha(@window_fg_color, 0.12); color: @window_fg_color; }
.side row image { color: #007aff; }
.side .section { font-size: 11px; font-weight: 700; opacity: 0.55; margin: 8px 8px 4px; }
.pane { background: @view_bg_color; }
flowboxchild { border-radius: 8px; padding: 6px; }
flowboxchild:selected, .files row:selected { background: #0a64d8; color: white; }
.files row:nth-child(even):not(:selected) { background: alpha(@window_fg_color, 0.04); }
.column { border-right: 1px solid alpha(@window_fg_color, 0.12); }
.columns-head { border-bottom: 1px solid alpha(@window_fg_color, 0.12); font-size: 11px; }
.footer button { min-height: 18px; padding: 0 4px; font-weight: normal; }
.footer { border-top: 1px solid alpha(@window_fg_color, 0.12); padding: 3px 12px; font-size: 11px; }
"""

def free_name(folder: Path, name: str) -> Path:
    target, number = folder / name, 1
    stem, suffix = Path(name).stem, Path(name).suffix
    while target.exists():
        target = folder / f"{stem} copy{'' if number == 1 else f' {number}'}{suffix}"
        number += 1
    return target

class FilesWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Zenova Files", default_width=1080, default_height=700)
        self.current = Path.home()
        self.past: list[Path] = []
        self.future: list[Path] = []
        self.clipboard: tuple[list[Path], bool] = ([], False)
        self.paths: list[Path] = []
        self.hidden = False
        self.sort = (0, False)
        self.column_pick: Path | None = None

        root = Gtk.Box()
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=190)
        side.add_css_class("side")
        lights = Gtk.WindowControls(side=Gtk.PackType.START, height_request=46, halign=Gtk.Align.START)
        side.append(Gtk.WindowHandle(child=lights))
        side.append(Gtk.Label(label="Favourites", xalign=0, css_classes=["section"]))
        self.places = Gtk.ListBox()
        home = Path.home()
        for name, icon, path in (("Home", "user-home-symbolic", home),
                *((n, f"folder-{i}-symbolic", home / n) for n, i in (("Documents", "documents"),
                  ("Downloads", "download"), ("Pictures", "pictures"), ("Music", "music"), ("Videos", "videos"))),
                ("Computer", "drive-harddisk-symbolic", Path("/"))):
            if not path.is_dir():
                continue
            line = Gtk.Box(spacing=8)
            line.append(Gtk.Image.new_from_icon_name(icon))
            line.append(Gtk.Label(label=name))
            row = Gtk.ListBoxRow(child=line)
            row.path = path
            self.drop_on(row, path)
            self.places.append(row)
        self.places.connect("row-activated", lambda _l, row: self.navigate(row.path))
        side.append(self.places)
        root.append(side)

        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        main.add_css_class("pane")
        bar = Adw.HeaderBar(show_start_title_buttons=False, show_end_title_buttons=False)
        self.back = self.tool("go-previous-symbolic", "Back", self.go_back)
        self.forward = self.tool("go-next-symbolic", "Forward", self.go_forward)
        bar.pack_start(self.back)
        bar.pack_start(self.forward)
        self.heading = Gtk.Label(css_classes=["heading"])
        bar.set_title_widget(self.heading)
        self.search = Gtk.SearchEntry(placeholder_text="Search", width_chars=16)
        self.search.connect("search-changed", lambda *_: self.render())
        bar.pack_end(self.search)
        bar.pack_end(self.tool("user-trash-symbolic", "Move to Trash", self.trash))
        bar.pack_end(self.tool("folder-new-symbolic", "New folder", self.new_folder))
        switch = Gtk.Box(css_classes=["linked"])
        self.modes = {}
        for mode, icon, tip in (("grid", "view-grid-symbolic", "Icons"), ("list", "view-list-symbolic", "List"),
                                ("columns", "view-dual-symbolic", "Columns")):
            button = Gtk.ToggleButton(icon_name=icon, tooltip_text=tip)
            if self.modes:
                button.set_group(self.modes["grid"])
            else:
                button.set_active(True)
            button.connect("toggled", lambda b: b.get_active() and self.render())
            self.modes[mode] = button
            switch.append(button)
        bar.pack_start(switch)
        main.append(bar)

        self.grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.MULTIPLE, valign=Gtk.Align.START,
                                homogeneous=True, max_children_per_line=12, activate_on_single_click=False,
                                margin_top=12, margin_start=12, margin_end=12)
        self.grid.connect("child-activated", lambda _g, child: self.open_item(child.path))
        self.listing = Gtk.ListBox(selection_mode=Gtk.SelectionMode.MULTIPLE, activate_on_single_click=False)
        self.listing.add_css_class("files")
        self.listing.connect("row-activated", lambda _l, row: self.open_item(row.path))
        self.views = Gtk.Stack(vexpand=True)
        table = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        header = Gtk.Box(spacing=8)
        header.add_css_class("columns-head")
        for index, (label, width) in enumerate((("Name", 0), ("Date Modified", 18), ("Size", 10), ("Kind", 18))):
            button = Gtk.Button(child=Gtk.Label(label=label, xalign=0, width_chars=width or -1),
                                hexpand=not width, css_classes=["flat"])
            button.connect("clicked", lambda _b, column=index: self.sort_by(column))
            header.append(button)
        table.append(header)
        table.append(Gtk.ScrolledWindow(child=self.listing, vexpand=True))
        self.columns = Gtk.Box()
        self.column_scroll = Gtk.ScrolledWindow(child=self.columns)
        for name, widget in (("grid", Gtk.ScrolledWindow(child=self.grid)), ("list", table),
                             ("columns", self.column_scroll)):
            self.views.add_named(widget, name)
        main.append(self.views)
        self.crumbs = Gtk.Box()
        self.crumbs.add_css_class("footer")
        main.append(Gtk.ScrolledWindow(child=self.crumbs, vscrollbar_policy=Gtk.PolicyType.NEVER))
        self.status = Gtk.Label(xalign=0, ellipsize=2)
        self.status.add_css_class("footer")
        main.append(self.status)
        root.append(main)
        self.set_content(root)

        self.menu = Gio.Menu()
        for section in ((("Open", "open"),), (("New Folder", "new"), ("Rename", "rename")),
                        (("Copy", "copy"), ("Cut", "cut"), ("Paste", "paste")),
                        (("Move to Trash", "trash"), ("Show Hidden Files", "hidden"))):
            group = Gio.Menu()
            for label, action in section:
                group.append(label, f"win.{action}")
            self.menu.append_section(None, group)
        for name, keys, callback in (
            ("open", ["<Control>o"], lambda: [self.open_item(p) for p in self.selection()[:1]]),
            ("new", ["<Control><Shift>n"], self.new_folder), ("rename", ["F2"], self.rename),
            ("copy", ["<Control>c"], lambda: self.take(False)), ("cut", ["<Control>x"], lambda: self.take(True)),
            ("paste", ["<Control>v"], self.paste), ("trash", ["Delete"], self.trash),
            ("hidden", ["<Control>h"], self.toggle_hidden),
            ("look", ["space"], self.quick_look),
            ("back", ["<Alt>Left"], self.go_back), ("forward", ["<Alt>Right"], self.go_forward),
            ("up", ["<Alt>Up"], lambda: self.navigate(self.current.parent)),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, run=callback: run())
            self.add_action(action)
            app.set_accels_for_action(f"win.{name}", keys)
        click = Gtk.GestureClick(button=3)
        click.connect("pressed", self.context_menu)
        self.views.add_controller(click)
        self.navigate(self.current, remember=False)

    def tool(self, icon, tip, callback):
        button = Gtk.Button(icon_name=icon, tooltip_text=tip)
        button.connect("clicked", lambda *_: callback())
        return button

    def message(self, text):
        self.status.set_text(text)

    def navigate(self, path: Path, remember: bool = True):
        try:
            target = path.expanduser().resolve(strict=True)
            if not target.is_dir() or not os.access(target, os.R_OK):
                raise PermissionError("not a readable folder")
        except (OSError, RuntimeError) as exc:
            self.message(f"Cannot open folder: {exc}")
            return False
        if remember and target != self.current:
            self.past.append(self.current)
            self.future.clear()
        self.current = target
        self.search.set_text("")
        self.render()
        return True

    def go_back(self):
        if self.past:
            here = self.current
            if self.navigate(self.past.pop(), remember=False):
                self.future.append(here)
                self.render()

    def go_forward(self):
        if self.future:
            here = self.current
            if self.navigate(self.future.pop(), remember=False):
                self.past.append(here)
                self.render()

    def render(self):
        for view in (self.grid, self.listing, self.columns):
            while child := view.get_first_child():
                view.remove(child)
        mode = self.mode()
        self.column_pick = None
        self.views.set_visible_child_name(mode)
        self.heading.set_text(self.current.name or "Computer")
        self.back.set_sensitive(bool(self.past))
        self.forward.set_sensitive(bool(self.future))
        self.places.unselect_all()
        row = self.places.get_first_child()
        while row:
            if row.path == self.current:
                self.places.select_row(row)
            row = row.get_next_sibling()
        query = self.search.get_text().casefold()
        try:
            entries = sorted(self.current.iterdir(), key=lambda p: (not p.is_dir(), p.name.casefold()))
            free = human_size(shutil.disk_usage(self.current).free)
        except OSError as exc:
            self.message(f"Cannot list this folder: {exc}")
            return
        self.paths = [p for p in entries if query in p.name.casefold()
                      and (self.hidden or not p.name.startswith("."))]
        if mode == "list":
            column, reverse = self.sort

            def key(path):
                try:
                    info = path.stat()
                except OSError:
                    return (0, "")
                return ((0, path.name.casefold()), (info.st_mtime, ""), (info.st_size, ""),
                        (0, path.suffix.casefold()))[column]

            self.paths.sort(key=key, reverse=reverse)
        if mode == "columns":
            self.build_columns()
        else:
            for path in self.paths:
                self.add_item(path, mode == "list")
        self.build_crumbs()
        self.message(f"{len(self.paths)} items, {free} available")

    def add_item(self, path: Path, as_list: bool):
        folder = path.is_dir()
        kind, _uncertain = Gio.content_type_guess(path.name, None)
        icon = Gtk.Image.new_from_gicon(Gio.content_type_get_icon("inode/directory" if folder else kind))
        try:
            info = path.stat()
        except OSError:
            info = None
        if not folder and kind.startswith("image/") and info and info.st_size < 4_000_000:
            icon.set_from_file(str(path))
        icon.set_pixel_size(20 if as_list else 64)
        box = Gtk.Box(spacing=8, orientation=Gtk.Orientation.HORIZONTAL if as_list else Gtk.Orientation.VERTICAL)
        box.append(icon)
        name = Gtk.Label(label=path.name, ellipsize=2, max_width_chars=14)
        box.append(name)
        if as_list:
            name.set_xalign(0)
            name.set_hexpand(True)
            modified = time.strftime("%d %b %Y, %H:%M", time.localtime(info.st_mtime)) if info else "—"
            size = "—" if folder or not info else human_size(info.st_size)
            for text, width in ((modified, 18), (size, 10),
                                ("Folder" if folder else Gio.content_type_get_description(kind), 18)):
                box.append(Gtk.Label(label=text, width_chars=width, max_width_chars=width,
                                     ellipsize=3, xalign=0))
            child = Gtk.ListBoxRow(child=box)
            child.path = path
            self.drag_item(child, path)
            self.listing.append(child)
        else:
            box.set_tooltip_text(path.name)
            child = Gtk.FlowBoxChild(child=box)
            child.path = path
            self.drag_item(child, path)
            self.grid.append(child)

    def mode(self) -> str:
        return next(name for name, button in self.modes.items() if button.get_active())

    def selection(self) -> list[Path]:
        if self.mode() == "list":
            return [row.path for row in self.listing.get_selected_rows()]
        if self.mode() == "columns":
            return [self.column_pick] if self.column_pick else []
        return [child.path for child in self.grid.get_selected_children()]

    def sort_by(self, column: int):
        self.sort = (column, self.sort == (column, False))
        self.render()

    def build_columns(self):
        trail = [p for p in reversed((self.current, *self.current.parents))][-2:]
        for folder in trail:
            self.add_column(folder)

    def add_column(self, folder: Path):
        box = Gtk.ListBox(css_classes=["files"])
        try:
            entries = sorted(folder.iterdir(), key=lambda p: (not p.is_dir(), p.name.casefold()))
        except OSError:
            entries = []
        for path in entries:
            if path.name.startswith(".") and not self.hidden:
                continue
            line = Gtk.Box(spacing=6)
            kind, _ = Gio.content_type_guess(path.name, None)
            line.append(Gtk.Image.new_from_gicon(
                Gio.content_type_get_icon("inode/directory" if path.is_dir() else kind)))
            line.append(Gtk.Label(label=path.name, xalign=0, hexpand=True, ellipsize=2))
            if path.is_dir():
                line.append(Gtk.Image.new_from_icon_name("go-next-symbolic"))
            row = Gtk.ListBoxRow(child=line)
            row.path = path
            self.drag_item(row, path)
            box.append(row)
            if path == self.current:
                box.select_row(row)
        scroll = Gtk.ScrolledWindow(child=box, width_request=230, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.add_css_class("column")
        box.connect("row-activated", lambda _b, row: self.pick_column(scroll, row.path))
        self.columns.append(scroll)

    def pick_column(self, column, path: Path):
        while (extra := column.get_next_sibling()) is not None:
            self.columns.remove(extra)
        if self.column_pick == path and not path.is_dir():
            self.open_item(path)
            return
        self.column_pick = path
        if path.is_dir():
            self.add_column(path)
            GLib.timeout_add(80, self.scroll_right)

    def scroll_right(self) -> bool:
        adjustment = self.column_scroll.get_hadjustment()
        adjustment.set_value(adjustment.get_upper())
        return False

    def build_crumbs(self):
        while child := self.crumbs.get_first_child():
            self.crumbs.remove(child)
        for folder in reversed((self.current, *self.current.parents)):
            if self.crumbs.get_first_child():
                self.crumbs.append(Gtk.Label(label="›"))
            button = Gtk.Button(label=folder.name or "Computer", css_classes=["flat"])
            button.connect("clicked", lambda _b, target=folder: self.navigate(target))
            self.drop_on(button, folder)
            self.crumbs.append(button)

    def drag_item(self, widget, path: Path):
        from gi.repository import Gdk, GObject
        source = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
        source.connect("prepare", lambda *_: Gdk.ContentProvider.new_for_value(
            GObject.Value(str, str(path))))
        widget.add_controller(source)
        if path.is_dir():
            self.drop_on(widget, path)

    def drop_on(self, widget, folder: Path):
        from gi.repository import Gdk, GObject
        target = Gtk.DropTarget.new(GObject.TYPE_STRING, Gdk.DragAction.MOVE)
        target.connect("drop", lambda _t, value, _x, _y: self.move_into(Path(value), folder))
        widget.add_controller(target)

    def move_into(self, source: Path, folder: Path) -> bool:
        if not source.is_absolute() or source.parent == folder or source == folder:
            return False
        try:
            copy_or_move(source, folder / source.name, move=True)
        except (OSError, ValueError) as exc:
            self.message(f"Move failed: {exc}")
            return False
        GLib.idle_add(lambda: self.render())
        return True

    def quick_look(self):
        chosen = self.selection()
        if not chosen:
            return
        path = chosen[0]
        kind, _ = Gio.content_type_guess(path.name, None)
        window = Adw.Window(transient_for=self, modal=True, title=path.name,
                            default_width=760, default_height=560)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        header = Adw.HeaderBar()
        header.set_title_widget(Gtk.Label(label=path.name))
        close = Gtk.Button(icon_name="window-close-symbolic", tooltip_text="Close preview")
        close.connect("clicked", lambda *_: window.close())
        header.pack_end(close)
        body.append(header)
        try:
            if path.is_dir():
                view = Gtk.Label(label=f"{path.name}\nFolder")
            elif kind.startswith("image/"):
                if path.stat().st_size > 128 * 1024 * 1024:
                    view = Gtk.Label(label="This image is too large to preview safely.\nOpen it in your image viewer instead.")
                else:
                    view = Gtk.Picture.new_for_filename(str(path))
                    view.set_content_fit(Gtk.ContentFit.CONTAIN)
                    view.set_can_shrink(True)
            elif kind.startswith("video/"):
                view = Gtk.Video.new_for_file(Gio.File.new_for_path(str(path)))
                view.set_autoplay(True)
                view.set_hexpand(True)
                view.set_vexpand(True)
            elif kind.startswith("audio/"):
                stream = Gtk.MediaFile.new_for_file(Gio.File.new_for_path(str(path)))
                view = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16,
                               halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
                view.append(Gtk.Image.new_from_icon_name("audio-x-generic-symbolic"))
                view.append(Gtk.Label(label=path.name))
                controls = Gtk.MediaControls.new(stream)
                controls.set_size_request(420, -1)
                view.append(controls)
                stream.play()
            elif kind == "application/pdf":
                view = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                               halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
                view.append(Gtk.Image.new_from_icon_name("application-pdf-symbolic"))
                view.append(Gtk.Label(label="PDF document"))
                open_button = Gtk.Button(label="Open in Document Viewer")
                open_button.add_css_class("suggested-action")
                open_button.connect("clicked", lambda *_: open_path(path))
                view.append(open_button)
            elif kind.startswith("text/"):
                with path.open("rb") as handle:
                    text = handle.read(20000).decode("utf-8", "replace").replace("\0", "")
                view = Gtk.ScrolledWindow(child=Gtk.Label(label=text, xalign=0, yalign=0, wrap=True))
            else:
                detail = human_size(path.stat().st_size)
                view = Gtk.Label(label=f"{path.name}\n{detail}\n\nNo safe inline preview is available for this file type.")
        except (OSError, ValueError) as exc:
            view = Gtk.Label(label=f"Preview unavailable: {exc}")
        view.set_vexpand(True)
        body.append(view)
        window.set_content(body)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _c, value, *_: (value in (32, 65307)) and (window.close() or True))
        window.add_controller(keys)
        window.present()

    def context_menu(self, _gesture, _count, x, y):
        from gi.repository import Gdk
        if self.mode() == "columns":
            item = None
        elif self.mode() == "list":
            item = self.listing.get_row_at_y(int(y))
            if item and not item.is_selected():
                self.listing.unselect_all()
                self.listing.select_row(item)
        else:
            item = self.grid.get_child_at_pos(int(x), int(y))
            if item and not item.is_selected():
                self.grid.unselect_all()
                self.grid.select_child(item)
        popover = Gtk.PopoverMenu.new_from_model(self.menu)
        popover.set_parent(self.views)
        area = Gdk.Rectangle()
        area.x, area.y, area.width, area.height = int(x), int(y), 1, 1
        popover.set_pointing_to(area)
        popover.popup()

    def open_item(self, path: Path):
        if path.is_dir():
            self.navigate(path)
            return
        try:
            open_path(path)
        except Exception as exc:
            self.message(f"Could not open file: {exc}")

    def toggle_hidden(self):
        self.hidden = not self.hidden
        self.render()

    def ask_name(self, title, initial, apply):
        entry = Gtk.Entry(text=initial, activates_default=True)
        dialog = Adw.MessageDialog(transient_for=self, heading=title, extra_child=entry)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("ok", "OK")
        dialog.set_default_response("ok")

        def done(_dialog, response):
            name = entry.get_text().strip()
            if response != "ok":
                return
            if name in {"", ".", ".."} or "/" in name:
                self.message("That name is not valid.")
                return
            try:
                apply(name)
                self.render()
            except OSError as exc:
                self.message(f"{title} failed: {exc}")

        dialog.connect("response", done)
        dialog.present()

    def new_folder(self):
        self.ask_name("New Folder", "untitled folder", lambda name: (self.current / name).mkdir())

    def rename(self):
        chosen = self.selection()
        if len(chosen) != 1:
            self.message("Select one item to rename.")
            return
        old = chosen[0]

        def apply(name):
            target = old.with_name(name)
            if target != old and target.exists():
                raise FileExistsError("That name is already taken.")
            old.rename(target)

        self.ask_name("Rename", old.name, apply)

    def take(self, move: bool):
        chosen = self.selection()
        if chosen:
            self.clipboard = (chosen, move)
            self.message(f"{len(chosen)} item(s) ready to {'move' if move else 'copy'}")

    def paste(self):
        sources, move = self.clipboard
        failed = ""
        for source in sources:
            if move and source.parent == self.current:
                continue
            try:
                copy_or_move(source, free_name(self.current, source.name), move=move)
            except (OSError, ValueError) as exc:
                failed = f"Paste failed: {exc}"
        if move and not failed:
            self.clipboard = ([], False)
        self.render()
        if failed:
            self.message(failed)

    def trash(self):
        failed = ""
        for path in self.selection():
            try:
                Gio.File.new_for_path(str(path)).trash(None)
            except Exception as exc:
                failed = f"Could not move to Trash: {exc}"
        self.render()
        if failed:
            self.message(failed)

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
list, .boxed-list { border-radius: 0; }
""" + CSS.encode())
        Gtk.StyleContext.add_provider_for_display(display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    app.connect("startup", load)

def main():
    app = Adw.Application(application_id="name.zenova.Files")
    mac_style(app)
    app.connect("activate", lambda a: (a.get_active_window() or FilesWindow(a)).present())
    return app.run(None)

if __name__ == "__main__":
    raise SystemExit(main())
