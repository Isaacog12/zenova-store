#!/usr/bin/python3
"""Enable or disable the extension for active graphical user sessions."""
from __future__ import annotations

import glob
import os
import pwd
import subprocess
import sys

from gi.repository import Gio

EXTENSION_ID = "lockscreen@zenova"
EXTENSION_DIR = "/usr/share/gnome-shell/extensions/" + EXTENSION_ID


def update_for_current_user(enable: bool) -> bool:
    if enable and not os.path.isfile(os.path.join(EXTENSION_DIR, "metadata.json")):
        return False
    settings = Gio.Settings.new("org.gnome.shell")
    current = list(settings.get_strv("enabled-extensions"))
    updated = list(current)
    if enable and EXTENSION_ID not in updated:
        updated.append(EXTENSION_ID)
    elif not enable:
        updated = [item for item in updated if item != EXTENSION_ID]
    if updated != current:
        return settings.set_strv("enabled-extensions", updated)
    return True


def update_active_sessions(enable: bool) -> int:
    changed = 0
    for runtime in glob.glob("/run/user/[0-9]*"):
        bus = os.path.join(runtime, "bus")
        if not os.path.exists(bus):
            continue
        try:
            uid = int(runtime.rsplit("/", 1)[1])
            account = pwd.getpwuid(uid)
        except (ValueError, KeyError):
            continue
        if uid == 0:
            continue
        env = os.environ.copy()
        env["XDG_RUNTIME_DIR"] = runtime
        env["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=" + bus
        command = [
            "runuser", "-u", account.pw_name, "--",
            sys.executable, os.path.abspath(__file__),
            "--enable" if enable else "--disable",
        ]
        result = subprocess.run(command, env=env, check=False, timeout=20)
        if result.returncode == 0:
            changed += 1
    return changed


def main() -> int:
    enable = "--disable" not in sys.argv[1:]
    if os.geteuid() == 0:
        update_active_sessions(enable)
        return 0
    return 0 if update_for_current_user(enable) else 1


if __name__ == "__main__":
    raise SystemExit(main())
