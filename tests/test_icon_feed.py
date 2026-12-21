"""Tests for SHA-256 verified online app icon assets and local caching."""
from __future__ import annotations

import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from zenova_store.catalog import App, cache_app_icon, load_online_apps


class IconFeedTests(unittest.TestCase):
    def test_online_feed_exposes_only_matching_verified_icon_asset(self) -> None:
        icon = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><rect width="1" height="1"/></svg>'
        package = b"fake-deb-for-metadata-test"
        catalogue = {
            "schema": 2,
            "apps": [{
                "name": "Example App",
                "app_id": "name.zenova.Example",
                "package": "zenova-example",
                "version": "1.0.0",
                "summary": "An example",
                "categories": ["Utility"],
                "icon": "name.zenova.Example",
                "asset": "zenova-example_1.0.0_all.deb",
                "icon_asset": "name.zenova.Example.svg",
                "icon_sha256": hashlib.sha256(icon).hexdigest(),
            }],
        }
        catalogue_bytes = json.dumps(catalogue).encode()
        release = {
            "draft": False,
            "prerelease": True,
            "assets": [
                {"name": "catalog.json", "digest": "sha256:" + hashlib.sha256(catalogue_bytes).hexdigest(),
                 "browser_download_url": "https://example.test/catalog.json"},
                {"name": "zenova-example_1.0.0_all.deb", "digest": "sha256:" + hashlib.sha256(package).hexdigest(),
                 "browser_download_url": "https://example.test/app.deb"},
                {"name": "name.zenova.Example.svg", "digest": "sha256:" + hashlib.sha256(icon).hexdigest(),
                 "browser_download_url": "https://example.test/icon.svg"},
            ],
        }
        with patch("zenova_store.catalog.urllib.request.urlopen",
                   side_effect=[io.BytesIO(json.dumps(release).encode()),
                                io.BytesIO(catalogue_bytes)]):
            apps = load_online_apps()
        self.assertEqual(len(apps), 1)
        self.assertEqual(apps[0].icon_asset_url, "https://example.test/icon.svg")
        self.assertEqual(apps[0].icon_sha256, hashlib.sha256(icon).hexdigest())

    def test_icon_cache_download_is_verified_and_reused(self) -> None:
        icon = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"/>'
        app = App(
            app_id="name.zenova.Example",
            name="Example",
            summary="Example app",
            icon_asset_url="https://example.test/icon.svg",
            icon_sha256=hashlib.sha256(icon).hexdigest(),
        )
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict("os.environ", {"XDG_CACHE_HOME": directory}):
                with patch("zenova_store.catalog.urllib.request.urlopen",
                           return_value=io.BytesIO(icon)) as download:
                    cached = cache_app_icon(app)
                    self.assertEqual(cached.read_bytes(), icon)
                    self.assertEqual(download.call_count, 1)
                with patch("zenova_store.catalog.urllib.request.urlopen",
                           side_effect=AssertionError("cache should be reused")):
                    self.assertEqual(cache_app_icon(app), cached)

    def test_icon_with_wrong_sha256_is_never_cached(self) -> None:
        icon = b'<svg xmlns="http://www.w3.org/2000/svg"/>'
        app = App(
            app_id="name.zenova.Example",
            name="Example",
            summary="Example app",
            icon_asset_url="https://example.test/icon.svg",
            icon_sha256="0" * 64,
        )
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict("os.environ", {"XDG_CACHE_HOME": directory}):
                with patch("zenova_store.catalog.urllib.request.urlopen",
                           return_value=io.BytesIO(icon)):
                    with self.assertRaisesRegex(ValueError, "SHA-256"):
                        cache_app_icon(app)
                self.assertFalse((Path(directory) / "zenova-store/icons/name.zenova.Example.svg").exists())


if __name__ == "__main__":
    unittest.main()
