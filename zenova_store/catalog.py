"""Read installed AppStream metadata without inventing catalogue entries."""
from __future__ import annotations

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
    """Search the local AppStream catalogue using appstreamcli's machine output."""
    query = query.strip()
    output = _run_appstream(["search", query]) if query else _run_appstream(["list"])
    apps: list[App] = []
    seen: set[str] = set()
    for line in output.splitlines():
        # AppStream CLI output formats vary by distro; accept only stable app IDs
        # and ask appstreamcli for details rather than fabricating metadata.
        candidate = line.strip().split()[0] if line.strip() else ""
        if "." not in candidate or candidate in seen:
            continue
        details = _run_appstream([" show", candidate])
        if not details:
            details = _run_appstream(["show", candidate])
        name = summary = package = ""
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
        if name:
            apps.append(App(candidate, name, summary, package))
            seen.add(candidate)
    return apps
