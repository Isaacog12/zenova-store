#!/usr/bin/env python3
"""Add a picture to Zenova Gallery: add_wallpaper.py IMAGE "Name" "Category" "Credit" """
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

if len(sys.argv) != 5:
    sys.exit(__doc__)
source, name, category, credit = sys.argv[1:]
content = Path(__file__).resolve().parents[1] / "gallery-content"
ident = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60]
listing = content / "catalogue.json"
items = json.loads(listing.read_text())
if not ident or any(i["id"] == ident for i in items):
    sys.exit("Choose a different name: it is empty or already used.")
full = content / "full" / f"{ident}.jpg"
subprocess.run(["convert", source + "[0]", "-auto-orient", "-resize", "1920x1080^", "-gravity",
                "center", "-extent", "1920x1080", "-strip", "-quality", "90", str(full)], check=True)
subprocess.run(["convert", str(full), "-resize", "320x180", str(content / "thumbs" / full.name)], check=True)
data = full.read_bytes()
items.append(dict(id=ident, name=name, category=category, credit=credit,
                  size=len(data), sha256=hashlib.sha256(data).hexdigest()))
listing.write_text(json.dumps(items, indent=1) + "\n")
print(f"Added {name}. Now commit and push.")
