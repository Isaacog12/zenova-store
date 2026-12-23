"""Read local AppStream metadata and the SHA-256 verified Zenova app feed."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import tempfile
import subprocess
import urllib.request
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
    version: str = ""
    download_url: str = ""
    sha256: str = ""
    icon_asset_url: str = ""
    icon_sha256: str = ""
    description: str = ""
    screenshots: tuple[tuple[str, str], ...] = ()


CATALOG_GLOBS = (
    "/var/lib/swcatalog/xml/*.xml.gz",
    "/var/lib/swcatalog/xml/*.xml",
    "/usr/share/metainfo/*.metainfo.xml",
    "/usr/share/appdata/*.appdata.xml",
)
# Direct release downloads: unlike api.github.com, these are not capped at
# 60 anonymous requests an hour per IP address.
RELEASE_BASE = (
    "https://github.com/Tifebot/zenova-store/releases/"
    "download/zenova-store-apps-test/"
)
USER_AGENT = "Zenova-Store/0.2.0"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_APP_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,180}$")


def _text(element: ET.Element | None) -> str:
    if element is None:
        return ""
    return " ".join("".join(element.itertext()).split())


def _component(element: ET.Element) -> App | None:
    if element.attrib.get("type", "") not in {"desktop-application", "desktop"}:
        return None
    app_id = _text(element.find("id"))
    name = _text(element.find("name"))
    if not app_id or not name:
        return None
    summary = _text(element.find("summary"))
    package = _text(element.find("pkgname"))
    icon = _text(element.find("icon")) or "application-x-executable"
    categories_element = element.find("categories")
    categories = tuple(
        value for value in (
            _text(item) for item in (
                categories_element.findall("category")
                if categories_element is not None else []
            )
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


def _sha256_asset(asset: dict | None, checksums: dict[str, str], name: str) -> str:
    digest = asset.get("digest", "") if isinstance(asset, dict) else ""
    if isinstance(digest, str) and digest.startswith("sha256:"):
        return digest.partition(":")[2].lower()
    return checksums.get(name, "").lower()


FEED_KEY = Path("/usr/share/zenova-store/feed-key.gpg")


def verify_signature(payload: bytes, timeout: int) -> None:
    """Once a public key is installed, refuse any checksum list it did not sign."""
    if not FEED_KEY.is_file():
        return
    request = urllib.request.Request(
        RELEASE_BASE + "SHA256SUMS.asc", headers={"User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        signature = response.read(16 * 1024)
    with tempfile.TemporaryDirectory() as folder:
        data, sig = Path(folder, "sums"), Path(folder, "sig")
        data.write_bytes(payload)
        sig.write_bytes(signature)
        result = subprocess.run(
            ["gpgv", "--keyring", str(FEED_KEY), str(sig), str(data)],
            capture_output=True, timeout=30, check=False,
        )
    if result.returncode:
        raise ValueError("The Zenova feed signature is not valid.")


def load_online_apps(timeout: int = 8) -> list[App]:
    """Load app packages and icons only when their release SHA-256 is verifiable."""
    request = urllib.request.Request(
        RELEASE_BASE + "SHA256SUMS", headers={"User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        checksum_payload = response.read(64 * 1024 + 1)
    if len(checksum_payload) > 64 * 1024:
        raise ValueError("The Zenova checksum list exceeds the size limit.")
    verify_signature(checksum_payload, timeout)
    checksums: dict[str, str] = {}
    for line in checksum_payload.decode("utf-8").splitlines():
        parts = line.split()
        if len(parts) != 2 or not _SHA256_RE.fullmatch(parts[0].lower()):
            continue
        name = parts[1].lstrip("*")
        if Path(name).name == name:
            checksums[name] = parts[0].lower()
    assets = {
        name: {"browser_download_url": RELEASE_BASE + name} for name in checksums
    }

    catalogue_asset = assets.get("catalog.json")
    if not catalogue_asset or not catalogue_asset.get("browser_download_url"):
        raise ValueError("The app feed does not contain catalog.json.")
    catalogue_digest = _sha256_asset(catalogue_asset, checksums, "catalog.json")
    if not _SHA256_RE.fullmatch(catalogue_digest):
        raise ValueError("The app catalogue has no valid SHA-256 checksum.")
    request = urllib.request.Request(
        catalogue_asset["browser_download_url"], headers={"User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = response.read(256 * 1024 + 1)
    if len(payload) > 256 * 1024:
        raise ValueError("The Zenova app catalogue exceeds the size limit.")
    if hashlib.sha256(payload).hexdigest() != catalogue_digest:
        raise ValueError("The app catalogue SHA-256 check failed.")
    catalogue = json.loads(payload)
    if catalogue.get("schema") != 2:
        raise ValueError("Unsupported Zenova app catalogue schema.")

    result: list[App] = []
    for item in catalogue.get("apps", []):
        if not isinstance(item, dict):
            continue
        package_name = item.get("asset", "")
        package_asset = assets.get(package_name)
        package_url = package_asset.get("browser_download_url", "") if package_asset else ""
        package_digest = _sha256_asset(package_asset, checksums, package_name)
        app_id = item.get("app_id", "")
        name = item.get("name", "")
        package = item.get("package", "")
        version = item.get("version", "")
        if not all(isinstance(value, str) and value for value in
                   (app_id, name, package, version, package_url)):
            continue
        if not _APP_ID_RE.fullmatch(app_id):
            continue
        if not package.replace("-", "").replace("+", "").replace(".", "").isalnum():
            continue
        if not _SHA256_RE.fullmatch(package_digest):
            continue

        icon_name = item.get("icon_asset", "")
        icon_asset = assets.get(icon_name)
        icon_url = icon_asset.get("browser_download_url", "") if icon_asset else ""
        icon_digest = str(item.get("icon_sha256", "")).lower()
        published_icon_digest = _sha256_asset(icon_asset, checksums, icon_name)
        # An invalid or missing icon must not hide the app: the Store will use
        # the installed icon theme or its explicit fallback instead.
        if (not isinstance(icon_name, str) or Path(icon_name).name != icon_name
                or not icon_name.endswith(".svg") or not icon_url
                or not _SHA256_RE.fullmatch(icon_digest)
                or published_icon_digest != icon_digest):
            icon_url = ""
            icon_digest = ""

        shots = []
        for shot in item.get("screenshots", [])[:4]:
            if not isinstance(shot, dict):
                continue
            shot_name, shot_digest = str(shot.get("asset", "")), str(shot.get("sha256", "")).lower()
            shot_asset = assets.get(shot_name)
            shot_url = shot_asset.get("browser_download_url", "") if shot_asset else ""
            if (Path(shot_name).name == shot_name and shot_name.endswith(".png") and shot_url
                    and _SHA256_RE.fullmatch(shot_digest)
                    and _sha256_asset(shot_asset, checksums, shot_name) == shot_digest):
                shots.append((shot_url, shot_digest))

        result.append(App(
            app_id=app_id,
            name=name,
            summary=str(item.get("summary", "")),
            package=package,
            icon=str(item.get("icon", app_id)),
            categories=tuple(value for value in item.get("categories", [])
                             if isinstance(value, str)),
            version=version,
            download_url=package_url,
            sha256=package_digest,
            icon_asset_url=icon_url,
            icon_sha256=icon_digest,
            description=str(item.get("description", ""))[:1200],
            screenshots=tuple(shots),
        ))
    return result


def load_catalogue() -> tuple[list[App], str]:
    """Merge local AppStream with Tifebot's verified feed without duplicate apps."""
    catalogue: list[App] = []
    error = ""

    # Keep local AppStream entries, but collapse duplicates by either stable app ID
    # or package name. Case differences must not create a second Store card.
    for app in iter_catalogue():
        app_id_key = app.app_id.casefold().strip()
        package_key = app.package.casefold().strip()
        if any(
            existing.app_id.casefold().strip() == app_id_key
            or (package_key and existing.package.casefold().strip() == package_key)
            for existing in catalogue
        ):
            continue
        catalogue.append(app)

    try:
        # RELEASE_BASE points only to Tifebot/zenova-store.
        online = load_online_apps()
    except (OSError, ValueError, json.JSONDecodeError, TimeoutError) as exc:
        online = []
        error = str(exc)

    for app in online:
        app_id_key = app.app_id.casefold().strip()
        package_key = app.package.casefold().strip()
        matches = [
            index for index, existing in enumerate(catalogue)
            if existing.app_id.casefold().strip() == app_id_key
            or (package_key and existing.package.casefold().strip() == package_key)
        ]
        if not matches:
            catalogue.append(app)
            continue

        # Prefer the verified Tifebot feed metadata/download while retaining
        # the local app's display identity when it represents the same package.
        index = matches[0]
        existing = catalogue[index]
        catalogue[index] = App(
            app_id=existing.app_id,
            name=existing.name,
            summary=existing.summary,
            package=existing.package or app.package,
            icon=app.icon or existing.icon,
            categories=existing.categories or app.categories,
            version=app.version,
            download_url=app.download_url,
            sha256=app.sha256,
            icon_asset_url=app.icon_asset_url,
            icon_sha256=app.icon_sha256,
            description=app.description,
            screenshots=app.screenshots,
        )
        for duplicate_index in reversed(matches[1:]):
            catalogue.pop(duplicate_index)

    return sorted(catalogue, key=lambda app: app.name.casefold()), error


def filter_apps(
    apps: Iterable[App], query: str = "", category: str = ""
) -> list[App]:
    """Filter catalogue entries by search text and category."""
    needle = query.casefold().strip()
    selected_category = category.casefold().strip()
    matches = []
    for app in apps:
        haystack = " ".join((app.app_id, app.name, app.summary, app.package)).casefold()
        if needle and needle not in haystack:
            continue
        if selected_category and selected_category not in {
            item.casefold() for item in app.categories
        }:
            continue
        matches.append(app)
    return matches


def search_apps(query: str = "", category: str = "") -> list[App]:
    """Search local AppStream plus the separately verified Zenova online feed."""
    apps, _error = load_catalogue()
    return filter_apps(apps, query, category)


def cache_app_icon(app: App, timeout: int = 8) -> Path | None:
    """Download an app SVG to the user cache only after its SHA-256 matches."""
    if not app.icon_asset_url or not _SHA256_RE.fullmatch(app.icon_sha256):
        return None
    if not _APP_ID_RE.fullmatch(app.app_id):
        return None
    cache_root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    cache_dir = cache_root / "zenova-store" / "icons"
    cache_dir.mkdir(parents=True, exist_ok=True)
    destination = cache_dir / f"{app.app_id}.svg"

    def valid(path: Path) -> bool:
        try:
            return hashlib.sha256(path.read_bytes()).hexdigest() == app.icon_sha256
        except OSError:
            return False

    if valid(destination):
        return destination
    try:
        destination.unlink(missing_ok=True)
    except OSError:
        pass

    request = urllib.request.Request(
        app.icon_asset_url, headers={"User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = response.read(512 * 1024 + 1)
    if len(payload) > 512 * 1024:
        raise ValueError("The app icon exceeds the 512 KiB safety limit.")
    if hashlib.sha256(payload).hexdigest() != app.icon_sha256:
        raise ValueError(f"SHA-256 verification failed for {app.name}'s icon.")
    root = ET.fromstring(payload)
    if root.tag.rsplit("}", 1)[-1] != "svg":
        raise ValueError(f"The published icon for {app.name} is not an SVG.")
    with tempfile.NamedTemporaryFile(dir=cache_dir, prefix=".icon-", suffix=".tmp",
                                     delete=False) as temporary:
        temporary.write(payload)
        temp_path = Path(temporary.name)
    temp_path.replace(destination)
    return destination


def cache_app_screenshots(app: App, timeout: int = 10) -> list[Path]:
    """Download an app's screenshots to the cache only after their SHA-256 matches."""
    if not _APP_ID_RE.fullmatch(app.app_id):
        return []
    cache_root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    cache_dir = cache_root / "zenova-store" / "screenshots"
    cache_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for url, digest in app.screenshots:
        destination = cache_dir / f"{digest}.png"
        try:
            if destination.is_file() and hashlib.sha256(destination.read_bytes()).hexdigest() == digest:
                paths.append(destination)
                continue
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = response.read(2 * 1024 * 1024 + 1)
            if (len(payload) > 2 * 1024 * 1024 or hashlib.sha256(payload).hexdigest() != digest
                    or not payload.startswith(b"\x89PNG\r\n\x1a\n")):
                continue
            with tempfile.NamedTemporaryFile(dir=cache_dir, prefix=".shot-", suffix=".tmp",
                                             delete=False) as temporary:
                temporary.write(payload)
                temp_path = Path(temporary.name)
            temp_path.replace(destination)
            paths.append(destination)
        except (OSError, ValueError):
            continue
    return paths
