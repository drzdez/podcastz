# How the data flows

The AI session and the podcastz machinery never talk to each other directly. Each podcast has its own AI session, which runs in the folder of that podcast, so topics and sources of different podcasts do not mix. The session and podcastz share **files**: the session prepares the content, the CLI and the app turn it into audio. Everything a podcast is made of stays in its own project folder, so you can see what it was made from and delete it completely.

```
<workspace>/
  podcastz.workspace.json        marks the workspace
  .claude/settings.json          enables the podcastz plugin for a session started here
  .podcastz/                     runtime only (not committed)
    app.json                     the app is open
    events.jsonl                 change notices for the app
    requests/<id>.json           your requests from the app to the sessions
  how-dns-works/                 one podcast
    podcast.json                 title, language, speakers, voices, TTS model
    BRIEF.md                     what you want, written after the interview
    state.json                   stage: interview → research → script → review → ready
    AGENTS.md                    the method, for any AI tool
    .claude/settings.json        enables the podcastz plugin for this podcast's session
    .podcastz/session.json       is its AI session running, busy or idle (plugin hooks; not committed)
    sources/                     material, one file per source
    sources/index.json           the source list: proposed / approved / rejected
    sources/index.md             summary and sections of every source with line numbers (generated)
    notes/                       decisions, preferences, pronunciation, open questions; index.md is generated
    work/                        plan, drafts, reviews
    text/NN-slug.md              final scripts
    audio/NN-slug.mp3            episodes
    audio/NN-slug.json           start times of replicas and chapters
    cache/                       generated speech segments (paid for: keep them)
```

## Who writes what

| File | AI session | You (app or session) | CLI / app |
|---|---|---|---|
| `BRIEF.md`, `podcast.json` title and language | writes after the interview | answers, corrects | reads |
| `sources/*`, `sources/index.json` | proposes sources | approves, rejects, adds | lists |
| `notes/*` | writes what the next session must know | reads, corrects | generates the index |
| `work/*`, `text/*` | writes and reviews | reads, asks for changes | checks |
| `state.json` | updates the stage | – | shows it |
| `.podcastz/requests/` | handles, marks done | leaves requests | stores |
| `audio/*`, `cache/*` | – | approves the price | generates |

## The steps

1. **Interview** (`interview`): the session asks what you want to understand, for whom, how long, how detailed, in which language, from which sources. Result: `BRIEF.md`. The app shows a price per hour as soon as language and length are known.
2. **Research** (`research`): sources go to `sources/` with their origin, and each is registered in `sources/index.json` as *proposed*. You approve or reject them in the app (or tell the session). Only approved sources count.
3. **Script** (`script`): the episodes are written in `text/` from approved sources only, one line per replica (`MODERATOR: …`, `GUEST: …`), with optional `## Chapter` lines.
4. **Review** (`review`): a separate reviewer checks every claim against the sources, the clarity and the text-to-speech form; the writer fixes the findings.
5. **Ready** (`ready`): `podcastz check` must pass. The session sets the stage and tells you.
6. **Audio** (after `ready`): the app or the CLI estimates the cost (`podcastz estimate`), you confirm, `podcastz build` generates only what is not cached yet, normalises and mixes each episode, and writes `audio/NN-slug.json` with timings. `podcastz publish` copies the MP3 files to a folder you sync to your phone.

## Talking to the session from the app

- *Start* or *Continue* in an open podcast opens its AI session in a new PowerShell window, in the folder of the podcast; *Show* brings that window to the front. On macOS and Linux start the session in that folder yourself.
- *Leave request* (for example "find a primary source on DNSSEC") writes `.podcastz/requests/<id>.json`. With your next message in the session of that podcast, or when you start it, the plugin puts the request into its context; the session handles it and marks it done. Nothing is typed into your terminal for you.
- Approving or rejecting a source in the app changes `sources/index.json`; the session sees it the next time it reads the list.

## What the session remembers

A new AI session does not know what you agreed on in an earlier one. The podcast therefore keeps its own memory in `notes/`: one short file per decision, preference, pronunciation or open question, with a generated index that the plugin gives to each new session. The notes are plain files in the podcast's folder, so they are saved to git with it and any AI tool can read them. Claude Code's own memory is switched off in podcast folders (`autoMemoryEnabled` in `.claude/settings.json`): it lies outside the podcast and is shared by all folders of one repository. Conversations themselves stay on your computer.

`sources/index.md` does the same for material: a summary, topics and the sections of every source with line numbers. The session looks a topic up there and reads only the part it needs instead of whole documents. When the text of a source changes, its summary is marked as outdated.

## Changing a finished podcast

**A recording with missing words.** Text-to-speech models sometimes leave out a sentence. *Check recordings* in the Audio tab (`podcastz verify`) transcribes the generated lines on your computer with ffmpeg and a speech recognition model (downloaded once, 574 MB), compares them with the script and marks the faulty lines; it is free and nothing is sent anywhere. *Generate again* makes a new recording of just that line (`podcastz redo`), which costs only that line. *Do everything* in the Audio tab (`podcastz build --complete`) does all that the audio still needs in one go: faulty lines again, missing and changed lines, the check and assembling. With *Repair until no words are missing* (`--repair`) a line that still misses words, also one found on the way, is recorded once more, and if that does not help, the missing words are recorded separately and joined to it. It always ends: a line gets at most three recordings and the highest possible price is shown before it starts.

Edit a line in `text/` (or ask the session), run `podcastz check`, then *Generate audio* again: only the changed lines are generated (the cache is keyed by text, voice, model and settings), then *Publish*.

## Keeping and versioning

Keep texts and sources in a Git repository and let podcastz copy the recordings to a backed-up folder or S3 storage; or keep everything in one synchronised folder such as OneDrive. With Git, a podcast of yours has *Push…* (`storage push`: commit of that podcast's files and a push) and *Save a version…* (`storage version`: the same with a tag `<podcast>/v1`); you see the list of files first, and nothing is saved without your click. A podcast that belongs to another project is saved by that project; the app only says where it is.

After `build`, `redo` and `mix`, the episodes and the paid segments (`cache/tts/`) of your own podcasts are copied to `<place>/<podcast>/` with a `manifest.json` of their fingerprints, and `recordings.json` in the podcast says where they are (`podcastz recordings status|backup|restore`). The place is a setting on your computer; S3 keys are in the credential store. Nothing is deleted there, and a recording changed on another computer is not overwritten without your decision. See [Keep your podcasts safe](getting-started.md#keep-your-podcasts-safe).

## Where things are not stored

- podcastz copies podcast data outside the project folder only where you tell it to: *Publish*, a push to your Git repository, and the copy of recordings in the place you chose.
- API keys live only in your operating system's credential store (or environment variables), never in project files, logs or messages.
- The app never talks to an AI model; preparation always runs in your own AI session.
