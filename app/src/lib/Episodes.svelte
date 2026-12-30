<script lang="ts">
  // Read an episode's script by chapter and listen to it: the player jumps to chapters and replicas
  // and highlights the replica being spoken, using the timing manifest the build writes next to the MP3.
  import { untrack } from 'svelte';
  import { cli, audioUrl, type EpisodeView, type EpisodeLine } from './api';

  interface Props {
    workspace: string; slug: string; reloadKey?: number; /** Episode to show first. */ open?: { episode: string } | null;
    /** Replicas (by index) that are new or reworded since the script was last confirmed, per episode. */
    changedLines?: Record<string, number[]>;
    /** Generate one line again (paid); disabled while an audio task runs. */
    onRedo?: (episode: string, line: EpisodeLine) => void; busy?: boolean;
  }
  let { workspace, slug, reloadKey = 0, open = null, changedLines = {}, onRedo, busy = false }: Props = $props();

  let episodes = $state<EpisodeView[]>([]);
  let selected = $state<string | null>(null);
  let error = $state('');
  let src = $state('');
  let audio = $state<HTMLAudioElement | null>(null);
  let layout = $state<HTMLElement | null>(null);
  let list = $state<HTMLElement | null>(null);
  let time = $state(0);
  let duration = $state(0);
  let paused = $state(true);
  let rate = $state(1);
  let follow = $state(true);

  const ep = $derived(episodes.find((e) => e.episode === selected) ?? null);
  const timed = $derived(!!ep?.audio?.timed);
  const current = $derived(timed && ep ? ep.lines.find((l) => l.start !== undefined && time >= l.start && time < (l.end ?? Infinity)) ?? null : null);
  const currentChapter = $derived(ep && timed ? [...ep.chapters].reverse().find((c) => c.start !== undefined && time >= c.start) ?? null : null);
  /** Lines grouped under their chapter (a group without a title for lines before the first chapter). */
  const groups = $derived.by(() => {
    if (!ep) return [];
    const out: { title: string | null; start?: number; lines: EpisodeLine[] }[] = [];
    const starts = new Map(ep.chapters.map((c) => [c.first_line, c]));
    for (const l of ep.lines) {
      const c = starts.get(l.index);
      if (c || !out.length) out.push({ title: c?.title ?? null, start: c?.start, lines: [] });
      out[out.length - 1].lines.push(l);
    }
    return out;
  });

  const POS_KEY = 'podcastz.positions';
  function savedPositions(): Record<string, number> {
    try { return JSON.parse(localStorage.getItem(POS_KEY) ?? '{}'); } catch { return {}; }
  }
  function savePosition() {
    if (!ep?.audio || !audio) return;
    try {
      const all = savedPositions();
      all[ep.audio.file] = audio.currentTime;
      localStorage.setItem(POS_KEY, JSON.stringify(all));
    } catch { /* storage unavailable: no resume */ }
  }

  async function load() {
    try {
      episodes = (await cli<{ episodes: EpisodeView[] }>(['episodes', slug], workspace)).episodes;
      error = '';
      if (episodes.some((e) => e.episode === selected)) await refreshAudio();
      else await select((episodes.find((e) => e.episode === open?.episode) ?? episodes[0])?.episode ?? null);
    } catch (e) { error = String((e as Error).message ?? e); }
  }

  /** The MP3 was made again: load the new one at the same place (the version keeps the old one out of the cache). */
  let loaded = '';
  const versionOf = (a: EpisodeView['audio'] | undefined) => (a ? `${a.file}?v=${a.version}` : '');
  async function refreshAudio() {
    const a = episodes.find((e) => e.episode === selected)?.audio;
    if (versionOf(a) !== loaded) await setSource(a);
  }
  async function setSource(a: EpisodeView['audio'] | undefined) {
    savePosition();
    loaded = versionOf(a);
    src = '';
    if (!a) return;
    try { src = `${await audioUrl(a.file, slug)}?v=${a.version}`; } catch (e) { error = String(e); }
  }

  async function select(name: string | null) {
    savePosition();
    selected = name;
    const a = episodes.find((e) => e.episode === name)?.audio;
    src = ''; time = 0; duration = 0;
    loaded = versionOf(a);
    if (a) {
      try { src = `${await audioUrl(a.file, slug)}?v=${a.version}`; } catch (e) { error = String(e); }
    }
  }

  /** Height of the app's fixed top bar. */
  const topOffset = () => parseFloat(getComputedStyle(layout!).scrollMarginTop) || 0;
  /** Pick an episode from the list: its text starts from the top. */
  async function pick(name: string) {
    await select(name);
    if (layout && layout.getBoundingClientRect().top < topOffset()) layout.scrollIntoView();
  }

  const faultyIn = (e: EpisodeView) => e.lines.filter((l) => l.missing).length;

  function onLoaded() {
    if (!audio || !ep?.audio) return;
    duration = audio.duration;
    audio.playbackRate = rate;
    const pos = savedPositions()[ep.audio.file];
    if (pos && pos < audio.duration - 5) audio.currentTime = Math.max(0, pos - 1);
  }

  function seek(t: number | undefined, play = true) {
    if (!audio || t === undefined) return;
    audio.currentTime = Math.max(0, Math.min(t, audio.duration || t));
    if (play) audio.play();
  }
  /** Headphones and amplifiers that fell asleep swallow the first words, so a longer pause goes on a second earlier. */
  let stopped: number | null = null; // when; null after a jump elsewhere
  function toggle() {
    if (!audio) return;
    if (!audio.paused) { audio.pause(); return; }
    if (stopped && Date.now() - stopped >= 3000 && !audio.ended) {
      audio.currentTime = Math.max(0, audio.currentTime - 1);
    }
    audio.play();
  }
  const skip = (s: number) => audio && seek(audio.currentTime + s, !audio.paused);
  function setRate(r: number) { rate = r; if (audio) audio.playbackRate = r; }

  function fmt(s: number | undefined) {
    if (s === undefined || !isFinite(s)) return '–:––';
    const m = Math.floor(s / 60), sec = Math.floor(s % 60);
    return `${m}:${sec.toString().padStart(2, '0')}`;
  }

  function onKey(e: KeyboardEvent) {
    const t = e.target as HTMLElement;
    if (!src || ['INPUT', 'TEXTAREA', 'SELECT', 'BUTTON'].includes(t.tagName)) return;
    if (e.key === ' ') { e.preventDefault(); toggle(); }
    else if (e.key === 'ArrowLeft') skip(-10);
    else if (e.key === 'ArrowRight') skip(10);
  }

  // keep the spoken replica in view while playing
  $effect(() => {
    if (!follow || paused || !current) return;
    document.getElementById(`line-${current.index}`)?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  });

  // the episode list scrolls on its own; the open episode is always at its top
  $effect(() => {
    if (!list || !selected || !episodes.length) return;
    const item = list.querySelector<HTMLElement>('button.active');
    if (!item) return;
    // the item itself is sticky, so its place in the list comes from the item above it
    const above = item.previousElementSibling as HTMLElement | null;
    list.scrollTop = above ? above.offsetTop - (list.firstElementChild as HTMLElement).offsetTop + above.offsetHeight + 6 : 0;
  });

  // a link elsewhere on the page asks for an episode while this view is already open
  $effect(() => {
    const name = open?.episode;
    if (name) untrack(() => { if (name !== selected && episodes.some((e) => e.episode === name)) pick(name); });
  });

  $effect(() => { slug; workspace; reloadKey; load(); });
</script>

<svelte:window onkeydown={onKey} onbeforeunload={savePosition} />

{#if error}<p class="error">{error}</p>{/if}

<div class="layout" bind:this={layout}>
  <aside bind:this={list}>
    {#each episodes as e (e.episode)}
      <button class:active={e.episode === selected} aria-current={e.episode === selected} onclick={() => pick(e.episode)}>
        <strong>{e.title}</strong>
        {#if e.audio?.changed_since || (e.audio && !e.audio.timed)}<span class="warn">⚠ script newer than the audio</span>{/if}
        {#if changedLines[e.episode]?.length}<span class="new">{changedLines[e.episode].length} new or changed lines</span>{/if}
        {#if faultyIn(e)}<span class="bad">✕ {faultyIn(e)} {faultyIn(e) === 1 ? 'line' : 'lines'} with missing words</span>{/if}
        <small>{e.lines.length} lines · {e.chapters.length} chapters · {e.audio ? (e.audio.duration ? fmt(e.audio.duration) : 'audio') : 'no audio'}</small>
      </button>
    {:else}
      <p><small>No episodes yet.</small></p>
    {/each}
  </aside>

  {#if ep}
    <div class="main">
      <div class="player">
        {#if src}
          <audio bind:this={audio} {src} preload="metadata" onloadedmetadata={onLoaded}
            ontimeupdate={() => (time = audio?.currentTime ?? 0)} onseeking={() => (stopped = null)}
            onplay={() => (paused = false)}
            onpause={() => { paused = true; stopped = Date.now(); savePosition(); }}></audio>
          <div class="controls">
            <button onclick={() => skip(-15)} title="Back 15 s (←: 10 s)">−15</button>
            <button class="play" onclick={toggle} title="Play / pause (space)">{paused ? '▶' : '❚❚'}</button>
            <button onclick={() => skip(15)} title="Forward 15 s (→: 10 s)">+15</button>
            <input class="bar" type="range" min="0" max={duration || 0} step="0.5" value={time}
              oninput={(e) => seek(Number(e.currentTarget.value), !paused)} aria-label="Position" />
            <span class="time">{fmt(time)} / {fmt(duration)}</span>
            <select value={rate} onchange={(e) => setRate(Number(e.currentTarget.value))} aria-label="Speed">
              {#each [0.8, 1, 1.15, 1.25, 1.5, 1.75, 2] as r}<option value={r}>{r}×</option>{/each}
            </select>
          </div>
          {#if timed && ep.chapters.length}
            <div class="chapters">
              {#each ep.chapters as c}
                <button class:active={currentChapter === c} onclick={() => seek(c.start)}>{fmt(c.start)} {c.title}</button>
              {/each}
            </div>
          {/if}
          <div class="hints">
            {#if !timed}<div class="stale">⚠ The script changed after the audio was made: the audio plays the older version and cannot jump to lines. Generate the audio again when the script is final.</div>
            {:else if ep.audio?.changed_since}<div class="stale">⚠ The script file changed after the audio was made; text and audio may differ.</div>
            {:else}<small>Click a line to play from there. Space: play/pause, ←/→: 10 s.</small>{/if}
            {#if timed}<label><input type="checkbox" bind:checked={follow} /> follow the text</label>{/if}
          </div>
        {:else}
          <p><small>No audio for this episode yet. Generate it in the Audio section.</small></p>
        {/if}
      </div>

      <article>
        <h2>{ep.title}</h2>
        {#each groups as g}
          {#if g.title}
            <h3>{#if timed}<button class="link" onclick={() => seek(g.start)}>{g.title}</button> <small>{fmt(g.start)}</small>{:else}{g.title}{/if}</h3>
          {/if}
          {#each g.lines as l (l.index)}
            <p id={`line-${l.index}`} class="line" class:current={current?.index === l.index} class:clickable={timed} class:faulty={!!l.missing}
              class:fresh={changedLines[ep.episode]?.includes(l.index)} title={changedLines[ep.episode]?.includes(l.index) ? 'New or changed since you last confirmed the script' : undefined}>
              {#if timed}
                <button class="replica" onclick={() => seek(l.start)} title={fmt(l.start)}>
                  <span class="who">{l.speaker}</span> {l.text}
                </button>
              {:else}
                <span class="who">{l.speaker}</span> {l.text}
              {/if}
              {#if onRedo && l.generated}
                <button class="redo" disabled={busy} onclick={() => onRedo(ep.episode, l)}
                  title={`Make a new recording of this line only, about $${(l.usd ?? 0).toFixed(3)}`}>↻ Generate again</button>
              {/if}
              {#if l.missing}<span class="missing">✕ The recording leaves out: “{l.missing}”</span>{/if}
            </p>
          {/each}
        {/each}
      </article>
    </div>
  {/if}
</div>

<style>
  .layout { display: grid; grid-template-columns: 256px 1fr; gap: 16px; align-items: start; scroll-margin-top: var(--top, 0px); }
  aside { display: flex; flex-direction: column; gap: 6px; position: sticky; top: calc(var(--top, 0px) + 8px);
    max-height: calc(100vh - var(--top, 0px) - 16px); overflow-y: auto; overscroll-behavior: contain; scrollbar-gutter: stable; }
  aside button { flex-shrink: 0; text-align: left; display: flex; flex-direction: column; gap: 2px; }
  aside button.active { border-color: #1e4fa8; background: #dbe7fd; box-shadow: inset 4px 0 0 #1e4fa8; }
  aside button.active { position: sticky; top: 0; z-index: 1; }
  /* room below the last episode, so that it can be at the top too */
  aside::after { content: ''; flex: 0 0 calc(100vh - var(--top, 0px) - 62px); }
  .player { position: sticky; top: var(--top, 0px); background: #f6f7f9; padding: 8px 0; z-index: 2; border-bottom: 1px solid #d9dde5; }
  .controls { display: flex; gap: 8px; align-items: center; }
  .controls .play { width: 44px; font-weight: 700; }
  .bar { flex: 1; }
  .time { font-variant-numeric: tabular-nums; color: #6b7280; min-width: 92px; text-align: right; }
  .chapters { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
  .chapters button { font-size: 12px; padding: 3px 8px; }
  .chapters button.active { background: #d7efe0; border-color: #0a7a3d; }
  .hints { display: flex; gap: 16px; justify-content: space-between; margin-top: 6px; }
  .hints label { font-size: 13px; color: #6b7280; display: flex; gap: 4px; align-items: center; }
  article { max-width: 760px; }
  h3 { margin: 18px 0 6px; font-size: 16px; }
  .line { margin: 4px 0; padding: 4px 8px; border-radius: 6px; line-height: 1.5; }
  .line { position: relative; }
  .line.faulty { border-left: 3px solid #b42318; background: #fdeceb; }
  .missing { display: block; font-size: 13px; color: #b42318; font-weight: 600; }
  .redo { position: absolute; right: 4px; top: 2px; font-size: 12px; padding: 2px 8px; opacity: 0; background: white; border: 1px solid #b6cdf5; border-radius: 6px; color: #1e4fa8; cursor: pointer; }
  .line:hover .redo, .redo:focus-visible, .line.faulty .redo { opacity: 1; }
  .line .redo:disabled { opacity: 0.4; cursor: default; }
  .bad { font-size: 11px; color: white; background: #b42318; border-radius: 4px; padding: 0 4px; align-self: flex-start; }
  .line.current { background: #fff4d6; }
  .replica { all: unset; cursor: pointer; display: block; }
  .line.clickable:hover { background: #eef3fc; }
  .line.current:hover { background: #ffecb3; }
  .who { font-size: 11px; font-weight: 700; color: #1e4fa8; margin-right: 6px; letter-spacing: 0.03em; }
  button.link { border: none; background: none; padding: 0; font: inherit; color: inherit; cursor: pointer; text-decoration: underline dotted; }
  .error { color: #b42318; }
  .warn { font-size: 11px; color: #9a3412; background: #fff4e5; border-radius: 4px; padding: 0 4px; align-self: flex-start; }
  .new { font-size: 11px; color: #0a7a3d; background: #d7efe0; border-radius: 4px; padding: 0 4px; align-self: flex-start; }
  .stale { background: #fff4e5; border: 1px solid #f59e0b; color: #9a3412; border-radius: 6px; padding: 6px 10px; font-size: 13px; flex: 1; }
  .line.fresh { border-left: 3px solid #0a7a3d; background: #eefaf2; }
</style>
