"""Tests for AppStream catalogue parsing; fixtures are synthetic XML, not catalogue entries."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from zenova_store.catalog import iter_catalogue, search_apps


class CatalogueTests(unittest.TestCase):
    def test_reads_desktop_application_metadata(self) -> None:
        xml = """<?xml version="1.0"?>
<components>
  <component type="desktop-application">
    <id>org.example.Editor</id>
    <name>Example Editor</name>
    <summary>A small text editor</summary>
    <pkgname>example-editor</pkgname>
    <categories><category>Utility</category><category>TextEditor</category></categories>
  </component>
  <component type="console-application">
    <id>org.example.Cli</id><name>CLI Tool</name>
  </component>
</components>"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.xml"
            path.write_text(xml, encoding="utf-8")
            apps = list(iter_catalogue([path]))
        self.assertEqual(len(apps), 1)
        self.assertEqual(apps[0].app_id, "org.example.Editor")
        self.assertEqual(apps[0].name, "Example Editor")
        self.assertEqual(apps[0].package, "example-editor")
        self.assertEqual(apps[0].categories, ("Utility", "TextEditor"))

    def test_skips_invalid_and_duplicate_components(self) -> None:
        xml = """<components>
  <component type="desktop-application"><id>org.example.One</id><name>One</name></component>
  <component type="desktop-application"><id>org.example.One</id><name>Duplicate</name></component>
  <component type="desktop-application"><name>Missing ID</name></component>
</components>"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.xml"
            path.write_text(xml, encoding="utf-8")
            apps = list(iter_catalogue([path]))
        self.assertEqual([app.name for app in apps], ["One"])

    def test_ignores_unreadable_catalogue(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.xml"
            self.assertEqual(list(iter_catalogue([missing])), [])


if __name__ == "__main__":
    unittest.main()
