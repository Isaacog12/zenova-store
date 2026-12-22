"""Zenova Music library regression tests; no audio device or desktop required."""
import tempfile
import unittest
import wave
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "zenova-music-app/usr/lib/zenova-music"))
from zenova_music.library import MusicLibrary, AUDIO_EXTENSIONS, read_metadata


class MusicLibraryTests(unittest.TestCase):
    def make_wav(self, path: Path):
        with wave.open(str(path), "wb") as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(8000)
            audio.writeframes(b"\x00\x00" * 800)

    def test_scan_indexes_supported_audio_without_modifying_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            music = root / "Music"
            music.mkdir()
            track = music / "First song.wav"
            self.make_wav(track)
            original = track.read_bytes()
            library = MusicLibrary(root / "library.db")
            self.assertEqual(library.scan(music), 1)
            tracks = library.list_tracks()
            self.assertEqual(len(tracks), 1)
            self.assertEqual(tracks[0]["title"], "First song")
            self.assertEqual(Path(tracks[0]["path"]).read_bytes(), original)
            self.assertEqual(library.scan(music), 0)

    def test_favorites_search_and_play_count(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            music = root / "Music"
            music.mkdir()
            track = music / "Evening.wav"
            self.make_wav(track)
            library = MusicLibrary(root / "library.db")
            library.scan(music)
            item = library.list_tracks()[0]
            library.set_favorite(item["id"], True)
            library.mark_played(item["id"])
            self.assertEqual(len(library.list_tracks("favorites")), 1)
            self.assertEqual(library.get_track(item["id"])["play_count"], 1)
            self.assertEqual(len(library.list_tracks(query="Evening")), 1)
            self.assertEqual(len(library.list_tracks(query="not found")), 0)

    def test_playlists_are_persistent_and_do_not_duplicate_tracks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            music = root / "Music"
            music.mkdir()
            track = music / "Playlist track.wav"
            self.make_wav(track)
            library = MusicLibrary(root / "library.db")
            library.scan(music)
            item = library.list_tracks()[0]
            playlist_id = library.create_playlist("Road Trip")
            library.add_to_playlist(playlist_id, item["id"])
            library.add_to_playlist(playlist_id, item["id"])
            self.assertEqual(library.playlists()[0]["track_count"], 1)
            self.assertEqual(len(library.list_tracks(playlist_id=playlist_id)), 1)

    def test_empty_playlist_name_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            library = MusicLibrary(Path(directory) / "library.db")
            with self.assertRaises(ValueError):
                library.create_playlist("  ")

    def test_audio_extensions_are_explicit(self):
        self.assertIn(".mp3", AUDIO_EXTENSIONS)
        self.assertIn(".flac", AUDIO_EXTENSIONS)
        self.assertNotIn(".exe", AUDIO_EXTENSIONS)


if __name__ == "__main__":
    unittest.main()
