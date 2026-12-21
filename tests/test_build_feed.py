"""Regression tests for the app identity and icon-cache packaging contract."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from tools.build_feed import validate_app


ROOT = Path(__file__).resolve().parents[1]
APP_ROOTS = [ROOT / "test-app", *sorted(ROOT.glob("*-app"))]


class AppPackagingContractTests(unittest.TestCase):
    def test_every_app_matches_desktop_application_and_icon_identity(self) -> None:
        self.assertGreaterEqual(len(APP_ROOTS), 1)
        for root in APP_ROOTS:
            with self.subTest(package=root.name):
                control, entry, icon, app_id = validate_app(root)
                self.assertEqual(entry["Icon"], app_id)
                self.assertEqual(entry["StartupWMClass"], app_id)
                self.assertEqual(icon.name, f"{app_id}.svg")
                self.assertEqual(control["Architecture"], "all")

    def test_store_launcher_filename_matches_gtk_application_id(self) -> None:
        desktop = ROOT / "debian/name.zenova.Store.desktop"
        entry = __import__("tools.build_feed", fromlist=["read_desktop"]).read_desktop(desktop)
        self.assertEqual(desktop.stem, "name.zenova.Store")
        self.assertEqual(entry["Name"], "Zenova Store")
        self.assertEqual(entry["Icon"], desktop.stem)
        self.assertEqual(entry["StartupWMClass"], desktop.stem)
        app_source = (ROOT / "zenova_store/app.py").read_text(encoding="utf-8")
        self.assertIn('application_id="name.zenova.Store"', app_source)
        self.assertFalse((ROOT / "debian/zenova-store.desktop").exists())

    def test_wrong_desktop_icon_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            copied = Path(directory) / "test-app"
            shutil.copytree(ROOT / "test-app", copied)
            desktop = next((copied / "usr/share/applications").glob("*.desktop"))
            desktop.write_text(
                desktop.read_text(encoding="utf-8").replace(
                    "Icon=name.zenova.Hello", "Icon=application-x-executable"
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "Icon must equal"):
                validate_app(copied)

    def test_missing_icon_refresh_hook_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            copied = Path(directory) / "test-app"
            shutil.copytree(ROOT / "test-app", copied)
            (copied / "DEBIAN/postrm").unlink()
            with self.assertRaisesRegex(ValueError, "postrm"):
                validate_app(copied)

    def test_wrong_window_title_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            copied = Path(directory) / "test-app"
            shutil.copytree(ROOT / "test-app", copied)
            launcher = copied / "usr/bin/zenova-hello"
            launcher.write_text(
                launcher.read_text(encoding="utf-8").replace(
                    'title="Zenova Hello"', 'title="name.zenova.Hello"'
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "window title"):
                validate_app(copied)


if __name__ == "__main__":
    unittest.main()
