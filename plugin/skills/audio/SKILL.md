---
name: audio
description: Turn finished podcastz scripts into audio with the podcastz CLI - check, estimate the cost, generate a voice sample, build all episodes after the user approves the price, and publish the MP3s. Use when the user wants to voice, generate, rebuild or publish podcast audio, or after /podcastz:prepare reports ready.
---

# Audio

Audio costs money. **Paid audio is made only in the podcastz desktop app, by the user**: you prepare everything, then open the podcast with `podcastz open <project>`; the user chooses the model and voices, sees the price and starts *Sample* or *Generate audio* there. Never run `podcastz build`, `podcastz sample` or `podcastz redo` for a paid text-to-speech model yourself. Only a free model, if one is configured, may be run without the app, with its defaults, as a clearly labelled draft.

## Steps

1. `podcastz check <project>`: errors must be fixed first (state should be `ready`). Make sure nobody is still editing the scripts.
2. Voices and model in `podcast.json` (`tts.model`, `voices`, per-episode `episodes.NN.<SPEAKER>`):
   - OpenAI `gpt-4o-mini-tts` (OpenAI switches it off on 2027-01-06; lines changed later cannot be generated with it): cheap (about $0.90 per audio hour), voices are language-independent (`podcastz voices --provider openai`), accepts `tts.instructions` and `tts.speaker_instructions` for style and pronunciation (which abbreviations are read as words and which letter by letter).
   - ElevenLabs `eleven_v4`: best quality (about $3.70 per audio hour of Czech), also `eleven_multilingual_v2`, the steady previous generation. They take no instructions: put abbreviations into `pronunciation` in `podcast.json` (`{"DNS": "dé en es"}`), it changes only the text sent to the voice; `podcastz voices --provider elevenlabs --language <code>`; library voices must be added to the account first.
   - The user's own ratings (stars), notes and what a voice sounds like are in `podcastz voices` (best rated first): suggest those, and match the grammatical gender of the script to the voice.
   - Keys: `podcastz key status` shows where each key comes from (never the value). They live in the OS credential store, entered in the app's Settings or by the user running `podcastz key set <provider>` in their own terminal (it prompts; never ask the user to paste a key into the conversation). Environment variables are only for CI, development and tests; if set, the order is `PODCASTZ_<PROVIDER>_API_KEY` (explicit override), then the stored key, then the provider's own variable (`OPENAI_API_KEY`, ...). `podcastz key test <provider>` verifies a key without spending money.
3. `podcastz estimate <project>`: characters, estimated minutes, full cost and the cost of what is not cached yet. Show it to the user.
4. `podcastz open <project>` and tell the user the podcast is ready in the app: there they choose model and voices (Audio section), try *Sample* for a new voice or language, and *Generate audio*. Lines already generated come from the cache (`cache/tts`, keyed by text, voice, model and settings), so only new or changed lines cost money.
5. When the user reports the audio is done, check `podcastz episodes <project>` (audio present, timings match the script).
6. Next to each `audio/NN-slug.mp3` the build writes `audio/NN-slug.json` with replica and chapter start times.
7. Text-to-speech models sometimes leave out a sentence, mostly the last one of a line. `podcastz verify <project>` finds such lines: it transcribes the recordings locally (free, nothing is sent; ffmpeg 8 or newer; the first run downloads a 574 MB model, so ask the user first) and prints the line numbers and the missing words. The user generates those lines again in the app (*Do everything*, which also generates missing lines and assembles the episodes, *Generate faulty lines again*, or *Generate again* next to a line in *Script and player*); that costs money, only for those lines.
8. `podcastz publish <project>` copies the MP3s and `text/README.md` to `publish_dir` from `podcast.json` (for example a folder synced to the phone).

## Changes later

Edit the line in `text/`, run `podcastz check`, then `podcastz build <project> -e NN` (only the changed lines are regenerated) and `podcastz publish`. `podcastz prune <project>` lists cache files no longer used; deleting them throws away paid audio, so ask first.

## Troubleshooting

HTTP 401: key rotated or missing permissions; 402: plan doesn't allow the voice (ElevenLabs free tier); 429: rate limit or exhausted credit. `ffmpeg` and `ffprobe` must be on PATH.
