# Changelog

Release notes of podcastz, newest first. The desktop app shows the entry of a new version once after an install or update, and all of them in Help; the same text is the body of the GitHub Release. Every version heading is `## <version> – <YYYY-MM-DD>`.

## 0.1.28 – 2026-12-30

- **Woman or man?** Lists of voices say how each voice sounds, for every provider. It is found out each time the voices are listed, so changes at the provider show up: the provider's own word, else the pitch measured from its example of the voice, else an estimate. Point at the word to see which; you can correct it.
- **Your favourite voices:** *Compare and rate the voices* in the *Audio* tab gives a voice one to three stars and your own note, without changing the voices of the podcast. The best rated voices are first in every list, with their notes. Ratings belong to you, not to a podcast, and stay on this computer.
- **Listen to every voice:** ▶ next to a voice plays a line of your podcast already recorded with it, or the provider's example. For OpenAI, whose examples are in English or missing, one sentence in the language of your podcast can be recorded for the price shown on the button (usually less than a cent); it is kept for all your podcasts.

## 0.1.27 – 2026-12-30

- **Words are no longer lost on Bluetooth and in the car.** The recordings contained places of complete silence, in which some headphones, amplifiers and cars switch off and wake up late, so the first words after a pause were missing although they are in the recording. Episodes now have a very faint noise instead and start with a second of it; after a longer pause the player goes on a second earlier.
- Episodes made before show *assemble again (free)* once; *Do everything* in the *Audio* tab does it without new recordings, and the phone folder is updated.
- When assembling fails, for example on a full disk, the previous episode stays.

## 0.1.26 – 2026-12-30

- **Every podcast has a picture, an icon and, if you write one, a short description.** Podcasts without a choice of yours get one of 22 built-in pictures by their title and episodes. Change them at the top of the podcast (*Description, icon and picture…*), also to your own picture.
- The list of podcasts shows pictures, icons or names only, as you choose.
- The look goes to the phone with the podcast; the podcastz app for Android 0.2.0 shows it. Podcasts already in the phone folder offer *Save now* once.
- In the CLI: `podcastz look`.

## 0.1.25 – 2026-12-30

- **Whether a podcast goes to the phone folder is ticked where you generate its audio**, at the top of *What the audio needs*, also before the first generation. Without a folder, ticking it asks for one.
- *Settings* → *Phone app* is the overview of all podcasts, also of those without recordings.

## 0.1.24 – 2026-12-30

- **A folder for the phone app** (*Settings* → *Phone app*): after each generation the finished podcast is saved there as one ZIP. Share the folder from OneDrive, paste the link into the podcastz app for Android, and the phone always has the current recordings.
- Your own podcasts are saved there by themselves, podcasts of other projects only when you tick them, because whoever has the link can download the folder. The switch is also in the *Audio* tab. In the CLI: `podcastz phone`.
- *Settings* now says what the backup of recordings holds (all the parts, also the paid sentences) and what the phone folder holds (finished podcasts in ZIP).

## 0.1.23 – 2026-12-30

- **Fixed: the voice model and voices you choose stay chosen.** In 0.1.22 and earlier the page went back to the saved choice after a few seconds, so another model could hardly be picked.
- When a model has no key, the *Audio* tab says so in place of the empty voice lists, with buttons to add the key or to use a model you have a key for.
- **Export for phone** in the *Audio* tab (`podcastz pack`): the whole podcast in one ZIP with the recordings, texts and chapters. Sources, notes, voices and prices stay out. The podcastz app for Android that will open it is in preparation.
- The formats of the ZIP and of the episode manifest are described in `schemas/`.

## 0.1.22 – 2026-12-30

- **Fixed: *Start* of the AI session ended with "Windows cannot find podcastz-…"** when the app had been started by the installer. The app now finds Windows Terminal in that case too, and without Windows Terminal it opens a plain PowerShell window.
- **The podcast remembers.** Decisions, your preferences, pronunciation and open questions are kept as short notes in the podcast's folder (`notes/`), and a new AI session gets their list at its start. They are saved to Git with the podcast. Claude Code's own memory is switched off in podcasts, because it lies outside them and podcasts in one repository would share it.
- **Index of sources.** `sources/index.md` holds a summary, topics and the sections of every source with line numbers, so the AI session reads only the part it needs. A summary is marked as outdated when the text changes. The app shows the summaries in the *Sources* tab.
- Settings: the command of the AI session may set something first, for example another Claude configuration folder.
- CLI: `podcastz note add|list|index`, `podcastz source index`, `podcastz source set --summary --topics`. Plugin 0.3.10.

## 0.1.21 – 2026-12-30

- Only the last two versions are kept on the GitHub Releases page; older ones are removed when a new version is published. Their source code stays available under its tag. Nothing changes in the app itself.

## 0.1.20 – 2026-12-30

- **A tested structure for learning podcasts.** Scripts now open with the episode number, title and what you will learn, go straight to the topic, take one question per chapter (explanation, everyday example, exact rule, typical trap), and end with a short summary and the number and title again. Greetings, guest introductions and goodbyes are left out: in a series played in a row they only delay the content. Another form is used when you ask for it in the interview.
- The order of episodes is agreed in the plan, required episodes first and optional ones after them, because the number is spoken and changing it later costs money. The review checks the structure too.
- The structure is in the skills of the podcastz plugin (0.3.9; update the plugin in Claude Code) and in the `AGENTS.md` of new podcasts for other AI tools.

## 0.1.19 – 2026-12-30

- **Each podcast has its own AI session.** *Start* in an open podcast opens the session in a new window, in the folder of that podcast, so topics and sources of different podcasts do not mix. *Continue* goes on with the earlier conversation of that podcast, *Show* brings its window to the front, and the list of podcasts shows where a session is running.
- Requests for the AI session are left in the *Sources* tab of a podcast and only the session of that podcast gets them. The common field on the first page is gone.
- The podcastz plugin is enabled for each podcast by itself, also for podcasts made earlier (when you press *Start*). One session over all podcasts, started by hand in their common folder, still works.
- CLI: `podcastz new` enables the plugin in the new podcast, `podcastz workspace session <podcast>` in an existing one.

## 0.1.18 – 2026-12-30

- **Where podcasts are kept.** At the first start the app asks where your podcasts should be safe: texts and sources in a Git repository and recordings copied to a backed-up folder (OneDrive, Google Drive, a network drive) or S3 storage; or, without Git, everything in one backed-up folder. Later it is in Settings, where a folder can also be made a Git repository and connected to its remote.
- Podcasts in Git: *Push…* shows the changed files, saves them and sends them; *Save a version…* also marks the state with a tag, for example `how-dns-works/v2`. Only the files of that podcast are saved, and newer changes in the remote are never overwritten. Podcasts of other projects are saved by those projects.
- Recordings: after each generation the new episodes and the paid sentences they are made of are copied to the place you chose, so nothing is paid twice after losing a computer. Nothing is deleted there. `recordings.json` in the podcast says where the recordings are; on another computer *Get them* brings them. When a recording differs on two computers, the app asks which one to keep.
- S3 storage: Amazon S3, Cloudflare R2, Backblaze B2, MinIO and other compatible servers. The keys are only in the credential store of the operating system, and the connection is checked when you save it.
- *Start a new podcast* offers your default place, or another one for that podcast. The default place is in Settings.
- CLI: `podcastz storage status|push|version`, `podcastz recordings status|backup|restore|config`, `podcastz workspace git|place`.

## 0.1.17 – 2026-12-30

- **Start a new podcast** is one button on the first page, now called *Podcasts*. *My podcast* needs only a name: its folder is created in the one place for your podcasts, which you choose once. *For another project or person* gives a prompt to copy, with links to the instructions and the skill; the podcast is then prepared and kept in that project.
- A podcast without scripts shows the next step: start the AI session, which interviews you about the topic, length, language and sources, or copy the command into a session that is already running.
- A new podcast no longer reports errors in scripts that do not exist yet.
- CLI: `podcastz handoff --prompt [--title T]` prints the prompt for another project.

## 0.1.16 – 2026-12-29

- **OpenAI switches off all its text-to-speech models (`gpt-4o-mini-tts`, `tts-1`, `tts-1-hd`) on 6 January 2027.** Recordings you have stay, but lines changed after that day cannot be generated with them. The app says so in podcasts that use them. New podcasts start with `eleven_v4` by ElevenLabs.
- Audio: *Record everything with another model…* shows the price of another model or other voices before anything is saved, records a sample you can play in the app and compare, and then records the whole podcast. The audio of an episode is replaced only when its new recording is complete, and switching back costs nothing: the earlier recordings, voices and instructions are kept.
- Audio: voices can be chosen for groups of episodes and for single episodes. ElevenLabs voices have a free preview.
- Audio: models that take no instructions get abbreviations written out by a table in *How to read abbreviations*; the scripts stay as they are.
- Models: Eleven v4 and v4 Turbo added, ElevenLabs prices updated.
- Generating stops at once when the key is rejected or the credit is used up, and says what to do, instead of repeating the same error for every episode.
- Check of the recordings: one or two missing words at the end of a line are found too, for example a greeting. Recordings checked earlier are compared again by themselves, for free.

## 0.1.15 – 2026-12-22

- Audio: *Do everything* has a checkbox *Repair until no words are missing*. A line in which the voice leaves words out again, also one found on the way, is recorded once more; if that does not help, the missing words are recorded separately and joined to it. It always ends: a line gets at most three recordings, then it stays red, and the highest possible price is shown before the start. In the CLI it is `podcastz build --complete --repair`.
- Audio: *Do everything* is shown also when only one kind of work is left.

## 0.1.14 – 2026-12-22

- Audio: the steps the audio still needs (missing lines, faulty lines, check of the recordings) are together below the table of episodes, each with its explanation, and *Do everything* is right under them, with the progress and *Cancel*.

## 0.1.13 – 2026-12-22

- Audio: *Do everything* does all that the audio still needs in one go: generates lines with missing words again, generates missing and changed lines, checks the recordings and assembles the episodes. The button shows the total price and asks before it starts; it never spends more than that. In the CLI it is `podcastz build --complete`.
- Audio: the progress and *Cancel* are now above the table of episodes.

## 0.1.12 – 2026-12-22

- Check of the recordings: a sentence that appears in several episodes is now checked in each of them. Until now such lines stayed among those waiting for the check.
- Check of the recordings: a designation such as M134, spoken correctly but transcribed with digits, is no longer reported as missing words.
- Updates: new versions no longer wait for the macOS installers, which follow when they are ready. Until then *Check now* on a Mac says that the installer is not ready yet.

## 0.1.11 – 2026-12-22

- Audio: *Check recordings* finds lines in which the voice left out words, usually the last sentence. It transcribes the recordings on your computer and compares them with the script; it is free and nothing is sent anywhere. It needs a full build of ffmpeg 8 or newer and downloads a speech recognition model once (574 MB). Newly generated lines are then checked automatically.
- Script and player: faulty lines are marked red with the missing words, and *Generate again* makes a new recording of a single line; you pay only for that line. The Audio tab can do it for all faulty lines at once.
- Clicking a line or a chapter starts exactly there. Until now playback could start up to a few seconds off, because the MP3 files had a variable bitrate. Episodes made earlier show *assemble again (free)*: do it once to fix them.
- The list of episodes updates while audio is being generated: the current episode shows its progress and finished ones become current at once.

## 0.1.10 – 2026-12-22

- A podcast has three tabs: *Sources*, *Script and player* and *Audio*. Each shows the state of its page by color and symbol: sources waiting for approval, errors or changes in the scripts, episodes without current audio, or a green tick when nothing is needed.
- The list of style hints from the script check is gone from the app; only errors that block the audio are shown, with links to the scripts.

## 0.1.9 – 2026-12-22

- The menu and the tabs of a podcast stay visible at the top while the content scrolls, and the tabs are easier to see.
- Script and player: the list of episodes scrolls on its own and the open episode is always at its top; choosing an episode starts its text from the beginning.
- The message about changed scripts is two lines: what changed and what to do next (fix errors, generate audio with the price, or nothing). *Details* lists the episodes with links to their scripts. Renumbered episodes are recognised, and notes next to the scripts no longer trigger the message.

## 0.1.8 – 2026-12-22

- Audio: the episode names in the table are links; a click opens the script of that episode.

## 0.1.7 – 2026-12-21

- Audio: the button says what generating costs: *Generate missing lines – $X* when lines are missing or changed, *Assemble audio – free* when every line is already generated; a note below it explains that only the missing or changed lines are paid and the rest comes from the cache for free.
- Release notes show *italics* and **bold** properly.

## 0.1.6 – 2026-12-21

- Audio: the table says for every episode whether its audio is current, which lines must be generated again (how many, how many characters, the price), whether the MP3 only needs assembling again (free) or has not been made yet; a summary above it says how many episodes are current and what is left to pay.
- The price and the audio table no longer disappear when `ffprobe` cannot be run: the audio length comes from the episode's timing manifest.
- ffmpeg and ffprobe are found even when the app was started with an outdated PATH (for example right after an update): the app reads the current user and system PATH.
- Check for updates (Help, Settings) offers *Update now* right next to the result when a newer version exists.
- Sources: a source whose origin is a file or folder in the podcast's project (for example `docs/…` in another project's repository) can be read in the app, opened in its program, shown in its folder or opened in markdownz.

## 0.1.5 – 2026-12-21

- The app notices when a script changes (for example when the AI session edits it): a clear notice on the podcast page lists the changed, new and removed episodes, and says when the audio is older than the script. Check, price and player reload by themselves; no need to reopen the podcast. The podcast's tab shows a dot, and the taskbar icon flashes when the window is in the background.
- Script and player: new and reworded replicas are highlighted until you confirm the notice; episodes whose audio is older than the script are marked.
- Sources: read the podcast's sources inside the app (Markdown and text), follow links between them, open the web page in the browser, downloaded documents (PDF, Word, ...) in their default program and Markdown in markdownz if it is installed. Other files in `sources/` are listed too.
- CLI: `podcastz source read`, `podcastz source add --original` for a downloaded document kept in `sources/originals/`; `source list --json` lists the files in `sources/`.
- Claude Code plugin 0.3.2: the research skill keeps downloaded documents in the project and registers them with `--original`.

## 0.1.4 – 2026-12-01

- History: the workspaces and podcast folders you used recently (also those opened by another project's AI session with `podcastz open`) are listed under the workspace field; one click opens them again, × removes one.
- Recent menu next to the tabs: the last podcasts you opened, marked as your own or with the name of the project they belong to.
- Tooltips on podcasts, history entries and the menu say what the podcast is and which project it belongs to (the project's name and the first paragraph of its README).
- A podcast of another project shows "Belongs to <project>" in the header instead of the AI session buttons.
- CLI: `podcastz info` and `workspace status` report the repository a podcast belongs to.
- Choose the voice model and voices in the app (Audio section): models grouped by provider with the price per audio hour in the podcast's language, the default marked ★, a note when the provider's key is missing; a voice per speaker from the provider's list (ElevenLabs voices listed live from your account) or any voice ID. The price updates after saving. CLI: `podcastz models`, `podcastz configure --model … --voice SPEAKER=VOICE`.

## 0.1.3 – 2026-11-27

- Add podcast: create a new podcast in your podcast projects folder from the app (name, language, speakers), without the AI session.
- The Workspace page shows where your podcast projects live, with buttons to open that folder and each podcast's folder.
- Podcast folders elsewhere: open a podcast that belongs to another project (for example an app's repository); podcastz works on it in place and keeps nothing about it. `podcastz open <folder>` opens a podcast in the app from a terminal or another AI session.
- Help, *Podcasts in another project*: instructions for another project's AI session (create the folder, script format, price, audio) with a Copy button; the same text with `podcastz handoff`.
- Each episode's `audio/NN-slug.json` now records how the audio was made: date, podcastz version, TTS provider, model, voices, characters, price, and fingerprints of the script and the speech segments.
- New podcasts and workspaces get a `.gitignore` that keeps generated audio and caches out of git.
- CLI: `podcastz new --speakers`, `podcastz info`, `podcastz open`, `podcastz handoff`.

## 0.1.2 – 2026-11-27

First release with installers (0.1.1 was published without them by a release workflow error).

- Script and player: read each episode by chapter and listen to it; jump to a chapter or click a replica to play from there, the spoken replica is highlighted, speed 0.8× to 2×, space to play or pause, the position is remembered. New CLI command `podcastz episodes`.
- Desktop app: open a workspace with your podcasts, see each podcast's stage, approve or reject sources, leave requests for your AI session, start or show that session, check scripts, see the price and generate, sample and publish audio.
- Settings: text-to-speech keys stored in the operating system's credential store (shared with the CLI, never shown), automatic update checks that you can switch off.
- Help: setup check (CLI, ffmpeg, keys, workspace, AI session), how preparation and audio fit together, release notes, check for updates.
- CLI: workspaces, source curation (`podcastz source`), keys (`podcastz key`), requests from the app, JSON output for the app.
- Claude Code plugin 0.3.0: `setup` skill, hooks that tell the app whether the AI session is running and pass on your requests.
- Installers for Windows (`.msi` and `-setup.exe`, for all users), macOS and Linux, with the `podcastz` CLI bundled for the app.

## 0.1.1 – 2026-11-27

- Published without installers by a release workflow error; use 0.1.2.

## 0.1.0 – 2026-11-12

- Not published.
