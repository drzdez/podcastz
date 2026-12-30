---
name: script
description: Write two-voice dialogue podcast scripts in the podcastz format (NN-slug.md, one "SPEAKER: text" line per replica) from a project's plan and sources, ready for text-to-speech. Use when writing or rewriting podcast episodes, or as step 3 of /podcastz:prepare.
---

# Write the scripts

Input: `BRIEF.md`, `notes/index.md`, `work/plan.md`, `sources/` (start with `sources/index.md`), speakers from `podcast.json`. Drafts go to `work/` (for example `work/round-1-drafting/draft-01.md`), finals to `text/NN-slug.md`.

## Format (parsed by the TTS pipeline, enforced by `podcastz check`)

```
# Episode 01 – Title
Part 1 of 3 | Estimated length: ~10 min

## Optional chapter title
MODERATOR: One replica per line.
GUEST: Another replica.
```

- After the two header lines only `SPEAKER: text` lines, optionally split by `## Chapter title` lines (not spoken; their start times go to `audio/NN-slug.json`).
- No lists, tables, notes, markdown emphasis, URLs or brackets. HTML comments `<!-- ... -->` are ignored by the pipeline; use them only if the project asks for them.
- Speaker labels exactly as in `podcast.json` `speakers`.

## Structure of an episode

The default for a learning podcast, which people play in a row, repeat and search in. If `BRIEF.md` asks for another form (an interview, a news show), follow the brief. Older projects have an `AGENTS.md` that asks to connect each opening to the previous episode; this structure replaces that sentence.

1. **Opening, one replica of the moderator:** the episode number and title, then in one to three sentences what the listener will learn and, if useful, why it matters.
2. **The guest's first reply goes straight to the topic:** a common mistake, a surprise, or a short overview of the chapters.
3. **Content chapters**, usually 4 to 12, one question or concept each.
4. **Summary chapter:** two to five replicas shared by both voices; only rules, numbers and traps already explained, nothing new.
5. **Closing, the last replica, by the moderator:** the number and title again. Nothing after it.

Leave out greetings, the name of the show, introducing the guest, motivational talk, thanks, goodbyes and "next time": in a series they repeat every few minutes and delay the content. The number is spoken at both ends so that a listener in a car or with a locked phone knows what starts and what has just ended. A podcast with a single episode says only the title.

```
# Episode 08 – How a name becomes an address
Part 8 of 12 | Estimated length: ~10 min

## Introduction
MODERATOR: Episode eight: How a name becomes an address. You will learn who answers when you type a name, and why the answer is sometimes old.
GUEST: Most people think one big server knows all the names. There is no such server.

## Who is asked first
...

## Summary
MODERATOR: Let us sum up. <key rules>
GUEST: <numbers and traps>
MODERATOR: That was episode eight: How a name becomes an address.
```

Everything spoken, and the chapter titles, are in the podcast's language.

Inside a chapter:
- The moderator asks what a beginner would ask and repeats the point in plain words; the guest explains. The roles do not swap.
- Order: plain explanation, everyday example, exact rule or number, typical trap. Quote exact wording only where it matters (a law, a test).
- A general principle belongs in the chapter about that topic, not where it first came up; elsewhere mention it in one sentence.

Numbering: the number is the play order and is the same in the file name, the header and the spoken text. Settle the order before the audio is made: renumbering means paying again for the first and last replica and for every "as we said in episode three".

## Writing for the ear

- Cast: one moderator who asks on behalf of the listener and summarises; a guest whose role (for example lawyer, data specialist) comes from the plan, one role and voice per subject area. The role shows in what the guest says, it is not announced; never an invented name. Use the right grammatical gender for each speaker in languages that need it.
- A conversation, not a lecture: replicas mostly one to five sentences, explanations may be longer; no monologue over about 150 words.
- Everyday examples for every abstract point. Explain every term the listener may not know the first time it appears; terms used in the whole series belong at the start of the first episode that needs them.
- Text-to-speech reads what is written: expand abbreviations on first use; write numbers, versions, codes and standard numbers the way they are spoken; avoid symbols (arrows, slashes, section signs). If an abbreviation is read as a word or letter by letter, add it to `tts.instructions` in `podcast.json` (OpenAI) instead of misspelling it.
- Length: plan about 650 to 800 characters of replicas per minute; check with `podcastz estimate <project>` once files exist.

## Facts

Every factual claim comes from the **approved** sources (`podcastz source list <project> --status approved`). Look the topic up in `sources/index.md` and read the lines it points to; the summary there is a guide, not a source. Keep a map `work/sources-map.md`: claim → source file and section. Hedge uncertain claims, drop unsupported ones, and list anything taken from outside the sources separately.

Update the state: `podcastz state . script -m "drafts of <n> episodes"`.
