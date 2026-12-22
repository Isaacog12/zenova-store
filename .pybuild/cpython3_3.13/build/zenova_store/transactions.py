"""Safe, reviewed APT transactions for apps in the trusted Zenova online feed."""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
import urllib.request

from .catalog import App

MAX_PACKAGE_SIZE = 20 * 1024 * 1024
PACKAGE_RE = re.compile(r"^[a-z0-9][a-z0-9+.-]+$")


def package_installed(package: str) -> bool:
    if not PACKAGE_RE.fullmatch(package):
        return False
    result = subprocess.run(
        ["dpkg-query", "-W", "-f=${Status}", package],
        text=True, capture_output=True, timeout=15, check=False,
    )
    return result.returncode == 0 and result.stdout.strip() == "install ok installed"


def update_available(package: str, version: str) -> bool:
    """True when the feed version is newer than the installed one."""
    if not PACKAGE_RE.fullmatch(package) or not version:
        return False
    installed = subprocess.run(
        ["dpkg-query", "-W", "-f=${Version}", package],
        text=True, capture_output=True, timeout=15, check=False,
    ).stdout.strip()
    return bool(installed) and subprocess.run(
        ["dpkg", "--compare-versions", version, "gt", installed],
        timeout=15, check=False,
    ).returncode == 0


def prepare_install(app: App) -> tuple[str, str]:
    """Download, hash-check, inspect and simulate; never changes installed packages."""
    if not app.download_url or not re.fullmatch(r"[0-9a-f]{64}", app.sha256):
        raise ValueError("This app has no verifiable package download.")
    if not PACKAGE_RE.fullmatch(app.package):
        raise ValueError("The package name is invalid.")
    request = urllib.request.Request(
        app.download_url, headers={"User-Agent": "Zenova-Store/0.1.4"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = response.read(MAX_PACKAGE_SIZE + 1)
    if len(payload) > MAX_PACKAGE_SIZE:
        raise ValueError("The package exceeds the 20 MiB safety limit.")
    if hashlib.sha256(payload).hexdigest() != app.sha256:
        raise ValueError("SHA-256 verification failed. The package was not installed.")
    fd, path = tempfile.mkstemp(prefix="zenova-store-", suffix=".deb")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
        package = subprocess.run(
            ["dpkg-deb", "-f", path, "Package"],
            text=True, capture_output=True, timeout=15, check=True,
        ).stdout.strip()
        version = subprocess.run(
            ["dpkg-deb", "-f", path, "Version"],
            text=True, capture_output=True, timeout=15, check=True,
        ).stdout.strip()
        if package != app.package or version != app.version:
            raise ValueError("The downloaded package identity does not match the catalogue.")
        simulation = subprocess.run(
            ["apt-get", "-s", "--no-remove", "--no-install-recommends",
             "install", path],
            text=True, capture_output=True, timeout=180, check=False,
        )
        if simulation.returncode:
            raise RuntimeError("APT could not prepare a safe installation plan.\n" + simulation.stderr[-4000:])
        lines = simulation.stdout.splitlines()
        if any(line.startswith("Remv ") for line in lines):
            raise RuntimeError("APT proposed removing packages. Installation is blocked.\n" + simulation.stdout[-4000:])
        if not any(line.startswith(f"Inst {app.package} ") for line in lines):
            raise RuntimeError("APT's plan did not include the requested application.\n" + simulation.stdout[-4000:])
        return path, simulation.stdout[-7000:]
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise


def _operations(output: str) -> list[str]:
    return [
        line for line in output.splitlines()
        if line.startswith(("Inst ", "Remv ", "Conf "))
    ]


def execute_install(path: str, approved_plan: str) -> str:
    check = subprocess.run(
        ["apt-get", "-s", "--no-remove", "--no-install-recommends", "install", path],
        text=True, capture_output=True, timeout=180, check=False,
    )
    if check.returncode or _operations(check.stdout) != _operations(approved_plan):
        raise RuntimeError(
            "APT's installation plan changed after your review. Nothing was installed. "
            "Refresh the catalogue and review the new plan.\\n"
            + (check.stdout + "\\n" + check.stderr)[-5000:]
        )
    result = subprocess.run(
        ["pkexec", "apt-get", "install", "-y", "--no-remove",
         "--no-install-recommends", path],
        text=True, capture_output=True, timeout=900, check=False,
    )
    output = (result.stdout + "\n" + result.stderr)[-9000:]
    if result.returncode:
        raise RuntimeError(output or "Package installation failed.")
    return output or "Installation completed."


def prepare_remove(package: str) -> str:
    if not PACKAGE_RE.fullmatch(package):
        raise ValueError("The package name is invalid.")
    simulation = subprocess.run(
        ["apt-get", "-s", "remove", "--no-auto-remove", "--", package],
        text=True, capture_output=True, timeout=180, check=False,
    )
    if simulation.returncode:
        raise RuntimeError("APT could not prepare the removal plan.\n" + simulation.stderr[-4000:])
    removals = [
        line.split()[1] for line in simulation.stdout.splitlines()
        if line.startswith("Remv ") and len(line.split()) > 1
    ]
    if removals != [package]:
        raise RuntimeError(
            "Removal is blocked because APT's plan includes other packages.\n"
            + simulation.stdout[-5000:]
        )
    return simulation.stdout[-7000:]


def execute_remove(package: str, approved_plan: str) -> str:
    if not PACKAGE_RE.fullmatch(package):
        raise ValueError("The package name is invalid.")
    check = subprocess.run(
        ["apt-get", "-s", "remove", "--no-auto-remove", "--", package],
        text=True, capture_output=True, timeout=180, check=False,
    )
    removals = [
        line.split()[1] for line in check.stdout.splitlines()
        if line.startswith("Remv ") and len(line.split()) > 1
    ]
    if (
        check.returncode
        or removals != [package]
        or _operations(check.stdout) != _operations(approved_plan)
    ):
        raise RuntimeError(
            "APT's removal plan changed after your review. Nothing was removed.\\n"
            + (check.stdout + "\\n" + check.stderr)[-5000:]
        )
    result = subprocess.run(
        ["pkexec", "apt-get", "remove", "-y", "--no-auto-remove", "--", package],
        text=True, capture_output=True, timeout=900, check=False,
    )
    output = (result.stdout + "\n" + result.stderr)[-9000:]
    if result.returncode:
        raise RuntimeError(output or "Package removal failed.")
    return output or "Removal completed."
