"""Local music library and playlist storage for Zenova Music."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

AUDIO_EXTENSIONS = {".mp3", ".flac", ".m4a", ".mp4", ".ogg", ".oga", ".opus", ".wav", ".aac", ".wma", ".aiff", ".aif"}


def data_directory() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    folder = base / "zenova-music"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder


def default_music_directory() -> Path:
    configured = os.environ.get("XDG_MUSIC_DIR")
    if configured:
        return Path(configured).expanduser()
    return Path.home() / "Music"


def read_metadata(path: str | Path) -> dict:
    """Read common audio tags. Fall back safely when a file is untagged."""
    file_path = Path(path)
    title = file_path.stem
    artist = "Unknown Artist"
    album = "Unknown Album"
    duration = 0.0
    try:
        from mutagen import File as MutagenFile
        audio = MutagenFile(str(file_path), easy=True)
        if audio is not None:
            tags = audio.tags or {}
            title = _tag(tags, "title") or title
            artist = _tag(tags, "artist") or _tag(tags, "albumartist") or artist
            album = _tag(tags, "album") or album
            duration = float(getattr(getattr(audio, "info", None), "length", 0) or 0)
    except (ImportError, OSError, ValueError, TypeError):
        pass
    return {"title": title, "artist": artist, "album": album, "duration": max(0.0, duration)}


def _tag(tags, key: str) -> str:
    value = tags.get(key) if tags else None
    if isinstance(value, (list, tuple)):
        value = value[0] if value else ""
    return str(value).strip() if value else ""


class MusicLibrary:
    """SQLite-backed index. Audio files remain in their original locations."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else data_directory() / "library.db"
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS tracks (
                    id INTEGER PRIMARY KEY,
                    path TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    artist TEXT NOT NULL,
                    album TEXT NOT NULL,
                    duration REAL NOT NULL DEFAULT 0,
                    file_size INTEGER NOT NULL DEFAULT 0,
                    mtime REAL NOT NULL DEFAULT 0,
                    added_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    last_played TEXT,
                    play_count INTEGER NOT NULL DEFAULT 0,
                    favorite INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS playlists (
                    id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS playlist_tracks (
                    playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
                    track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
                    position INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (playlist_id, track_id)
                );
            """)
            db.execute("PRAGMA foreign_keys = ON")

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def scan(self, folder: str | Path) -> int:
        """Index supported audio files; never move, rename, or delete user files."""
        root = Path(folder).expanduser()
        if not root.is_dir():
            raise NotADirectoryError(str(root))
        count = 0
        with self._connect() as db:
            for current, dirs, filenames in os.walk(root, followlinks=False):
                dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                for filename in filenames:
                    path = Path(current) / filename
                    if path.suffix.casefold() not in AUDIO_EXTENSIONS or path.is_symlink():
                        continue
                    try:
                        stat = path.stat()
                        old = db.execute("SELECT id, file_size, mtime FROM tracks WHERE path = ?", (str(path),)).fetchone()
                        if old and old["file_size"] == stat.st_size and old["mtime"] == stat.st_mtime:
                            continue
                        meta = read_metadata(path)
                        if old:
                            db.execute("""UPDATE tracks SET title=?, artist=?, album=?, duration=?,
                                file_size=?, mtime=? WHERE id=?""",
                                (meta["title"], meta["artist"], meta["album"], meta["duration"],
                                 stat.st_size, stat.st_mtime, old["id"]))
                        else:
                            db.execute("""INSERT OR IGNORE INTO tracks
                                (path,title,artist,album,duration,file_size,mtime)
                                VALUES (?,?,?,?,?,?,?)""",
                                (str(path), meta["title"], meta["artist"], meta["album"],
                                 meta["duration"], stat.st_size, stat.st_mtime))
                        count += 1
                    except (OSError, sqlite3.Error):
                        continue
        return count

    def list_tracks(self, section: str = "songs", query: str = "", playlist_id: int | None = None) -> list[dict]:
        sql = "SELECT t.* FROM tracks t"
        args: list = []
        where: list[str] = []
        if playlist_id is not None:
            sql += " JOIN playlist_tracks p ON p.track_id=t.id"
            where.append("p.playlist_id=?")
            args.append(playlist_id)
        if section == "favorites":
            where.append("t.favorite=1")
        if query.strip():
            needle = f"%{query.strip()}%"
            where.append("(t.title LIKE ? OR t.artist LIKE ? OR t.album LIKE ?)")
            args.extend([needle, needle, needle])
        if where:
            sql += " WHERE " + " AND ".join(where)
        if playlist_id is not None:
            sql += " ORDER BY p.position, t.title COLLATE NOCASE"
        elif section == "recent":
            sql += " ORDER BY t.added_at DESC, t.id DESC"
        elif section == "artists":
            sql += " ORDER BY t.artist COLLATE NOCASE, t.album COLLATE NOCASE, t.title COLLATE NOCASE"
        elif section == "albums":
            sql += " ORDER BY t.album COLLATE NOCASE, t.track_number, t.title COLLATE NOCASE"
        else:
            sql += " ORDER BY t.title COLLATE NOCASE, t.artist COLLATE NOCASE"
        with self._connect() as db:
            return [dict(row) for row in db.execute(sql, args).fetchall()]

    def get_track(self, track_id: int) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM tracks WHERE id=?", (track_id,)).fetchone()
        return dict(row) if row else None

    def mark_played(self, track_id: int) -> None:
        with self._connect() as db:
            db.execute("UPDATE tracks SET play_count=play_count+1, last_played=CURRENT_TIMESTAMP WHERE id=?", (track_id,))

    def set_favorite(self, track_id: int, favorite: bool) -> None:
        with self._connect() as db:
            db.execute("UPDATE tracks SET favorite=? WHERE id=?", (int(favorite), track_id))

    def create_playlist(self, name: str) -> int:
        clean = name.strip()
        if not clean:
            raise ValueError("Playlist name cannot be empty")
        with self._connect() as db:
            cursor = db.execute("INSERT INTO playlists(name) VALUES (?)", (clean,))
            return int(cursor.lastrowid)

    def playlists(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("""SELECT p.id,p.name,COUNT(pt.track_id) AS track_count
                FROM playlists p LEFT JOIN playlist_tracks pt ON pt.playlist_id=p.id
                GROUP BY p.id ORDER BY p.name COLLATE NOCASE""").fetchall()
        return [dict(row) for row in rows]

    def add_to_playlist(self, playlist_id: int, track_id: int) -> None:
        with self._connect() as db:
            position = db.execute("SELECT COUNT(*) FROM playlist_tracks WHERE playlist_id=?", (playlist_id,)).fetchone()[0]
            db.execute("INSERT OR IGNORE INTO playlist_tracks(playlist_id,track_id,position) VALUES (?,?,?)",
                       (playlist_id, track_id, position))

    def remove_missing(self) -> int:
        with self._connect() as db:
            rows = db.execute("SELECT id,path FROM tracks").fetchall()
            missing = [row["id"] for row in rows if not Path(row["path"]).is_file()]
            db.executemany("DELETE FROM tracks WHERE id=?", [(item,) for item in missing])
            return len(missing)
