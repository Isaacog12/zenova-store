#!/usr/bin/env python3
"""Build every *-app folder into dist/ and write the Store feed."""
import json, subprocess
from pathlib import Path

Path("dist").mkdir(exist_ok=True)
apps = []
for root in sorted(set([Path("test-app"), *Path(".").glob("*-app")])):
    control = dict(l.split(": ", 1) for l in (root / "DEBIAN/control").read_text().splitlines() if ": " in l and l[0] != " ")
    desktop = next((root / "usr/share/applications").glob("*.desktop"))
    entry = dict(l.split("=", 1) for l in desktop.read_text().splitlines() if "=" in l)
    asset = f"{control['Package']}_{control['Version']}_all.deb"
    for binary in (root / "usr/bin").iterdir():
        binary.chmod(0o755)
    subprocess.run(["dpkg-deb", "--build", "--root-owner-group", str(root), f"dist/{asset}"], check=True)
    apps.append({"name": entry["Name"], "app_id": desktop.stem, "package": control["Package"],
                 "version": control["Version"], "summary": entry.get("Comment", control["Description"]),
                 "categories": [c for c in entry.get("Categories", "Utility").split(";") if c],
                 "icon": entry.get("Icon", "application-x-executable"), "asset": asset})
Path("dist/catalog.json").write_text(json.dumps({"schema": 1, "apps": apps}, indent=1))
