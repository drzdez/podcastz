<script lang="ts">
  // Choose the text-to-speech model and the voice of each speaker (pattern from another personal app:
  // known models grouped by provider, each with its price and key state, live lists where the
  // provider has them, and "other…" for anything not listed).
  import { cli } from './api';

  interface Model { id: string; provider: string; note: string; rate: string; usd_per_hour: number | null; instructions: boolean; default: boolean }
  interface Provider { key: string | null; voices: string[] | null; note: string }
  interface Info { speakers: string[]; voices: Record<string, string | null>; tts: { provider: string; model: string }; language?: string | null }
  interface Props { project: string; cwd: string; disabled?: boolean; onSaved: () => void }
  let { project, cwd, disabled = false, onSaved }: Props = $props();

  const OTHER = '__other__';
  let models = $state<Model[]>([]);
  let providers = $state<Record<string, Provider>>({});
  let info = $state<Info | null>(null);
  let model = $state('');
  let voices = $state<Record<string, string>>({});
  let otherVoice = $state<Record<string, string>>({});
  let liveVoices = $state<Record<string, { id: string; name: string; languages: string[]; gender?: string }[]>>({});
  let msg = $state('');
  let saving = $state(false);

  const provider = $derived(models.find((m) => m.id === model)?.provider ?? info?.tts.provider ?? '');
  const groups = $derived([...new Set(models.map((m) => m.provider))].map((p) => ({ provider: p, items: models.filter((m) => m.provider === p) })));
  const voiceOptions = $derived.by(() => {
    const fixed = providers[provider]?.voices;
    if (fixed) return fixed.map((v) => ({ id: v, label: v }));
    return (liveVoices[provider] ?? []).map((v) => ({ id: v.id, label: `${v.name}${v.gender ? ' · ' + v.gender : ''}${v.languages.length ? ' · ' + v.languages.join(', ') : ''}` }));
  });
  const changed = $derived(!!info && (model !== info.tts.model || info.speakers.some((s) => voiceValue(s) !== (info!.voices[s] ?? ''))));

  function voiceValue(s: string) { return voices[s] === OTHER ? (otherVoice[s] ?? '').trim() : voices[s] ?? ''; }
  function label(m: Model) {
    const price = m.usd_per_hour !== null ? `$${m.usd_per_hour.toFixed(2)} per audio hour` : m.rate;
    const key = providers[m.provider]?.key ? '' : ' · no key';
    return `${m.default ? '★ ' : ''}${m.id} — ${price}${m.note ? ' · ' + m.note : ''}${key}`;
  }

  async function load() {
    try {
      const r = await cli<{ models: Model[]; providers: Record<string, Provider> }>(['models', project], cwd);
      models = r.models; providers = r.providers;
      info = await cli<Info>(['info', project], cwd);
      model = info.tts.model;
      setVoices(info.voices);
      msg = '';
    } catch (e) { msg = String((e as Error).message ?? e); }
  }

  function setVoices(current: Record<string, string | null>) {
    const opts = new Set(voiceOptions.map((o) => o.id));
    const v: Record<string, string> = {}, o: Record<string, string> = {};
    for (const s of info?.speakers ?? []) {
      const cur = current[s] ?? '';
      if (!cur || opts.has(cur)) v[s] = cur; else { v[s] = OTHER; o[s] = cur; }
    }
    voices = v; otherVoice = o;
  }

  // live voice lists for providers without a fixed list (needs that provider's key)
  $effect(() => {
    const p = provider;
    if (!p || providers[p]?.voices || liveVoices[p] || !providers[p]?.key) return;
    cli<{ voices: { id: string; name: string; languages: string[]; gender?: string }[] }>(['voices', p], cwd)
      .then((r) => { liveVoices = { ...liveVoices, [p]: r.voices }; if (info) setVoices(info.voices); })
      .catch((e) => (msg = `Cannot list ${p} voices: ${(e as Error).message ?? e}`));
  });

  async function save() {
    if (!info) return;
    saving = true;
    try {
      const args = ['configure', project];
      if (model !== info.tts.model) args.push('--model', model);
      for (const s of info.speakers) {
        const v = voiceValue(s);
        if (v && v !== (info.voices[s] ?? '')) args.push('--voice', `${s}=${v}`);
      }
      const r = await cli<{ changed: string[] }>(args, cwd);
      msg = r.changed.length ? `Saved: ${r.changed.join(', ')}` : 'Nothing changed.';
      await load();
      onSaved();
    } catch (e) { msg = String((e as Error).message ?? e); }
    finally { saving = false; }
  }

  $effect(() => { project; cwd; load(); });
</script>

{#if info}
  <div class="voices">
    <label class="model">Voice model
      <select bind:value={model} {disabled}>
        {#each groups as g}
          <optgroup label={g.provider === 'openai' ? 'OpenAI' : g.provider === 'elevenlabs' ? 'ElevenLabs' : g.provider}>
            {#each g.items as m}<option value={m.id}>{label(m)}</option>{/each}
          </optgroup>
        {/each}
      </select>
    </label>
    {#if provider && !providers[provider]?.key}
      <small class="warn">No {provider} key yet: add it in Settings to generate with this model.</small>
    {/if}
    <div class="speakers">
      {#each info.speakers as s}
        <label>{s}
          <select bind:value={voices[s]} {disabled}>
            <option value="">choose a voice…</option>
            {#each voiceOptions as o}<option value={o.id}>{o.label}</option>{/each}
            <option value={OTHER}>other (voice ID)…</option>
          </select>
          {#if voices[s] === OTHER}<input placeholder="voice ID" bind:value={otherVoice[s]} {disabled} />{/if}
        </label>
      {/each}
    </div>
    <div class="row">
      <button class="primary" disabled={disabled || !changed || saving} onclick={save}>Save voices</button>
      {#if changed}<button onclick={load}>Undo</button>{/if}
      <small>{msg || 'Changing the model or a voice generates the affected lines again (and pays for them) at the next Generate audio; the price below updates after saving.'}</small>
    </div>
  </div>
{:else if msg}
  <p class="warn"><small>{msg}</small></p>
{/if}

<style>
  .voices { background: white; border: 1px solid #e3e6ec; border-radius: 8px; padding: 10px 14px; margin: 8px 0 12px; }
  label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: #4b5563; }
  .model select { max-width: 100%; }
  .speakers { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 10px 16px; margin-top: 10px; }
  select, input { padding: 6px 8px; border: 1px solid #c7ccd6; border-radius: 6px; font-size: 14px; }
  .row { display: flex; gap: 8px; align-items: center; margin-top: 10px; flex-wrap: wrap; }
  .warn { color: #8a5a00; }
  button { padding: 6px 12px; border: 1px solid #c7ccd6; border-radius: 6px; background: white; cursor: pointer; }
  button.primary { background: #1e4fa8; border-color: #1e4fa8; color: white; }
  button:disabled { opacity: 0.5; cursor: default; }
</style>
