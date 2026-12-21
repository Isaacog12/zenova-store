"""Read installed AppStream metadata without inventing catalogue entries."""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class App:
    app_id: str
    name: str
    summary: str
    package: str = ""
    icon: str = "application-x-executable"


def _run_appstream(arguments: list[str]) -> str:
    try:
        result = subprocess.run(
            ["appstreamcli", *arguments],
            check=True,
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout


def search_apps(query: str = "") -> list[App]:
    """Search the local AppStream catalogue; only return entries with real metadata."""
    query = query.strip()
    output = _run_appstream(["search", query]) if query else _run_appstream(["list"])
    apps: list[App] = []
    seen: set[str] = set()
    for line in output.splitlines():
        matches = re.findall(r"[A-Za-z0-9][A-Za-z0-9_.+-]*", line)
        candidate = next((item for item in matches if "." in item), "")
        if not candidate or candidate in seen:
            continue
        details = _run_appstream(["show", candidate])
        name = summary = package = ""
        icon = "application-x-executable"
        for detail_line in details.splitlines():
            key, sep, value = detail_line.partition(":")
            if not sep:
                continue
            key = key.strip().lower()
            value = value.strip()
            if key in {"name", "name[en]"} and not name:
                name = value
            elif key in {"summary", "comment"} and not summary:
                summary = value
            elif key in {"package", "pkgname"} and not package:
                package = value
            elif key == "icon" and value:
                icon = value
        if name:
            apps.append(App(candidate, name, summary, package, icon))
            seen.add(candidate)
    return apps
