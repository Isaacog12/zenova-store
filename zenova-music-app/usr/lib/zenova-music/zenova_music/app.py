"""Zenova Music — native GTK4 music library and GStreamer player."""
from __future__ import annotations

import json
import threading
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gst", "1.0")
from gi.repository import Adw, Gio, GLib, Gst, Gtk

from .library import MusicLibrary, default_music_directory

APP_ID = "name.zenova.Music"

CSS = """
.music-sidebar { background: alpha(@window_bg_color, 0.72); border-right: 1px solid alpha(@window_fg_color, 0.09); padding: 22px 12px 16px; }
.music-sidebar-paned > separator { min-width: 7px; background: alpha(@window_fg_color, 0.035); }
.music-sidebar-paned > separator:hover { background: alpha(@accent_color, 0.28); }
.music-nav button { min-height: 40px; border-radius: 10px; padding: 0 12px; text-align: left; font-weight: 500; }
.music-nav button:checked { background: alpha(@accent_color, 0.15); color: @accent_color; }
.music-main { padding: 26px 32px 22px; background: alpha(@window_fg_color, 0.018); }
.music-search { min-height: 42px; border-radius: 12px; }
.music-hero { padding: 22px 26px; border-radius: 18px; background: linear-gradient(115deg, alpha(#8b5cf6, 0.22), alpha(#ec4899, 0.12), alpha(@window_fg_color, 0.035)); border: 1px solid alpha(@window_fg_color, 0.08); }
.music-hero-kicker { font-size: 11px; font-weight: 700; letter-spacing: 1.3px; color: @accent_color; }
.music-hero-title { font-size: 25px; font-weight: 750; }
.music-hero-subtitle { font-size: 13px; color: alpha(@window_fg_color, 0.68); }
.music-track-row { padding: 9px 12px; border-radius: 11px; }
.music-track-row:hover { background: alpha(@window_fg_color, 0.055); }
.music-player { padding: 12px 22px; border-top: 1px solid alpha(@window_fg_color, 0.10); background: alpha(@window_bg_color, 0.96); }
.music-art { border-radius: 12px; background: linear-gradient(135deg, #f64f86, #8c35cf); color: white; }
.music-muted { color: alpha(@window_fg_color, 0.62); }
.music-section-title { font-size: 30px; font-weight: 750; letter-spacing: -0.5px; }
.music-play-button { min-width: 42px; min-height: 42px; }
.music-playlist-heading { margin-top: 12px; margin-bottom: 4px; font-size: 11px; font-weight: 700; letter-spacing: 1px; color: alpha(@window_fg_color, 0.55); }
"""

class MusicWindow(Adw.ApplicationWindow):
    def __init__(self, application):
        super().__init__(application=application, title="Zenova Music", default_width=1180, default_height=780)
        self.library = MusicLibrary()
        self.section = "songs"
        self.playlist_id = None
        self.visible_tracks = []
        self.queue = []
        self.queue_index = -1
        self.current_track = None
        self.is_seeking = False
        self.player = Gst.ElementFactory.make("playbin", "zenova-music-player")
        self.player.set_property("volume", 0.75)
        bus = self.player.get_bus()
        bus.add_signal_watch()
        bus.connect("message", self._on_bus_message)

        self._install_css()
        root = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.set_title_widget(Gtk.Label(label="Zenova Music", css_classes=["title"]))
        scan_button = Gtk.Button(icon_name="folder-open-symbolic", tooltip_text="Add a music folder")
        scan_button.add_css_class("flat")
        scan_button.connect("clicked", self._choose_folder)
        header.pack_start(scan_button)
        refresh_button = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Rescan Music folder")
        refresh_button.add_css_class("flat")
        refresh_button.connect("clicked", lambda *_: self.scan_folder(default_music_directory()))
        header.pack_end(refresh_button)
        root.add_top_bar(header)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, vexpand=True, spacing=0)
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sidebar.set_size_request(160, -1)
        sidebar.add_css_class("music-sidebar")
        self.nav_group = []
        for label, section, icon in (
            ("Listen Now", "recent", "audio-speakers-symbolic"),
            ("Songs", "songs", "audio-x-generic-symbolic"),
            ("Albums", "albums", "media-optical-symbolic"),
            ("Artists", "artists", "avatar-default-symbolic"),
            ("Favorites", "favorites", "starred-symbolic"),
        ):
            button = Gtk.ToggleButton()
            button.set_child(Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10))
            button.get_child().append(Gtk.Image.new_from_icon_name(icon))
            button.get_child().append(Gtk.Label(label=label, xalign=0, hexpand=True))
            button.add_css_class("flat")
            button.add_css_class("music-nav")
            if self.nav_group:
                button.set_group(self.nav_group[0])
            button.connect("toggled", self._navigate, section)
            sidebar.append(button)
            self.nav_group.append(button)
        sidebar.append(Gtk.Separator())
        playlist_header = Gtk.Box(spacing=6)
        playlist_header.append(Gtk.Label(label="Playlists", xalign=0, hexpand=True, css_classes=["heading"]))
        add_playlist = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Create playlist")
        add_playlist.add_css_class("flat")
        add_playlist.connect("clicked", self._create_playlist_dialog)
        playlist_header.append(add_playlist)
        sidebar.append(playlist_header)
        self.playlist_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        playlist_scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        playlist_scroll.set_child(self.playlist_list)
        sidebar.append(playlist_scroll)
        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        main.set_hexpand(True)
        main.set_vexpand(True)
        main.add_css_class("music-main")
        self.search = Gtk.SearchEntry(placeholder_text="Search your library", css_classes=["music-search"])
        self.search.connect("search-changed", lambda *_: self._render_tracks())
        main.append(self.search)
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        hero.add_css_class("music-hero")
        hero.append(Gtk.Label(label="YOUR MUSIC, YOUR WAY", xalign=0, css_classes=["music-hero-kicker"]))
        hero.append(Gtk.Label(label="A little more music. A little less noise.", xalign=0,
                               css_classes=["music-hero-title"]))
        hero.append(Gtk.Label(label="Your collection, playlists and favourites — all together.", xalign=0,
                               css_classes=["music-hero-subtitle"]))
        main.append(hero)
        heading_row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.heading = Gtk.Label(label="Songs", xalign=0, css_classes=["music-section-title"])
        self.subheading = Gtk.Label(label="Your personal music collection", xalign=0, css_classes=["music-muted"])
        heading_row.append(self.heading)
        heading_row.append(self.subheading)
        main.append(heading_row)
        self.status = Gtk.Label(label="Add a folder containing your music to get started.", xalign=0, wrap=True)
        self.status.add_css_class("music-muted")
        main.append(self.status)
        self.track_list = Gtk.ListBox()
        self.track_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.track_list.add_css_class("boxed-list")
        scroller = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.set_child(self.track_list)
        main.append(scroller)
        self.sidebar_paned = Gtk.Paned.new(Gtk.Orientation.HORIZONTAL)
        self.sidebar_paned.set_start_child(sidebar)
        self.sidebar_paned.set_end_child(main)
        self.sidebar_paned.set_resize_start_child(False)
        self.sidebar_paned.set_shrink_start_child(False)
        self.sidebar_paned.set_position(self._load_sidebar_width())
        self.sidebar_paned.connect("notify::position", self._save_sidebar_width)
        self.sidebar_paned.add_css_class("music-sidebar-paned")
        body.append(self.sidebar_paned)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        content.append(body)
        self._build_player_bar(content)
        root.set_content(content)
        self.set_content(root)
        self.nav_group[1].set_active(True)
        self._refresh_playlists()
        self._render_tracks()
        GLib.timeout_add_seconds(1, self._update_progress)

        music_dir = default_music_directory()
        if music_dir.is_dir():
            GLib.idle_add(self._background_scan, music_dir)

    @staticmethod
    def _sidebar_width_file():
        return Path(GLib.get_user_config_dir()) / "zenova" / "music.json"

    def _load_sidebar_width(self):
        try:
            data = json.loads(self._sidebar_width_file().read_text(encoding="utf-8"))
            return max(160, min(420, int(data.get("sidebar_width", 224))))
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return 224

    def _save_sidebar_width(self, paned, _param):
        width = max(160, min(420, paned.get_position()))
        path = self._sidebar_width_file()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"sidebar_width": width}) + "\\n", encoding="utf-8")
        except OSError:
            pass

    def _install_css(self):
        from gi.repository import Gdk
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode())
        display = Gdk.Display.get_default()
        if display:
            Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def _build_player_bar(self, root):
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        bar.add_css_class("music-player")
        self.art = Gtk.Label(label="♫", width_chars=3, height_request=48, css_classes=["music-art", "title-1"])
        bar.append(self.art)
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        info.set_size_request(160, -1)
        self.now_title = Gtk.Label(label="Not Playing", xalign=0, ellipsize=3)
        self.now_artist = Gtk.Label(label="Choose a song from your library", xalign=0, ellipsize=3, css_classes=["caption", "music-muted"])
        info.append(self.now_title)
        info.append(self.now_artist)
        bar.append(info)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, halign=Gtk.Align.CENTER)
        controls.set_hexpand(True)
        previous = Gtk.Button(icon_name="media-skip-backward-symbolic", tooltip_text="Previous")
        previous.add_css_class("flat")
        previous.connect("clicked", lambda *_: self._previous())
        controls.append(previous)
        self.play_button = Gtk.Button(icon_name="media-playback-start-symbolic", tooltip_text="Play")
        self.play_button.add_css_class("circular")
        self.play_button.add_css_class("music-play-button")
        self.play_button.add_css_class("suggested-action")
        self.play_button.connect("clicked", lambda *_: self._toggle_playback())
        controls.append(self.play_button)
        next_button = Gtk.Button(icon_name="media-skip-forward-symbolic", tooltip_text="Next")
        next_button.add_css_class("flat")
        next_button.connect("clicked", lambda *_: self._next())
        controls.append(next_button)
        bar.append(controls)

        self.position_label = Gtk.Label(label="0:00", css_classes=["caption", "music-muted"])
        bar.append(self.position_label)
        self.progress = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.progress.set_draw_value(False)
        self.progress.set_hexpand(True)
        self.progress.set_size_request(180, -1)
        self.progress.connect("change-value", self._seek)
        bar.append(self.progress)
        self.duration_label = Gtk.Label(label="0:00", css_classes=["caption", "music-muted"])
        bar.append(self.duration_label)
        volume_icon = Gtk.Image.new_from_icon_name("audio-volume-high-symbolic")
        bar.append(volume_icon)
        self.volume = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.05)
        self.volume.set_draw_value(False)
        self.volume.set_value(0.75)
        self.volume.set_size_request(90, -1)
        self.volume.connect("value-changed", lambda scale: self.player.set_property("volume", scale.get_value()))
        bar.append(self.volume)
        root.append(bar)

    def _navigate(self, button, section):
        if not button.get_active():
            return
        self.section = section
        self.playlist_id = None
        self.heading.set_text({"recent": "Listen Now", "songs": "Songs", "albums": "Albums",
                               "artists": "Artists", "favorites": "Favorites"}.get(section, "Music"))
        self.subheading.set_text("Your personal music collection")
        self._render_tracks()

    def _refresh_playlists(self):
        while child := self.playlist_list.get_first_child():
            self.playlist_list.remove(child)
        for playlist in self.library.playlists():
            button = Gtk.Button(label=f"{playlist['name']}  ·  {playlist['track_count']}")
            button.add_css_class("flat")
            button.set_halign(Gtk.Align.FILL)
            button.connect("clicked", self._open_playlist, playlist)
            self.playlist_list.append(button)

    def _open_playlist(self, _button, playlist):
        self.section = "playlist"
        self.playlist_id = playlist["id"]
        for nav in self.nav_group:
            nav.set_active(False)
        self.heading.set_text(playlist["name"])
        self.subheading.set_text(f"{playlist['track_count']} songs in this playlist")
        self._render_tracks()

    def _render_tracks(self):
        while child := self.track_list.get_first_child():
            self.track_list.remove(child)
        self.visible_tracks = self.library.list_tracks(
            self.section, self.search.get_text(), self.playlist_id
        )
        if not self.visible_tracks:
            message = "No music found yet. Add a folder to scan your collection." if not self.library.list_tracks() else "No matching songs."
            empty = Gtk.Label(label=message, margin_top=36, margin_bottom=36, wrap=True)
            empty.add_css_class("music-muted")
            self.track_list.append(empty)
            self.status.set_text("0 songs")
            return
        self.status.set_text(f"{len(self.visible_tracks)} songs")
        for index, track in enumerate(self.visible_tracks):
            row = Gtk.ListBoxRow()
            row.set_activatable(True)
            row.add_css_class("music-track-row")
            content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            artwork = Gtk.Label(label="♫", width_chars=3, height_request=42, css_classes=["music-art"])
            content.append(artwork)
            labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            labels.set_hexpand(True)
            labels.append(Gtk.Label(label=track["title"], xalign=0, ellipsize=3))
            labels.append(Gtk.Label(label=f"{track['artist']}  ·  {track['album']}", xalign=0,
                                    ellipsize=3, css_classes=["caption", "music-muted"]))
            content.append(labels)
            duration = Gtk.Label(label=self._format_time(track["duration"]), css_classes=["caption", "music-muted"])
            content.append(duration)
            favorite = Gtk.ToggleButton()
            favorite.set_child(Gtk.Image.new_from_icon_name("starred-symbolic" if track["favorite"] else "non-starred-symbolic"))
            favorite.set_active(bool(track["favorite"]))
            favorite.add_css_class("flat")
            favorite.set_tooltip_text("Remove from favorites" if track["favorite"] else "Add to favorites")
            favorite.connect("toggled", self._favorite_toggled, track)
            content.append(favorite)
            add = Gtk.Button(icon_name="list-add-symbolic", tooltip_text="Add to playlist")
            add.add_css_class("flat")
            add.connect("clicked", self._add_track_to_playlist, track)
            content.append(add)
            row.set_child(content)
            row.connect("activate", lambda _row, i=index: self._play_index(i))
            self.track_list.append(row)

    def _favorite_toggled(self, button, track):
        self.library.set_favorite(track["id"], button.get_active())
        button.get_child().set_from_icon_name("starred-symbolic" if button.get_active() else "non-starred-symbolic")
        button.set_tooltip_text("Remove from favorites" if button.get_active() else "Add to favorites")
        if self.section == "favorites" and not button.get_active():
            GLib.idle_add(self._render_tracks)

    def _create_playlist_dialog(self, *_args):
        dialog = Gtk.Dialog(transient_for=self, modal=True, title="Create Playlist")
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Create", Gtk.ResponseType.ACCEPT)
        entry = Gtk.Entry(placeholder_text="Playlist name")
        entry.set_margin_top(12); entry.set_margin_bottom(12)
        entry.set_margin_start(16); entry.set_margin_end(16)
        dialog.get_content_area().append(entry)
        dialog.connect("response", self._playlist_dialog_response, entry)
        dialog.present()
        entry.grab_focus()

    def _playlist_dialog_response(self, dialog, response, entry):
        if response == Gtk.ResponseType.ACCEPT:
            try:
                self.library.create_playlist(entry.get_text())
                self._refresh_playlists()
            except Exception as exc:
                self.status.set_text(f"Could not create playlist: {exc}")
        dialog.close()

    def _add_track_to_playlist(self, _button, track):
        playlists = self.library.playlists()
        if not playlists:
            self.status.set_text("Create a playlist first using the + button beside Playlists.")
            return
        dialog = Gtk.Dialog(transient_for=self, modal=True, title="Add to Playlist")
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Add", Gtk.ResponseType.ACCEPT)
        names = Gtk.StringList.new([item["name"] for item in playlists])
        choice = Gtk.DropDown(model=names)
        choice.set_margin_top(14); choice.set_margin_bottom(14)
        choice.set_margin_start(16); choice.set_margin_end(16)
        dialog.get_content_area().append(choice)
        dialog.connect("response", self._add_playlist_response, choice, playlists, track)
        dialog.present()

    def _add_playlist_response(self, dialog, response, choice, playlists, track):
        if response == Gtk.ResponseType.ACCEPT and playlists:
            selected = min(choice.get_selected(), len(playlists) - 1)
            self.library.add_to_playlist(playlists[selected]["id"], track["id"])
            self._refresh_playlists()
            self.status.set_text(f"Added “{track['title']}” to {playlists[selected]['name']}.")
        dialog.close()

    def _choose_folder(self, *_args):
        chooser = Gtk.FileChooserNative.new("Choose Music Folder", self, Gtk.FileChooserAction.SELECT_FOLDER,
                                             "Add Folder", "Cancel")
        chooser.connect("response", self._folder_chosen)
        chooser.show()

    def _folder_chosen(self, chooser, response):
        if response == Gtk.ResponseType.ACCEPT:
            file = chooser.get_file()
            if file and file.get_path():
                self.scan_folder(Path(file.get_path()))
        chooser.destroy()

    def _background_scan(self, folder):
        self.scan_folder(folder)
        return GLib.SOURCE_REMOVE

    def scan_folder(self, folder: Path):
        self.status.set_text(f"Scanning {folder}…")
        def worker():
            try:
                added = self.library.scan(folder)
                GLib.idle_add(self._scan_complete, added, 0, None)
            except Exception as exc:
                GLib.idle_add(self._scan_complete, 0, 0, str(exc))
        threading.Thread(target=worker, daemon=True).start()

    def _scan_complete(self, added, missing, error):
        if error:
            self.status.set_text(f"Could not scan folder: {error}")
        else:
            self.status.set_text(f"Library updated · {added} files indexed. Your original music files were not changed.")
        self._render_tracks()
        return GLib.SOURCE_REMOVE

    def _play_index(self, index):
        if not 0 <= index < len(self.visible_tracks):
            return
        self.queue = list(self.visible_tracks)
        self.queue_index = index
        self._play_track(self.queue[index])

    def _play_track(self, track):
        path = Path(track["path"])
        if not path.is_file():
            self.status.set_text("This audio file is no longer available. Rescan your library.")
            return
        self.current_track = track
        self.library.mark_played(track["id"])
        self.player.set_state(Gst.State.NULL)
        self.player.set_property("uri", path.resolve().as_uri())
        result = self.player.set_state(Gst.State.PLAYING)
        if result == Gst.StateChangeReturn.FAILURE:
            self.status.set_text("GStreamer could not play this file. Check installed audio codecs.")
            return
        self.now_title.set_text(track["title"])
        self.now_artist.set_text(track["artist"])
        self.play_button.set_icon_name("media-playback-pause-symbolic")
        self.set_title(f"{track['title']} — Zenova Music")
        self.status.set_text(f"Now playing · {track['album']}")
        self.progress.set_value(0)
        self.position_label.set_text("0:00")
        self.duration_label.set_text(self._format_time(track["duration"]))

    def _toggle_playback(self):
        if not self.current_track:
            if self.visible_tracks:
                self._play_index(0)
            return
        _result, state, _pending = self.player.get_state(0)
        if state == Gst.State.PLAYING:
            self.player.set_state(Gst.State.PAUSED)
            self.play_button.set_icon_name("media-playback-start-symbolic")
        else:
            self.player.set_state(Gst.State.PLAYING)
            self.play_button.set_icon_name("media-playback-pause-symbolic")

    def _previous(self):
        if self.queue and self.queue_index > 0:
            self.queue_index -= 1
            self._play_track(self.queue[self.queue_index])
        elif self.current_track:
            self.player.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT, 0)

    def _next(self):
        if self.queue and self.queue_index + 1 < len(self.queue):
            self.queue_index += 1
            self._play_track(self.queue[self.queue_index])

    def _on_bus_message(self, _bus, message):
        if message.type == Gst.MessageType.EOS:
            GLib.idle_add(self._next)
        elif message.type == Gst.MessageType.ERROR:
            error, _debug = message.parse_error()
            GLib.idle_add(self.status.set_text, f"Playback error: {error.message}")
            GLib.idle_add(self.play_button.set_icon_name, "media-playback-start-symbolic")

    def _update_progress(self):
        if self.current_track and not self.is_seeking:
            ok, position = self.player.query_position(Gst.Format.TIME)
            ok_duration, duration = self.player.query_duration(Gst.Format.TIME)
            if ok and position >= 0:
                self.position_label.set_text(self._format_time(position / Gst.SECOND))
                if ok_duration and duration > 0:
                    self.progress.set_range(0, duration / Gst.SECOND)
                    self.progress.set_value(position / Gst.SECOND)
                    self.duration_label.set_text(self._format_time(duration / Gst.SECOND))
        return GLib.SOURCE_CONTINUE

    def _seek(self, _scale, _scroll, value):
        if self.current_track:
            self.player.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
                                    int(value * Gst.SECOND))
        return True

    @staticmethod
    def _format_time(seconds):
        total = max(0, int(seconds or 0))
        return f"{total // 60}:{total % 60:02d}"


class MusicApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id="name.zenova.Music")

    def do_activate(self):
        Gst.init(None)
        window = self.props.active_window or MusicWindow(self)
        window.present()


def mac_style(app):
    """Use the same macOS-style client-side window controls as Zenova Notes and Gallery."""
    def load(_app):
        from gi.repository import Gdk, Gtk
        display = Gdk.Display.get_default()
        if display is None:
            return
        Gtk.Settings.get_for_display(display).set_property(
            "gtk-decoration-layout", "close,minimize,maximize:"
        )
        css = Gtk.CssProvider()
        css.load_from_data(b"""
headerbar {
    min-height: 46px;
    box-shadow: none;
    background: mix(@window_bg_color, @window_fg_color, 0.05);
    border-bottom: 1px solid alpha(@window_fg_color, 0.12);
}
windowcontrols > button {
    min-width: 12px;
    min-height: 12px;
    padding: 0;
    margin: 0 1px;
}
windowcontrols > button > image {
    min-width: 12px;
    min-height: 12px;
    padding: 0;
    border-radius: 6px;
    color: transparent;
    -gtk-icon-size: 8px;
}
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
        Gtk.StyleContext.add_provider_for_display(
            display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
    app.connect("startup", load)


def main():
    app = MusicApp()
    mac_style(app)
    return app.run(None)


if __name__ == "__main__":
    raise SystemExit(main())
