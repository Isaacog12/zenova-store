#!/usr/bin/python3
from __future__ import annotations
import os
import pwd
import subprocess
import sys
from pathlib import Path

EXTENSION = "mission-control@zenova"
ACTION = "--disable" if "--disable" in sys.argv else "--enable"

def run_for_user(username: str, runtime: Path | None = None) -> None:
    command = ["gnome-extensions", ACTION[2:], EXTENSION]
    if runtime is None:
        subprocess.run(command, check=False)
        return
    env = os.environ.copy()
    env["XDG_RUNTIME_DIR"] = str(runtime)
    env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={runtime / 'bus'}"
    subprocess.run(["runuser", "-u", username, "--", "env",
                    f"XDG_RUNTIME_DIR={env['XDG_RUNTIME_DIR']}",
                    f"DBUS_SESSION_BUS_ADDRESS={env['DBUS_SESSION_BUS_ADDRESS']}",
                    *command], check=False)

def main() -> int:
    if os.geteuid() != 0:
        run_for_user(pwd.getpwuid(os.getuid()).pw_name)
        return 0
    for runtime in Path("/run/user").glob("[0-9]*"):
        if not runtime.is_dir() or not (runtime / "bus").exists():
            continue
        try:
            username = pwd.getpwuid(int(runtime.name)).pw_name
        except (KeyError, ValueError):
            continue
        run_for_user(username, runtime)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
