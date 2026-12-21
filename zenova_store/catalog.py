"""Read real AppStream component metadata from the local system catalogue."""
from __future__ import annotations

import gzip
import os
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class App:
    app_id: str
    name: str
    summary: str
    package: str = ""
    icon: str = "application-x-executable"
    categories: tuple[str, ...] = ()


CATALOG_GLOBS = (
    "/var/lib/swcatalog/xml/*.xml.gz",
    "/var/lib/swcatalog/xml/*.xml",
    "/usr/share/metainfo/*.metainfo.xml",
    "/usr/share/appdata/*.appdata.xml",
)


def _text(element: ET.Element | None) -> str:
    if element is None:
        return ""
    return " ".join("".join(element.itertext()).split())


def _component(element: ET.Element) -> App | None:
    kind = element.attrib.get("type", "")
    if kind not in {"desktop-application", "desktop"}:
        return None
    app_id = _text(element.find("id"))
    name = _text(element.find("name"))
    if not app_id or not name:
        return None
    summary = _text(element.find("summary"))
    package = _text(element.find("pkgname"))
    icon_element = element.find("icon")
    icon = _text(icon_element) or "application-x-executable"
    categories_element = element.find("categories")
    categories = tuple(
        value for value in (
            _text(item) for item in (categories_element.findall("category") if categories_element is not None else [])
        ) if value
    )
    return App(app_id, name, summary, package, icon, categories)


def _open_xml(path: Path):
    return gzip.open(path, "rb") if path.suffix == ".gz" else path.open("rb")


def iter_catalogue(paths: Iterable[Path] | None = None) -> Iterable[App]:
    """Yield valid desktop application components from installed AppStream XML."""
    if paths is None:
        found: dict[str, Path] = {}
        for pattern in CATALOG_GLOBS:
            for path in Path("/").glob(pattern.lstrip("/")):
                found[str(path)] = path
        paths = (found[key] for key in sorted(found))
    seen: set[str] = set()
    for path in paths:
        try:
            with _open_xml(path) as stream:
                for _, element in ET.iterparse(stream, events=("end",)):
                    if element.tag.rsplit("}", 1)[-1] == "component":
                        app = _component(element)
                        if app and app.app_id not in seen:
                            seen.add(app.app_id)
                            yield app
                        element.clear()
        except (OSError, EOFError, ET.ParseError):
            continue


def search_apps(query: str = "", category: str = "") -> list[App]:
    """Search the local AppStream catalogue; never fabricate catalogue entries."""
    needle = query.casefold().strip()
    selected_category = category.casefold().strip()
    matches = []
    for app in iter_catalogue():
        haystack = " ".join((app.app_id, app.name, app.summary, app.package)).casefold()
        if needle and needle not in haystack:
            continue
        if selected_category and selected_category not in {item.casefold() for item in app.categories}:
            continue
        matches.append(app)
    return sorted(matches, key=lambda app: app.name.casefold())
