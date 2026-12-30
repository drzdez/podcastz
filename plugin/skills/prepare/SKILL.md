---
name: prepare
description: Prepare a two-voice learning podcast end to end in a podcastz project folder - interview the user, research with sources, write and review the scripts, check them for text-to-speech. Use when the user wants to make, prepare or continue a podcast, runs /podcastz:prepare, or opens a session in a folder with podcast.json.
---

# Prepare a podcast

You guide the user from an idea to reviewed, TTS-ready scripts. The user wants to **learn** by listening. Talk in the user's language; files you write for the project follow the project's language (scripts in the audio language).

## 0. Find or create the project

- Usually you run in the **folder of one podcast** (it contains `podcast.json`): this session belongs to that podcast. Work only on it; for another podcast the user opens its own session (the app: open the podcast, *Start*).
- A name given with the command (`/podcastz:prepare <name>`) is a project in the workspace, usually just created in the app from its name only: the title is set, everything else comes from the interview.
- Or you run in a **workspace** (a folder with `podcastz.workspace.json` holding many podcasts, one subfolder each). `podcastz workspace status` lists the projects, their stage and pending requests. A project folder contains `podcast.json`; if the user names another folder, work there by path.
- No project yet: agree on a name (lowercase kebab-case) and run `podcastz new <slug>` in the workspace (add `--language <code>` if already known). This creates `podcast.json`, `state.json`, `BRIEF.md`, `AGENTS.md` and the folders.
- No workspace yet and the user wants the app to see their podcasts: `podcastz workspace init <dir>` (it also enables this plugin there; `podcastz new` does so in the podcast's folder).
- If `podcastz` is not on PATH, or there is no workspace yet, run the `setup` skill first.
- Read `state.json` and continue from its stage instead of starting over. Read `AGENTS.md` if present; the project may add its own rules (for example HTML comments the project's own pipeline reads - leave them intact).

## Notes: what the next session must know

A later session in this folder does not remember this conversation, and Claude's own memory is off in podcasts. Whatever has to last goes into the podcast's files, which are kept with it (in git, on another computer, for another AI tool):

- `podcastz note add . --kind decision --title "<short>" --text "<what and why>"`, one thing per note; kinds `decision`, `preference` (how the user wants it), `pronunciation`, `question` (open), `lesson`. A changed or answered note: edit its file in `notes/`, delete one that no longer holds, then `podcastz note index .`.
- Write a note when the user decides or corrects something, and before every stage change go through the conversation for what is missing. What `BRIEF.md`, the plan, the sources or the scripts already say does not belong into notes; neither do passwords or keys.
- The index of the notes comes into your context at the start of a session (otherwise read `notes/index.md`).

Record progress at every stage change: `podcastz state . <stage> -m "<short message>"` (stages `interview`, `research`, `script`, `review`, `ready`).

## 1. Interview

Ask a few questions at a time until you can write `BRIEF.md`: topic and what the user wants to understand afterwards, prior knowledge, audience, total length (one episode 8 to 15 minutes; more makes a series), level of detail (concepts and how they fit together vs. hands-on detail), audio language, sources (the user's files or links, the web, both) and what to avoid. Set `title` and `language` in `podcast.json`, and a description for lists: `podcastz look . --description "<one or two sentences: what the listener learns>"` in the podcast's language. An icon and a picture are suggested by the title; if they do not fit, choose others (`podcastz look --themes`, `--icon`, `--cover`). Show a price with `podcastz quote --language <code> --hours <h>` and confirm the brief before research.

## 2. Research

Use the `research` skill: sources with provenance in `sources/`, conflicts noted, a plan in `work/plan.md`. Show the plan (episodes, their order and what each explains) and get the user's OK; the episode number is spoken in the audio, so changing the order later costs money.

## 3. Script

Use the `script` skill. Prefer a separate writer agent if you can run subagents; give it the brief, the plan and the sources folder.

## 4. Review

Use the `review` skill with a separate reviewer agent that did not write the text. Apply the findings, rerun the review for substantial changes. The user may change the brief at any time (length, level of detail); then adjust plan and scripts rather than starting over.

## 5. Ready

Run `podcastz check <project>` and fix all errors; fix warnings where reasonable. Make sure the writer is done editing before you declare the scripts final. Then `podcastz state . ready -m "<n> episodes, ~<minutes> min"` and tell the user the scripts are ready for audio (the `audio` skill, or the podcastz app).

## Working with the podcastz app

The app shows the workspace live (projects, stages, sources, scripts, the session state) and is where the user approves sources and pays for audio. It never talks to the model; you and the app share the files.
- The plugin hooks report this session to the app and, at session start and with each user message, add **requests the user left in the app** for this podcast to your context (for example "find a source on X for project Y"). Handle them like user requests, then run `podcastz request done <id> -m "<what you did>"`.
- Tell the app about progress that is not a file change with `podcastz app notify "<message>" --project <slug>` (harmless when the app is closed).
- Sources the user rejected in the app are not used; sources they added appear in `sources/index.json` with `added_by: user`.

## Rules

- Facts only from `sources/`. Hedge uncertain ones ("according to the materials"), drop unsupported ones.
- Never spend money on audio inside this skill.
- Never copy material from outside the project into other places (other repositories, messages, memory); work on the project folder by path.
