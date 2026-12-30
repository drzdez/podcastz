<script lang="ts" module>
  export interface Mine { stars?: number; note?: string; gender?: string }
</script>

<script lang="ts">
  // All voices of the provider with the user's stars, note and what the voice sounds like. Changes nothing in the podcast.
  import VoiceExample, { type Hear } from './VoiceExample.svelte';
  import type { Voice } from './VoicePicker.svelte';
  interface Props { voices: Voice[]; hear: Hear; onrate: (voice: string, what: string[]) => Promise<void> }
  let { voices, hear, onrate }: Props = $props();

  const SOUNDS: Record<string, string> = { female: 'woman', male: 'man', neutral: 'neutral' };
  const FROM: Record<string, string> = { provider: 'Stated by the provider', measured: "Measured from the pitch of the provider's example",
    estimate: 'An estimate; listen and correct it if you hear it otherwise', user: 'Your own word' };
  // the order stays while the list is open, so a row does not run away from under the mouse
  let order = $state<string[]>([]);
  const rows = $derived([...voices].sort((a, b) => place(a.id) - place(b.id)));
  const place = (id: string) => { const i = order.indexOf(id); return i < 0 ? order.length : i; };
  $effect(() => { if (voices.some((v) => !order.includes(v.id))) order = voices.map((v) => v.id); });
</script>

<div class="list">
  <table>
    <thead><tr><th>Listen</th><th>Voice</th><th>Sounds like</th><th>My rating</th><th>My note</th></tr></thead>
    <tbody>
      {#each rows as v (v.id)}
        <tr>
          <td><VoiceExample voice={v} {hear} /></td>
          <td>{v.name}</td>
          <td><select value={v.gender} aria-label="{v.name} sounds like" title={FROM[v.from] ?? 'Not known'} onchange={(e) => onrate(v.id, ['--gender', e.currentTarget.value])}>
            <option value="">{v.from === 'user' ? `as found (${SOUNDS[v.found] ?? 'not known'})` : '?'}</option><option value="female">woman</option><option value="male">man</option><option value="neutral">neutral</option></select></td>
          <td class="stars">{#each [1, 2, 3] as n}<button class:on={n <= v.stars} aria-label="{v.name}: {n} of 3 stars" aria-pressed={n === v.stars}
            title={n === v.stars ? 'Click again to remove the rating' : `${n} of 3 stars`}
            onclick={() => onrate(v.id, ['--stars', String(n === v.stars ? 0 : n)])}>{n <= v.stars ? '★' : '☆'}</button>{/each}</td>
          <td class="note"><input value={v.note} maxlength="500" placeholder="how it sounds to you…" aria-label="Note on {v.name}"
            onchange={(e) => onrate(v.id, [`--note=${e.currentTarget.value}`])} /></td>
        </tr>
      {/each}
    </tbody>
  </table>
</div>
<small>For all your podcasts, kept on this computer. The voices of this podcast do not change here.</small>

<style>
  .list { max-height: 420px; overflow: auto; margin: 6px 0; }
  table { width: 100%; border-collapse: collapse; }
  th { position: sticky; top: 0; background: white; font-weight: 600; }
  th, td { text-align: left; padding: 3px 10px 3px 0; white-space: nowrap; }
  .note { width: 45%; }
  input, select { padding: 5px 8px; border: 1px solid #c7ccd6; border-radius: 6px; font-size: 13px; }
  input { width: 100%; box-sizing: border-box; min-width: 140px; }
  .stars button { border: 0; cursor: pointer; background: none; padding: 2px 3px; font-size: 19px; line-height: 1; color: #9aa1ad; }
  .stars button.on { color: #d29a1c; }
</style>
