"""Tests for Zenova Notes local persistence and export."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "zenova-notes-app/usr/lib/zenova-notes"))
from zenova_notes.storage import NotesStore

class NotesStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = NotesStore(Path(self.temp.name) / "notes.db")
    def tearDown(self):
        self.temp.cleanup()
    def test_create_save_and_read(self):
        note_id = self.store.create()
        self.store.save(note_id, "Shopping", "- Bread\n- Milk")
        note = self.store.get(note_id)
        self.assertEqual(note["title"], "Shopping")
        self.assertEqual(note["body"], "- Bread\n- Milk")
    def test_search_matches_title_and_body(self):
        first = self.store.create()
        self.store.save(first, "Trip plan", "Visit the museum")
        second = self.store.create()
        self.store.save(second, "Groceries", "Buy oranges")
        self.assertEqual([n["id"] for n in self.store.list_notes("museum")], [first])
        self.assertEqual([n["id"] for n in self.store.list_notes("Groceries")], [second])
    def test_delete_removes_note(self):
        note_id = self.store.create()
        self.store.delete(note_id)
        self.assertIsNone(self.store.get(note_id))
    def test_markdown_export(self):
        note_id = self.store.create()
        self.store.save(note_id, "Meeting", "Agenda\n- Budget")
        self.assertEqual(self.store.export_markdown(note_id), "# Meeting\n\nAgenda\n- Budget\n")
    def test_export_missing_note_fails(self):
        with self.assertRaises(KeyError):
            self.store.export_markdown(999)

if __name__ == "__main__":
    unittest.main()
