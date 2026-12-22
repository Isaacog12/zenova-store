# Zenova Store

Zenova's desktop application store, built with Python 3, GTK 4, and Libadwaita.

Development is in progress. The initial implementation will use real AppStream metadata for application discovery; package transactions will be integrated only after target-system compatibility and safety checks.

## Zenova desktop applications

This repository also contains separately packaged desktop applications:

| Application | Package | Desktop ID | Runtime |
|---|---|---|---|
| Zenova Files | `zenova-files` | `name.zenova.Files` | GTK 4 / Libadwaita |
| Zenova Browser | `zenova-browser` | `name.zenova.Browser` | GTK 4 / Libadwaita / WebKitGTK 6.0 |
| Zenova Music | `zenova-music` | `name.zenova.Music` | GTK 4 / Libadwaita / GStreamer |

Zenova Files provides folder navigation, in-folder search, copy/cut/paste, rename,
new-folder creation, opening files with their default applications, and safe
Trash integration. Zenova Browser provides tabs, address/search navigation,
bookmarks, history, downloads, and ephemeral private tabs. Browser history and
bookmarks are stored per-user under `~/.local/share/zenova-browser`; private
tabs do not write history or bookmarks.

Zenova Music indexes audio files in folders selected by the user and plays them
locally with GStreamer. Its SQLite library, favourites and playlists are stored
under `~/.local/share/zenova-music`; original audio files are never moved or
modified. It supports common formats including MP3, FLAC, M4A, Ogg, Opus, WAV
and AAC when the corresponding GStreamer plugins are installed.

The browser uses WebKitGTK rather than embedding Safari or copying Apple's
proprietary implementation. These applications are packaged by
`tools/build_feed.py` and are included in the existing Zenova Store release
feed after their changes are merged to `main`. Real screenshots should be
captured from a running Zenova desktop before adding Store gallery images.
