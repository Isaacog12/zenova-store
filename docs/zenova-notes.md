# Zenova Notes

**Category:** Productivity  
**Package:** `zenova-notes`  
**Version:** 1.0.0

Zenova Notes is a small, offline-first desktop notes application for Zenova OS.

## Features
- Create and organise multiple notes.
- Search note titles and contents.
- Save edits automatically to a local SQLite database.
- Export any note as a Markdown (`.md`) file.
- No account, cloud sync, telemetry, or network access.

## Data location
Notes are stored in `$XDG_DATA_HOME/zenova-notes/notes.db`, or `~/.local/share/zenova-notes/notes.db` when XDG_DATA_HOME is unset.

Uninstalling the package does not delete the user's notes. Users can back them up by copying the database file or exporting individual notes.

## Safety
The app runs as the logged-in user, creates no services, adds no repositories, and uses only Python, GTK4, Libadwaita, and SQLite.
