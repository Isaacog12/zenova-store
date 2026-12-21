import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "zenova-gallery-app/usr/lib/zenova-gallery"))
from zenova_gallery import library


class GalleryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        library.CACHE, library.SAVED = Path(temp.name, "c"), Path(temp.name, "s")
        library.BASE = (ROOT / "gallery-content").as_uri()

    def test_download_and_offline_cache(self):
        items, offline = library.catalogue()
        self.assertFalse(offline)
        self.assertEqual(len(items), len(list((ROOT / "gallery-content/full").glob("*.jpg"))))
        library.download(items[0])
        self.assertTrue(library.saved_path(items[0]).exists())
        library.BASE = "file:///missing"
        self.assertEqual(library.catalogue(), (items, True))

    def test_bad_checksum_saves_nothing(self):
        item = dict(library.catalogue()[0][0], sha256="0" * 64)
        with self.assertRaises(ValueError):
            library.download(item)
        self.assertFalse(library.saved_path(item).exists())

    def test_rejects_path_in_id(self):
        item = dict(library.catalogue()[0][0], id="../x")
        self.assertFalse(library.valid(item))
