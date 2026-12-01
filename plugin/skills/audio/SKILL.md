---
name: audio
description: Turn finished podcastz scripts into audio with the podcastz CLI - check, estimate the cost, generate a voice sample, build all episodes after the user approves the price, and publish the MP3s. Use when the user wants to voice, generate, rebuild or publish podcast audio, or after /podcastz:prepare reports ready.
---

# Audio

Audio costs money. **Paid audio is made only in the podcastz desktop app, by the user**: you prepare everything, then open the podcast with `podcastz open <project>`; the user chooses the model and voices, sees the price and starts *Sample* or *Generate audio* there. Never run `podcastz build` or `podcastz sample` for a paid text-to-speech model yourself. Only a free model, if one is configured, may be run without the app, with its defaults, as a clearly labelled draft.

## Steps

1. `podcastz check <project>`: errors must be fixed first (state should be `ready`). Make sure nobody is still editing the scripts.
2. Voices and model in `podcast.json` (`tts.model`, `voices`, per-episode `episodes.NN.<SPEAKER>`):
   - OpenAI `gpt-4o-mini-tts`: cheap (about $0.90 per audio hour), voices are language-independent (`podcastz voices --provider openai`), accepts `tts.instructions` and `tts.speaker_instructions` for style and pronunciation (which abbreviations are read as words and which letter by letter).
   - ElevenLabs `eleven_multilingual_v2`: higher quality, strongest for Czech (about $4.60 per audio hour); `podcastz voices --provider elevenlabs --language <code>`; library voices must be added to the account first.
   - Keys: `podcastz key status` shows where each key comes from (never the value). They live in the OS credential store, entered in the app's Settings or by the user running `podcastz key set <provider>` in their own terminal (it prompts; never ask the user to paste a key into the conversation). Environment variables are only for CI, development and tests; if set, the order is `PODCASTZ_<PROVIDER>_API_KEY` (explicit override), then the stored key, then the provider's own variable (`OPENAI_API_KEY`, ...). `podcastz key test <provider>` verifies a key without spending money.
3. `podcastz estimate <project>`: characters, estimated minutes, full cost and the cost of what is not cached yet. Show it to the user.
4. `podcastz open <project>` and tell the user the podcast is ready in the app: there they choose model and voices (Audio section), try *Sample* for a new voice or language, and *Generate audio*. Lines already generated come from the cache (`cache/tts`, keyed by text, voice, model and settings), so only new or changed lines cost money.
5. When the user reports the audio is done, check `podcastz episodes <project>` (audio present, timings match the script).
6. Next to each `audio/NN-slug.mp3` the build writes `audio/NN-slug.json` with replica and chapter start times.
7. `podcastz publish <project>` copies the MP3s and `text/README.md` to `publish_dir` from `podcast.json` (for example a folder synced to the phone).

## Changes later

Edit the line in `text/`, run `podcastz check`, then `podcastz build <project> -e NN` (only the changed lines are regenerated) and `podcastz publish`. `podcastz prune <project>` lists cache files no longer used; deleting them throws away paid audio, so ask first.

## Troubleshooting

HTTP 401: key rotated or missing permissions; 402: plan doesn't allow the voice (ElevenLabs free tier); 429: rate limit or exhausted credit. `ffmpeg` and `ffprobe` must be on PATH.
