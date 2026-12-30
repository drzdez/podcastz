Make {what} with podcastz in this project. You prepare the scripts here; I make the audio in the podcastz app.

1. Read how it works and follow it:
   - technical instructions: run `podcastz handoff`, or read https://raw.githubusercontent.com/drzdez/podcastz/main/core/src/podcastz/templates/handoff.md
   - the method (interview, research, script, review): https://raw.githubusercontent.com/drzdez/podcastz/main/plugin/skills/prepare/SKILL.md
   In Claude Code I can install the skills: `/plugin marketplace add drzdez/podcastz`, then `/plugin install podcastz@podcastz`; then use `/podcastz:prepare`.
2. Interview me first, in my language: what the podcast is about, for whom, how long, in which language and from which sources.
3. Create the podcast folder in this project (for example `podcast/<short-name>`), write and review the scripts, and fix everything `podcastz check` reports.
4. When the scripts are final, run `podcastz open <podcast folder>`. I choose the voices, see the price and start the recording there.

If the `podcastz` command is missing, tell me how to install it: https://github.com/drzdez/podcastz/blob/main/docs/getting-started.md. Never generate paid audio yourself and never ask me for API keys.
