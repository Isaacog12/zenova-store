# Zenova Music

Zenova Music is a native GTK 4 / Libadwaita desktop music library and local audio player.

## Current capabilities

- Index MP3, FLAC, M4A/MP4, Ogg, Opus, WAV, AAC, WMA and AIFF files in a user-selected folder.
- Read common title, artist, album and duration tags with Mutagen.
- Play local files through GStreamer.
- Search the indexed collection by title, artist or album.
- Browse songs, albums, artists and recently added music.
- Create persistent playlists, add tracks to them and maintain favourites.
- Control play/pause, previous/next, seek and volume from the persistent player bar.
- Store the library index and playlists in SQLite under `~/.local/share/zenova-music`.

## Data and safety

Zenova Music only indexes files in folders the user chooses (and the conventional `~/Music` folder when it exists). It does not upload, move, rename, delete, or redistribute audio files. Metadata, favourites, playlists and play counts remain in the user's local data directory.

The app does not ship music or bypass subscription, DRM, or licensing restrictions. The first release is a local-library player. Any future online catalogue or subscription streaming integration must use a provider that authorises playback and grants the required rights.

## Package

- Debian package: `zenova-music`
- Desktop ID: `name.zenova.Music`
- Launcher: `zenova-music`
- Runtime: Python 3, GTK 4, Libadwaita, GStreamer, Mutagen
- Version: `0.1.0`

The Store feed builder discovers `zenova-music-app` automatically. A successful app-feed publishing workflow makes the package available to Zenova Store clients.
