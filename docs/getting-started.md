# Getting started

podcastz has three parts. You need the first two; the app is optional.

| Part | What it does | Install |
|---|---|---|
| `podcastz` CLI | project folders, checks, prices, text-to-speech, mixing, publishing | Python package (step 1) |
| Claude Code plugin | skills that interview you, research, write and review the podcast in your own AI session | Claude Code plugin (step 3) |
| Desktop app | shows your podcasts, lets you approve sources, leave requests for the session, and make the audio | installer (coming); today from source (step 6) |

## 1. The CLI

Requirements: Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```sh
uv tool install "git+https://github.com/drzdez/podcastz#subdirectory=core"
podcastz --version
```

From a clone of the repository: `uv tool install --editable ./core`.

## 2. ffmpeg

Audio is normalised and mixed with ffmpeg; `ffmpeg` and `ffprobe` must be on PATH. Checking recordings for missing words needs a full build of ffmpeg 8 or newer (with whisper).

- Windows: `winget install Gyan.FFmpeg`
- macOS: `brew install ffmpeg`
- Debian/Ubuntu: `sudo apt install ffmpeg`

## 3. The Claude Code plugin

In Claude Code:

```
/plugin marketplace add drzdez/podcastz
/plugin install podcastz@podcastz
```

Other AI tools can follow the `AGENTS.md` that every project contains; they get the same steps, without the slash commands.

## 4. A workspace for your podcasts

A workspace is one folder that holds all your podcasts (one subfolder each). The app opens it. Each podcast has its own AI session, which runs in the podcast's subfolder.

In the app: *Podcasts → Start a new podcast → My podcast*, write a name and press *Create*. The app offers your default place (set in *Settings → Place for my podcasts*; `Podcasts` in your home folder until you set one), or pick another one; it prepares the folder, creates the podcast and offers to start the AI session, which interviews you. *For another project or person* gives a prompt to copy instead: the podcast is then kept and prepared in that project. Without the app:

```sh
podcastz workspace init ~/Podcasts
```

This adds `podcastz.workspace.json`, a `.podcastz/` folder for runtime files (ignored by git), and `.claude/settings.json`, which enables the plugin for Claude Code. `podcastz new <name>` creates a podcast there with its own `.claude/settings.json`, because Claude Code reads these settings only from the folder it starts in (for a podcast made by an older version: `podcastz workspace session <name>`; the app does it by itself).

### Keep your podcasts safe

Sources and scripts are the work you cannot get back, and recordings cost money. podcastz keeps no copy of them anywhere by itself, so the app asks at the first start where they should be (later in *Settings → Where podcasts are kept*):

- **Git and a backed-up place (recommended).** Texts and sources are in a Git repository: a history of every change, versions you can return to, and a copy on the server. Recordings are too large for Git, so podcastz copies them to a backed-up folder (OneDrive, Google Drive, a network drive) or to S3 storage. Use a private repository when the sources are not yours to publish.
- **One backed-up folder.** Without Git: texts, sources and recordings are together, for example in OneDrive, and nothing else is needed.

#### Texts and sources in Git

The app shows, in every podcast of yours, how many files changed, and offers:

- *Push…* lists the changed files, saves them (a commit) and sends them to the remote repository.
- *Save a version…* does the same and marks the state with a tag, for example `how-dns-works/v2`. Use it when a podcast is finished or before a bigger change.

Only the files of that podcast are saved (with `podcastz.workspace.json` and `.gitignore`); other changes in the repository stay as they are. The app never overwrites anything in the remote: when it has newer changes, get them first with `git pull`. Without the app: `podcastz storage status|push|version <podcast>`.

To set it up, create an empty private repository, for example on GitHub, and write its address in *Settings → Where podcasts are kept* (or run `podcastz workspace git <folder> --remote <address>`).

The first push from the app sends everything. Git needs your name and e-mail (`git config user.name`, `git config user.email`) and signs you in to the server with its own sign-in window.

#### Recordings

podcastz works with recordings in the podcast's folder. After each generation it copies the new ones to the place you chose: the episodes and the paid sentences they are made of, so that after losing a computer you pay for nothing twice.

- **A backed-up folder:** choose a folder outside your podcasts, for example `OneDrive/Podcast recordings`. Every podcast gets its own subfolder.
- **S3 storage** (Amazon S3, Cloudflare R2, Backblaze B2, MinIO or another compatible server): the address, region, bucket and an access key that may list, read and write objects in that bucket. The keys are kept only in the credential store of your operating system.
- Nothing is ever deleted in the copy.

The podcast's `recordings.json`, saved in Git with the texts, says which recordings belong to the scripts and where they are, also with a web link if you give one. It contains the folder or the address and bucket of the storage, never keys. On another computer, get the texts from Git, set the same place in Settings, and the podcast offers *Get them*.

When a recording was changed on two computers, nothing is overwritten and the app asks which one to keep. Podcasts of other projects are not copied by themselves.

### Listen on the phone

The podcastz app for Android (releases named `android-v…`) plays finished podcasts with their text and chapters. Two ways to get them there:

- **A folder that keeps itself current:** in *Settings → Phone app* choose a folder in OneDrive. After each generation the finished podcast is saved there as one ZIP. Share the folder with "Anyone with the link" for viewing and paste the link into Settings of the app on the phone; it downloads what is new.
- **By hand:** *Export for phone…* in the *Audio* tab writes the same ZIP anywhere; open it in the app on the phone.

The phone folder is not a backup. The backup of recordings holds all the parts, also the paid sentences, and is only for you; the phone folder holds finished podcasts and whoever has the link can download them. That is why they must be two different folders, and why podcasts of other projects go to the phone folder only when you tick *After generating, save to the phone folder* in their *Audio* tab (*Settings* shows all of them). Without the app: `podcastz phone config --folder <folder>`, `podcastz phone on|off|save|status <podcast>`.

Without the app: `podcastz recordings config --folder <folder>`, then `podcastz recordings status|backup|restore <podcast>`.

## 5. Text-to-speech keys

You need a key from at least one provider:

- ElevenLabs (`eleven_v4`, best quality; voices from its library need a paid plan)
- OpenAI (`gpt-4o-mini-tts`, cheap, accepts pronunciation instructions; OpenAI switches it off on 6 January 2027)

In the *Audio* tab, *Compare and rate the voices* lets you listen to them, see whether they sound like a woman or a man, and keep your own stars and notes.

Store the key in your operating system's credential store:

```sh
podcastz key set openai        # prompts for the key; nothing is printed
podcastz key test openai       # checks it without spending money
podcastz key status            # shows where each key comes from, never the key
```

The app's Settings page writes the same entry and checks the key when you save it. Store keys this way, not in environment variables: variables are only an exception for CI, development and tests. If one is set anyway, the lookup order is `PODCASTZ_OPENAI_API_KEY` (an explicit override), then the stored key, then `OPENAI_API_KEY` (the same for `ELEVENLABS`), so an old generic variable never hides a key you saved. Never paste a key into a conversation with an AI assistant.

## 6. The app (optional, from source for now)

Requirements: Node.js, Rust, and on Linux the Tauri system packages.

```sh
cd app
npm install
npm run tauri dev
```

Choose your workspace folder on the first page. Installers with automatic updates will be published on the GitHub Releases page.

## 7. Your first podcast

Open the podcast in the app and press *Start*, or start Claude Code (`claude`) in the podcast's folder, and run (the app does it for you):

```
/podcastz:prepare
```

The session interviews you, collects and registers sources, writes and reviews the scripts, and tells you when they are ready. Then make the audio in the app (*Generate audio*) or in the session (`/podcastz:audio`). Either way you see the price first and confirm it.

[How the data flows](how-it-works.md) explains what happens in the folder at each step.

## 8. Podcasts that belong to another project

A podcast can also live in another project's repository (for example an app that wants learning audio). That project's AI session creates the folder (`podcastz new podcast/<slug>`), writes and keeps the scripts, and opens the podcast in the app with `podcastz open podcast/<slug>` to make the audio. podcastz keeps nothing about such a podcast. Give the session the instructions from `podcastz handoff` (or Help → *Podcasts in another project* in the app). See [the spec](spec-projects-and-orders.md).
