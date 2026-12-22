#!/usr/bin/env python3
"""Capture a real Zenova Music GTK window for the Store feed under Xvfb."""
from __future__ import annotations

import math
import os
import subprocess
import tempfile
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_SOURCE = ROOT / "zenova-music-app/usr/lib/zenova-music"
OUTPUT = ROOT / "store-assets/zenova-music/screenshots/1.png"

SAMPLE_TRACKS = (
    "Afterglow Avenue",
    "Blue Horizon",
    "Midnight in Abuja",
    "Northern Lights",
    "Quiet Morning",
    "Sunset Drive",
)


def create_demo_audio(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for index, title in enumerate(SAMPLE_TRACKS):
        path = folder / f"{title}.wav"
        sample_rate = 8000
        frames = bytearray()
        frequency = 180 + index * 35
        for sample in range(sample_rate * 8):
            value = int(900 * math.sin(2 * math.pi * frequency * sample / sample_rate))
            frames.extend(value.to_bytes(2, byteorder="little", signed=True))
        with wave.open(str(path), "wb") as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(sample_rate)
            audio.writeframes(frames)


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="zenova-music-shot-") as temporary:
        home = Path(temporary)
        music = home / "Music"
        create_demo_audio(music)
        env = os.environ.copy()
        env.update({
            "HOME": str(home),
            "XDG_DATA_HOME": str(home / ".local/share"),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_MUSIC_DIR": str(music),
            "PYTHONPATH": str(APP_SOURCE),
            "GDK_BACKEND": "x11",
        })
        shell = r"""
set -eu
openbox >/tmp/zenova-music-openbox.log 2>&1 &
wm_pid=$!
python3 -c 'from zenova_music.app import main; raise SystemExit(main())' >/tmp/zenova-music-app.log 2>&1 &
app_pid=$!
cleanup() {
  kill "$app_pid" "$wm_pid" 2>/dev/null || true
}
trap cleanup EXIT
for attempt in $(seq 1 30); do
  if wmctrl -r "Zenova Music" -b add,maximized_vert,maximized_horz 2>/dev/null; then
    break
  fi
  sleep 1
done
sleep 3
import -window root "$ZENOVA_SCREENSHOT"
test -s "$ZENOVA_SCREENSHOT"
"""
        env["ZENOVA_SCREENSHOT"] = str(OUTPUT)
        subprocess.run(
            [
                "xvfb-run", "-a", "-s", "-screen 0 1440x900x24",
                "dbus-run-session", "--", "bash", "-lc", shell,
            ],
            env=env,
            check=True,
            timeout=60,
        )
        # Strip excess metadata and keep the catalogue asset comfortably small.
        subprocess.run(
            ["convert", str(OUTPUT), "-strip", "-define", "png:compression-level=9", str(OUTPUT)],
            check=True,
            timeout=30,
        )
    data = OUTPUT.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) > 1_500_000:
        raise SystemExit("Zenova Music screenshot is not a valid Store-sized PNG")
    print(f"Captured {OUTPUT} ({len(data)} bytes)")


if __name__ == "__main__":
    main()
