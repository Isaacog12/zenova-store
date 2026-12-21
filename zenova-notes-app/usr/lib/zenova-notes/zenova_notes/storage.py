"""Local SQLite storage for Zenova Notes."""
from __future__ import annotations
import os
import sqlite3
from pathlib import Path

def database_path() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    folder = base / "zenova-notes"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder / "notes.db"

class NotesStore:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else database_path()
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL DEFAULT '',
                body TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def list_notes(self, query: str = "") -> list[dict]:
        with self._connect() as db:
            if query.strip():
                needle = f"%{query.strip()}%"
                rows = db.execute(
                    "SELECT * FROM notes WHERE title LIKE ? OR body LIKE ? ORDER BY updated_at DESC, id DESC",
                    (needle, needle),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM notes ORDER BY updated_at DESC, id DESC"
                ).fetchall()
        return [dict(row) for row in rows]

    def get(self, note_id: int) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
        return dict(row) if row else None

    def create(self) -> int:
        with self._connect() as db:
            cursor = db.execute("INSERT INTO notes (title, body) VALUES (?, ?)", ("Untitled", ""))
            return int(cursor.lastrowid)

    def save(self, note_id: int, title: str, body: str) -> None:
        with self._connect() as db:
            db.execute(
                "UPDATE notes SET title = ?, body = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (title.strip() or "Untitled", body, note_id),
            )

    def delete(self, note_id: int) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM notes WHERE id = ?", (note_id,))

    def export_markdown(self, note_id: int) -> str:
        note = self.get(note_id)
        if note is None:
            raise KeyError(note_id)
        title = note["title"].strip() or "Untitled"
        return f"# {title}\n\n{note['body'].rstrip()}\n"
