#!/usr/bin/python3
from __future__ import annotations
import os
import pwd
import subprocess
import sys
from pathlib import Path

EXTENSION = "desktop-widgets@zenova"
ACTION = "disable" if "--disable" in sys.argv else "enable"

def apply(username: str, runtime: Path | None = None) -> None:
    command = ["gnome-extensions", ACTION, EXTENSION]
    if runtime is None:
        subprocess.run(command, check=False)
        return
    env = {
        "XDG_RUNTIME_DIR": str(runtime),
        "DBUS_SESSION_BUS_ADDRESS": f"unix:path={runtime / 'bus'}",
        "PATH": "/usr/local/bin:/usr/bin:/bin",
    }
    subprocess.run(["runuser", "-u", username, "--", "env",
                    *[f"{key}={value}" for key, value in env.items()],
                    *command], check=False)

def main() -> int:
    if os.geteuid() != 0:
        apply(pwd.getpwuid(os.getuid()).pw_name)
        return 0
    for runtime in Path("/run/user").glob("[0-9]*"):
        if not (runtime / "bus").exists():
            continue
        try:
            user = pwd.getpwuid(int(runtime.name)).pw_name
        except (KeyError, ValueError):
            continue
        apply(user, runtime)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
