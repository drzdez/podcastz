# Spec: podcastz player for Android (iOS later)

Status: version 0.1 is in `apps/android` (2026-12-30); the rest of this page is the plan for later versions. Where they differ, this section holds.

**In 0.1:** adding a ZIP (`schemas/podcast-package.schema.json`, made by `podcastz pack`) or audio files with the system picker, "open with" and "share"; text with chapters and replicas; background playback with lock screen, headphones and Android Auto; speed; after the episode ends. **Not yet:** bookmarks, choice of storage, *Newest in Downloads*, iOS.

**Shared OneDrive folder:** `OneDriveFolder.kt` lists a folder of a personal OneDrive shared with "Anyone with the link" the way the OneDrive web page does for a visitor. It is not a documented API. `FolderWorker` checks it every 15 minutes (the shortest interval Android allows; Doze delays it). Whole packages are downloaded when their `cTag` changes; a podcast whose file is no longer in the folder is removed from the phone at the next successful check (not while it plays, and not when the folder is empty). Podcasts added by hand stay, and the listening positions are kept in case it comes back.

**Modules** (Kotlin; a shared Rust core is decided again when iOS starts):

| Module | Content |
|---|---|
| `player-core` | episodes, order, skip and after-end rules, search, manifest and package; no Android types; rules checked by `src/test/resources/rules.json` |
| `player-service` | `PodcastPlaybackService` (Media3) |
| `player-ui` | Compose components: controls, transcript, choices |
| `app` | the standalone player |

**Using the player in another app:** the `Application` implements `PlayerHost` and hands over an `EpisodeSource` (episodes and folders), a `PlayerStore` (positions and settings) and a `PlayerConfig`. The app declares an empty subclass of `PodcastPlaybackService` in its manifest, as `apps/android/app/src/main/AndroidManifest.xml` shows. Its screens talk to the service through a Media3 `MediaController`; a media item with only the episode id starts the episode where the listener stopped.

Original proposal (2026-12-01). Technology per the devstack standard (ADR 0005 shared Rust core, ADR 0008 audio playback), reference project for the Android build setup: another personal app with `apps/android` + a Rust core. Decisions by the maintainer: lives in this repository, import by file picker plus an optional "newest audio in Downloads", distributed as an APK from GitHub Releases first.

## Behaviour of the standalone app (since 0.2.0)

- **First screen: only podcasts**, one card each: name (large), description (small, can be hidden), picture or icon or nothing (a setting). It does not play by itself.
- **A tap on a podcast** opens it and goes on playing where the listener stopped in it. Its page lists only the names of episodes.
- **A tap on an episode** plays it. The text opens by a double tap, a long press or the button *Text*, or always, when the listener turns it on in Settings.
- **The playing episode** is marked over the whole row and stays on the screen: the list scrolls to it when it changes, and four seconds after the listener scrolled away.
- ***All podcasts*** or Back leads to the first screen and pauses. Another app, a dark screen or a call notification do not count as leaving; opening the app from the notification shows what is playing.
- **Next** leads to the beginning of the next episode. **Previous** leads to the beginning of this one, in its first 5 s to the previous one; right after Next (within 5 s) it returns exactly to the place left. On the screen a skip also starts a paused player, in a car and on headphones a pause stays (`Skip.kt`, `PlayerControls.kt`; shared with the apps that embed the player).
- **Removing** has two ways: *Hide* (stays on the phone and up to date) and *Delete* (frees the space, does not come back by itself, not even with a new version).
- **Overview of all podcasts**: to download, on the phone, hidden, deleted, not wanted, with the ways between them (`Manage.kt`).
- **Which podcasts of the shared folder are downloaded** is a setting: all, or only the chosen ones, new ones are then offered. Those on the phone are always updated by themselves.
- A look changed on the phone (*Appearance*) is kept beside the package and survives its updates.

## What it does

- Plays podcastz episodes with their **script tree**: podcast → episode → chapter → replica (speaker and text). The replica being spoken is highlighted; tapping a chapter or replica plays from there.
- **Resumes** where you stopped, one second earlier after a pause of at least 3 s, because Bluetooth outputs that fell asleep swallow the first words (per episode, and the last episode played opens at start).
- **Bookmarks as tabs**: a row of tabs at the top, each one an exact place. A bookmark points to the start of a chapter, the start of a replica, or any moment in the episode; it has a name (default: chapter or replica text) and opens the tree scrolled to that place.
- **Library storage you choose**: internal storage or the SD card, with the free space of each shown before importing and in Settings.
- **Import** from anywhere the system file picker reaches (internal storage, SD card, USB disk, Google Drive, Downloads): a ZIP, several audio files or a folder. A **Newest in Downloads** button lists the newest ZIP and the last N audio files there (asks once for the audio-files permission).
- **After the episode ends** (setting `podcast_after_end`, the same name and values in every podcastz player and in apps that embed it): `next` (default) plays the following episode in the podcast's order, always from its beginning, even if it was partly played before; `stop` stops; `repeat` plays the episode again. The order is the podcast's display order, which may differ from the episode number `NN` (`NN` stays the episode id and the cache key). The playback service applies the setting, so it works with the screen off. Starting the podcast (play, the car, choosing an episode in the list) continues where the listener stopped, also in the middle of an episode.
- Later: playing from a server (streaming or download), iOS, Android Auto.

## What it plays (the package)

A podcast package is a folder or a ZIP with:

```
podcast.json            optional: title, language, speakers (from the project)
NN-slug.mp3             episodes
NN-slug.json            timing manifest: chapters and replicas with start/end (written by podcastz build)
```

Plain audio files without a manifest are played too (no tree, just the file; chapters if the MP3 carries chapter tags later). The desktop app gets an **Export for phone** action (and `podcastz pack <project>`) that writes such a ZIP; `publish` to a synced folder keeps working.

**Shared manifest schema.** This is the second consumer of the timing manifest, so the schema becomes shared and versioned (ADR 0008 point 6): `schemas/episode-manifest.schema.json` in this repository, a `schema: 1` field in every manifest (absent = 1), parsed by the Rust player core and validated by a test against manifests written by `podcastz build`.

## Architecture

| Part | Where | Does |
|---|---|---|
| `crates/player-core` (Rust, UniFFI) | this repo | parse and validate manifests and packages (ZIP), library model (podcasts, episodes, chapters, replicas), positions and bookmarks (SQLite), "where am I" queries (replica at time t, chapter of a replica), later the server client and download logic |
| `apps/android` (Kotlin, Jetpack Compose) | this repo | UI, `MediaSessionService` with Media3 ExoPlayer (background playback, notification, lock screen, headphones, Bluetooth, audio focus), file picker (SAF) and copying into the library, optional MediaStore query of Downloads, storage choice and free space (`getExternalFilesDirs`, `StorageManager`/`StatFs`), update check |
| `apps/ios` (later, SwiftUI) | this repo | the same core; AVPlayer, AVAudioSession, Now Playing and remote commands |

The player runs natively; the core never drives playback, it receives position and end events and keeps the state. Gradle builds the Rust library with cargo-ndk and generates the Kotlin bindings with uniffi-bindgen (library mode); a fake-core source set lets the UI be developed without Rust (as in the reference project).

Versions as the reference project: AGP 9.4, Kotlin 2.4, Compose BOM 2026.09, Media3 1.11, minSdk 26, targetSdk 36.

## Library on the device

- App-specific storage on the chosen volume (no storage permission): `<volume>/Android/data/io.github.drzdez.podcastz/files/library/<podcast-slug>/…`. Moving the library to another volume copies it and updates the database.
- The database (positions, bookmarks, library index) lives in internal app storage and survives moving the audio.
- Removing a podcast deletes its files; bookmarks and positions go with it.

## Screens

1. **Library**: podcasts with title, number of episodes, total length, progress; *Import* (picker), *Newest in Downloads*; storage line ("SD card: 12.4 GB free").
2. **Podcast**: episodes with length and progress; continue button.
3. **Player and tree** (the main screen):
   - top: bookmark tabs (scrollable), *+* adds a bookmark here (choose: start of chapter, start of replica, exact time);
   - middle: the tree, chapters collapsible, replicas with speaker; current replica highlighted and followed (toggle);
   - bottom: player bar: play/pause, −15/+30 s, previous/next chapter, seek bar with chapter marks, speed 0.8–2×, sleep timer;
   - episode position "Episode X of Y" (place in the podcast's display order, not the number `NN`) and below the controls two buttons *Previous episode* and *Next episode*, each with the target episode's title (two lines, shortened); on the first or last episode only one button is shown. Jumping saves the position of the episode being left, starts the target from its beginning (as after the end of an episode) and switches the title, description and length on the screen. *Previous episode* first returns to the beginning of the playing episode; when the listener is already there (within 5 seconds), it goes to the beginning of the previous one. Pressed right after *Next episode*, it returns to the place that was left.
4. **Bookmarks** (all bookmarks across podcasts, rename, delete, sort).
5. **Settings**: library volume and free space, after the episode ends (next / stop / repeat), follow text, skip lengths, update check (on/off, check now), about and release notes.

## Distribution

- Built and signed on GitHub Actions on tags `android-v*`; APK attached to a GitHub Release; own `apps/android/CHANGELOG.md`.
- Signing keystore per the release-secrets rule: `.signing/podcastz-android-release.jks`, passwords in Bitwarden, copies in GitHub secrets; losing it ends updates.
- The app checks the latest `android-v*` release and offers the download; Android verifies that the update is signed with the same certificate. Google Play later (developer account, AAB, Play App Signing). To check: Google's developer verification for sideloaded apps.

## Phases

1. Shared manifest schema + `schema` field + `podcastz pack`/Export for phone; `crates/player-core` with manifest/package parsing, library and bookmarks, tests.
2. Android skeleton from the reference project (fake core), player service with Media3, library import via picker, tree and resume.
3. Bookmark tabs, storage choice and free space, Newest in Downloads, settings.
4. GitHub build, signing, release, update check.
5. Later: server playback, iOS, Android Auto, Play.

## Open questions

- Should Export for phone include the scripts' text only through the manifests (current: every replica's text is in the manifest), or also the Markdown scripts?
- Sync of positions and bookmarks between the phone and the desktop app (later, with the server)?
