<script lang="ts">
  // Choose the text-to-speech model and the voices: known models grouped by provider, each with its price and
  // key state; the voice of every speaker, also for single episodes; the price and a sample before anything is saved.
  import { untrack } from 'svelte';
  import { cli } from './api';
  import VoicePicker, { type Voice } from './VoicePicker.svelte';
  import type { Hear } from './VoiceExample.svelte';
  import VoiceList, { type Mine } from './VoiceList.svelte';

  interface Model { id: string; provider: string; note: string; rate: string; usd_per_hour: number | null; instructions: boolean; default: boolean; ends?: string | null }
  interface Provider { key: string | null; voices: string[] | null; note: string; voice_info: Record<string, { gender?: string; preview?: string }> }
  type BySpeaker = Record<string, string | null>;
  interface Info {
    speakers: string[]; voices: BySpeaker; tts: { provider: string; model: string }; language?: string | null;
    episode_voices: Record<string, BySpeaker>; voice_sets: Record<string, { voices: BySpeaker; episodes: Record<string, BySpeaker> }>;
    pronunciation: Record<string, string>; instructions: boolean;
  }
  interface Quote { lines: number; chars: number; lines_to_generate: number; usd: number; usd_max: number; usd_sample: number; without_voice: string[] }
  export interface Sample { label: string; url: string }
  type Listed = { id: string; name: string; languages: string[]; gender?: string; preview?: string; found_gender?: string; found_from?: string };
  interface Props {
    project: string; cwd: string; reloadKey: number; disabled?: boolean; blocked?: boolean; samples: Sample[];
    onSaved: () => Promise<unknown> | void;
    onSample: (args: string[], question: string) => void;
    onRecord: () => void;
    onSettings: () => void;
  }
  let { project, cwd, reloadKey, disabled = false, blocked = false, samples, onSaved, onSample, onRecord, onSettings }: Props = $props();

  let models = $state<Model[]>([]);
  let providers = $state<Record<string, Provider>>({});
  let info = $state<Info | null>(null);
  let model = $state('');
  /** The usual voice of each speaker, and the voice of each speaker in each episode (NN). */
  let usual = $state<Record<string, string>>({});
  let picks = $state<Record<string, Record<string, string>>>({});
  let table = $state('');
  let liveVoices = $state<Record<string, Listed[]>>({});
  let quote = $state<Quote | null>(null);
  let sampleEpisode = $state('');
  let msg = $state('');
  let saving = $state(false);
  let select = $state<HTMLSelectElement>();

  const chosen = $derived(models.find((m) => m.id === model));
  const provider = $derived(chosen?.provider ?? info?.tts.provider ?? '');
  const groups = $derived([...new Set(models.map((m) => m.provider))].map((p) => ({ provider: p, items: models.filter((m) => m.provider === p) })));
  /** The user's stars, notes and corrections, by provider and voice. */
  let mine = $state<Record<string, Record<string, Mine>>>({});
  const SOUNDS: Record<string, string> = { female: 'woman', male: 'man', neutral: 'neutral' };
  const short = (t: string) => (t.length > 40 ? t.slice(0, 39) + '…' : t);
  /** Voices of the provider, the best rated first. */
  const options = $derived.by((): Voice[] => {
    const known: Listed[] = liveVoices[provider] ?? providers[provider]?.voices
      ?.map((v) => ({ id: v, name: v, languages: [], ...providers[provider].voice_info[v], found_from: 'estimate' })) ?? [];
    return known.map((v) => {
      const m = mine[provider]?.[v.id] ?? {};
      const stars = m.stars ?? 0, note = m.note ?? '', found = v.found_gender ?? v.gender ?? '', gender = m.gender ?? found;
      return { id: v.id, name: v.name, preview: v.preview, stars, example: (examples[provider] ?? []).includes(v.id), own: !!providers[provider]?.voices, note, gender, found, from: m.gender ? 'user' : v.found_from ?? '',
        label: [`${stars ? '★'.repeat(stars) + ' ' : ''}${v.name}`, SOUNDS[gender] ?? gender, v.languages.filter((l) => l !== 'any').join(', '), short(note)].filter(Boolean).join(' · ') };
    }).sort((a, b) => b.stars - a.stars);
  });
  async function rate(voice: string, what: string[]) {
    const p = provider;
    try {
      const r = await cli<{ mine: Mine }>(['rate-voice', p, voice, ...what], cwd);
      mine = { ...mine, [p]: { ...mine[p], [voice]: r.mine } };
    } catch (e) { msg = `The rating was not saved: ${(e as Error).message ?? e}`; }
  }
  const episodes = $derived(Object.keys(info?.episode_voices ?? {}).sort());
  const tableText = (t: Record<string, string>) => Object.entries(t).map(([k, v]) => `${k} = ${v}`).join('\n');
  const nn = (episode: string) => episode.slice(0, 2);

  /** Episodes that share a speaker's present voice are changed together: "HOST · cedar in 02–13". */
  const parts = $derived.by(() => {
    if (!info) return [];
    return info.speakers.flatMap((speaker) => {
      const by = new Map<string, string[]>();
      for (const e of episodes) {
        const v = info!.episode_voices[e][speaker] ?? '';
        by.set(v, [...(by.get(v) ?? []), nn(e)]);
      }
      if (!by.size) by.set(info!.voices[speaker] ?? '', []);
      return [...by].map(([now, eps]) => ({ speaker, now, eps, only: by.size === 1 }));
    });
  });
  type Part = { speaker: string; now: string; eps: string[]; only: boolean };

  const newModel = $derived(!!info && model !== info.tts.model);
  const tableChanged = $derived(!!info && table.trim() !== tableText(info.pronunciation).trim());
  const voicesChanged = $derived(!!info && (info.speakers.some((s) => (usual[s] ?? '') !== (info!.voices[s] ?? ''))
    || episodes.some((e) => info!.speakers.some((s) => (picks[nn(e)]?.[s] ?? '') !== (info!.episode_voices[e][s] ?? '')))));
  const changed = $derived(newModel || voicesChanged || tableChanged);
  const hasKey = $derived(!!providers[provider]?.key);
  /** Without the key of its provider a model has no voices to choose from; a model whose key is there is offered instead. */
  const noVoices = $derived(!!provider && !hasKey && !options.length);
  const ready = $derived(noVoices ? models.find((m) => providers[m.provider]?.key) : undefined);
  const ending = $derived(models.find((m) => m.id === info?.tts.model && m.ends));

  const price = (usd: number) => (usd < 0.01 ? 'less than $0.01' : `about $${usd.toFixed(2)}`);
  /** Voices with an example in the podcast's language, by provider; the price of recording one, by model. */
  let examples = $state<Record<string, string[]>>({});
  let examplePrice = $state<Record<string, number>>({});
  const language = $derived.by(() => {
    try { return new Intl.DisplayNames(['en'], { type: 'language' }).of(info?.language ?? '') ?? 'your language'; } catch { return 'your language'; }
  });
  const hear = $derived<Hear>({
    language, price: price(examplePrice[model] ?? 0.05), canRecord: hasKey && !disabled && !!info?.language,
    audio: async (voice, record) => {
      const p = provider;
      const r = await cli<{ audio: string | null }>(['voice-example', project, voice, '--model', model, ...(record ? ['--record', '--yes'] : [])], cwd);
      if (!r.audio) throw new Error('There is no recording of this voice any more.');
      if (record) examples = { ...examples, [p]: [...(examples[p] ?? []), voice] };
      return r.audio;
    },
  });
  const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' });
  const name = (p: string) => ({ openai: 'OpenAI', elevenlabs: 'ElevenLabs' })[p] ?? p;
  function ranges(eps: string[]) {
    const out: string[] = [];
    for (let i = 0; i < eps.length; i++) {
      let j = i;
      while (j + 1 < eps.length && Number(eps[j + 1]) === Number(eps[j]) + 1) j++;
      out.push(j > i + 1 ? `${eps[i]}–${eps[j]}` : eps.slice(i, j + 1).join(', '));
      i = j;
    }
    return out.join(', ');
  }
  function label(m: Model) {
    const cost = m.usd_per_hour !== null ? `$${m.usd_per_hour.toFixed(2)} per audio hour` : m.rate;
    return `${m.default ? '★ ' : ''}${m.id} — ${cost}${m.note ? ' · ' + m.note : ''}${m.ends ? ' · ends ' + day(m.ends) : ''}${providers[m.provider]?.key ? '' : ' · no key'}`;
  }

  async function load() {
    try {
      const r = await cli<{ models: Model[]; providers: Record<string, Provider>; my_voices: typeof mine; examples?: typeof examples; example_usd?: typeof examplePrice }>(['models', project], cwd);
      models = r.models; providers = r.providers; mine = r.my_voices; examples = r.examples ?? {}; examplePrice = r.example_usd ?? {};
      info = await cli<Info>(['info', project], cwd);
      model = info.tts.model;
      table = tableText(info.pronunciation);
      present();
      msg = '';
    } catch (e) { msg = String((e as Error).message ?? e); }
  }

  /** The voices saved now. */
  function present() {
    usual = Object.fromEntries(info!.speakers.map((s) => [s, info!.voices[s] ?? '']));
    picks = Object.fromEntries(episodes.map((e) => [nn(e), Object.fromEntries(info!.speakers.map((s) => [s, info!.episode_voices[e][s] ?? '']))]));
  }

  /** Another provider has other voices: those used with it before, else none yet. */
  function pickModel(id: string) {
    if (!info) return;
    const before = provider;
    model = id;
    if (provider === before) return;
    if (provider === info.tts.provider) return present();
    const kept = info.voice_sets[provider];
    usual = Object.fromEntries(info.speakers.map((s) => [s, kept?.voices[s] ?? '']));
    picks = Object.fromEntries(episodes.map((e) => [nn(e), Object.fromEntries(info!.speakers.map((s) => [s, kept?.episodes[nn(e)]?.[s] ?? kept?.voices[s] ?? '']))]));
  }

  function anotherModel() {
    const other = models.find((m) => m.default && m.id !== info?.tts.model) ?? models.find((m) => m.id !== info?.tts.model && !m.ends);
    if (other) pickModel(other.id);
    select?.focus();
  }

  function partVoice(p: Part) {
    if (!p.eps.length) return usual[p.speaker] ?? '';
    const v = new Set(p.eps.map((e) => picks[e]?.[p.speaker] ?? ''));
    return v.size === 1 ? [...v][0] : '';
  }
  function pickPart(p: Part, voice: string) {
    for (const e of p.eps) picks[e][p.speaker] = voice;
    if (p.only || (p.now && p.now === info!.voices[p.speaker])) usual[p.speaker] = voice;
  }

  /** The choice as arguments for configure and sample. */
  const args = $derived.by(() => {
    if (!info) return [];
    const a = newModel ? ['--model', model] : [];
    for (const s of info.speakers) if (usual[s]) a.push('--voice', `${s}=${usual[s]}`);
    for (const e of episodes) for (const s of info.speakers) {
      const v = picks[nn(e)]?.[s] ?? '';
      a.push('--episode-voice', `${nn(e)}:${s}=${v === usual[s] ? '' : v}`);
    }
    if (tableChanged) a.push('--pronunciation', JSON.stringify(Object.fromEntries(table.split('\n').filter((l) => l.includes('='))
      .map((l) => [l.slice(0, l.indexOf('=')).trim(), l.slice(l.indexOf('=') + 1).trim()]))));
    return a;
  });
  $effect(() => {
    const a = args;
    if (!changed) { quote = null; return; }
    const t = setTimeout(() => {
      cli<Quote>(['configure', project, ...a, '--dry-run'], cwd)
        .then((q) => { if (a === untrack(() => args)) quote = q; })
        .catch((e) => (msg = String((e as Error).message ?? e)));
    }, 300);
    return () => clearTimeout(t);
  });

  // The list is read each time the podcast is opened: providers change their voices, and what is not stated is measured.
  // Providers without a fixed list need their key for it.
  $effect(() => {
    const p = provider;
    if (!p || liveVoices[p] || !(providers[p]?.key || providers[p]?.voices)) return;
    cli<{ voices: Listed[] }>(['voices', '--provider', p, ...(info?.language ? ['--prefer', info.language] : [])], cwd)
      .then((r) => (liveVoices = { ...liveVoices, [p]: r.voices }))
      .catch((e) => providers[p]?.voices || (msg = `Cannot list ${name(p)} voices: ${(e as Error).message ?? e}`));
  });

  async function save(): Promise<boolean> {
    saving = true;
    try {
      const r = await cli<{ changed: string[] }>(['configure', project, ...args], cwd);
      await load();
      msg = r.changed.length ? `Saved: ${r.changed.slice(0, 4).join(', ')}${r.changed.length > 4 ? ', …' : ''}` : 'Nothing changed.';
      await onSaved();
      return true;
    } catch (e) { msg = String((e as Error).message ?? e); return false; }
    finally { saving = false; }
  }

  async function saveAndRecord() {
    if (!quote || !confirm(`Record ${quote.lines_to_generate} lines with ${model}?\n\nPrice: ${price(quote.usd)}, at most $${quote.usd_max.toFixed(2)} with repairs of missing words.\n\n`
      + 'The audio of an episode is replaced when its new recording is complete. The present recordings are kept, so switching back costs nothing.')) return;
    if (await save()) onRecord();
  }

  // another podcast, or its files changed on disk; a choice that is not saved yet is never thrown away by the latter
  let shown = '';
  $effect(() => {
    project; cwd; reloadKey;
    untrack(() => { if (project !== shown || !changed) { shown = project; load(); } });
  });
</script>

{#if info}
  <div class="voices">
    {#if ending}
      <p class="ends"><strong>{name(ending.provider)} switches {ending.id} off on {day(ending.ends!)}.</strong>
        The recordings you have stay, but lines changed after that day cannot be generated with it.</p>
    {/if}
    <label class="model">Voice model
      <select bind:this={select} value={model} {disabled} onchange={(e) => pickModel(e.currentTarget.value)}>
        {#each groups as g}
          <optgroup label={name(g.provider)}>
            {#each g.items as m}<option value={m.id}>{label(m)}</option>{/each}
          </optgroup>
        {/each}
      </select>
    </label>
    {#if noVoices}
      <div class="ends" role="status"><strong>The voices cannot be listed: there is no {name(provider)} key yet.</strong>
        Create one in your {name(provider)} account and save it in Settings; its voices then appear here.
        <div class="row"><button class="primary" onclick={onSettings}>Add the {name(provider)} key…</button>
          {#if ready}<button {disabled} onclick={() => pickModel(ready!.id)}>Use {ready.id} instead</button>
            <small>You have a key for it{ready.ends ? `; it works until ${day(ready.ends)}` : ''}.</small>{/if}</div></div>
    {:else if provider && !hasKey}
      <small class="warn">No {name(provider)} key yet: add it in Settings to see its voices and to generate with this model.</small>
    {/if}
    {#if !noVoices || parts.some((p) => partVoice(p))}
    <div class="speakers">
      {#each parts as p (p.speaker + p.now)}
        <label>{p.speaker}{#if !p.only}<small> · episodes {ranges(p.eps)}{newModel && p.now ? `, now ${p.now}` : ''}</small>{/if}
          <VoicePicker value={partVoice(p)} {options} {hear} {disabled} onpick={(v) => pickPart(p, v)}
            empty={new Set(p.eps.map((e) => picks[e]?.[p.speaker])).size > 1 ? 'different by episode' : undefined} /></label>
      {/each}
    </div>
    {/if}
    {#if options.length}
      <details>
        <summary>Compare and rate the voices ({options.length})</summary>
        <VoiceList voices={options} {hear} onrate={rate} />
      </details>
    {/if}
    {#if episodes.length > 1}
      <details>
        <summary>Voices in single episodes</summary>
        <table>
          <thead><tr><th>Episode</th>{#each info.speakers as s}<th>{s}</th>{/each}</tr></thead>
          <tbody>
            {#each episodes as e}
              <tr><td>{e}</td>{#each info.speakers as s}<td><VoicePicker value={picks[nn(e)]?.[s] ?? ''} {options} {hear} {disabled}
                onpick={(v) => (picks[nn(e)][s] = v)} /></td>{/each}</tr>
            {/each}
          </tbody>
        </table>
      </details>
    {/if}
    {#if chosen && !chosen.instructions}
      <details open={newModel && info.instructions && !table.trim()}>
        <summary>How to read abbreviations</summary>
        {#if info.instructions && !table.trim()}
          <p class="warn"><small>{model} takes no instructions, so abbreviations explained there would be read as they are written. List them here.</small></p>
        {/if}
        <textarea rows="5" bind:value={table} {disabled} placeholder={'One per line, for example:\nDNS = dé en es\n§ = section'}></textarea>
        <small>Replaced only in the text sent to the voice; the scripts stay as they are.</small>
      </details>
    {/if}

    {#if changed}
      <div class="offer">
        {#if quote}
          {#if quote.lines_to_generate}<p><strong>{quote.lines_to_generate.toLocaleString()} of {quote.lines.toLocaleString()} lines to record: {price(quote.usd)}</strong>, at most ${quote.usd_max.toFixed(2)} with repairs of missing words.
              Present audio stays until the new recording of each episode is complete, and switching back costs nothing.</p>
          {:else}<p><strong>Nothing to pay:</strong> all lines are already recorded with this choice, the episodes are only assembled again.</p>{/if}
          {#if quote.without_voice.length}<p class="warn">Choose a voice for: {quote.without_voice.join(', ')}.</p>{/if}
        {:else}<p>Calculating the price…</p>{/if}
        <div class="row">
          <button class="primary" disabled={disabled || blocked || saving || !hasKey || !quote || !!quote.without_voice.length} onclick={saveAndRecord}>
            {newModel ? 'Record everything with this model' : 'Save and record'}{quote ? ` – ${quote.usd ? price(quote.usd) : 'free'}` : ''}</button>
          <button disabled={disabled || saving || !quote || !!quote.without_voice.length} onclick={save}>Only save</button>
          <button disabled={saving} onclick={load}>Undo</button>
        </div>
      </div>
    {:else}
      <div class="row">
        {#if episodes.length}<button {disabled} onclick={anotherModel}>Record everything with another model…</button>{/if}
        <small>{msg || (episodes.length ? 'You see the price and can listen to a sample first.' : 'You can choose the voices later, when the scripts are ready.')}</small>
      </div>
    {/if}
    {#if changed && msg}<small class="warn">{msg}</small>{/if}
    {#if episodes.length}
      <div class="row">
        <button disabled={disabled || blocked || !hasKey || !!quote?.without_voice.length || (changed && !quote)}
          onclick={() => onSample(['-e', nn(sampleEpisode || episodes[0]), ...(changed ? args : [])],
            quote ? `Record a sample of one or two minutes with ${model} for at most ${price(quote.usd_sample).replace('about ', '')}? Nothing is saved yet; the lines are reused if you then record everything.`
              : 'Record a sample of one or two minutes (a few cents, free if the lines are already recorded)?')}>Sample{changed ? ' of this choice' : ''}</button>
        <label class="from">from <select bind:value={sampleEpisode} {disabled}>
          {#each episodes as e, i}<option value={i ? e : ''}>{e}</option>{/each}</select></label>
      </div>
    {/if}
    {#each samples as s (s.url)}
      <div class="sample"><small>{s.label}</small><audio controls src={s.url}></audio></div>
    {/each}
  </div>
{:else if msg}
  <p class="warn"><small>{msg}</small></p>
{/if}

<style>
  .voices { background: white; border: 1px solid #e3e6ec; border-radius: 8px; padding: 10px 14px; margin: 8px 0 12px; }
  label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: #4b5563; }
  label.from { flex-direction: row; align-items: center; }
  .model select { max-width: 100%; }
  .speakers { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 10px 16px; margin: 10px 0; }
  select, textarea { padding: 6px 8px; border: 1px solid #c7ccd6; border-radius: 6px; font-size: 14px; }
  textarea { width: 100%; box-sizing: border-box; font-family: inherit; }
  details { margin: 6px 0; font-size: 13px; color: #4b5563; }
  summary { cursor: pointer; }
  table { width: 100%; border-collapse: collapse; margin-top: 6px; }
  th, td { text-align: left; padding: 3px 8px 3px 0; }
  .row { display: flex; gap: 8px; align-items: center; margin-top: 10px; flex-wrap: wrap; }
  .offer { margin-top: 10px; padding: 8px 12px; border-left: 3px solid #1e4fa8; background: #f3f6fc; font-size: 13px; }
  .offer p { margin: 0 0 4px; }
  .ends { margin: 0 0 10px; padding: 8px 12px; border-left: 3px solid #d29a1c; background: #fdf7e8; font-size: 13px; }
  .sample { display: flex; gap: 10px; align-items: center; margin-top: 8px; }
  .sample audio { height: 32px; flex: 1; max-width: 420px; }
  .warn { color: #8a5a00; }
  button { padding: 6px 12px; border: 1px solid #c7ccd6; border-radius: 6px; background: white; cursor: pointer; }
  button.primary { background: #1e4fa8; border-color: #1e4fa8; color: white; }
  button:disabled { opacity: 0.5; cursor: default; }
</style>
