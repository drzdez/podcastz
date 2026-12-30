<script lang="ts">
  // One voice: a list of the provider's voices, "other…" for a voice ID, and the provider's free preview.
  export interface Voice { id: string; name: string; label: string; stars: number; note: string; gender: string;
    /** what was found out without the user, and where the shown word comes from */
    found: string; from: string; preview?: string;
    /** heard in the podcast's language at once; the provider's example is not in that language */
    example: boolean; own: boolean }
  import VoiceExample, { type Hear } from './VoiceExample.svelte';
  interface Props { hear?: Hear;  value: string; options: Voice[]; empty?: string; disabled?: boolean; onpick: (v: string) => void }
  let { hear, value, options, empty = 'choose a voice…', disabled = false, onpick }: Props = $props();

  const OTHER = '__other__';
  let typing = $state(false);
  const listed = $derived(!value || options.some((o) => o.id === value));
  const chosen = $derived(options.find((o) => o.id === value));

  function choose(v: string) {
    typing = v === OTHER;
    onpick(typing ? '' : v);
  }
</script>

<span class="pick">
  <select value={typing || !listed ? OTHER : value} {disabled} onchange={(e) => choose(e.currentTarget.value)}>
    <option value="">{empty}</option>
    {#each options as o}<option value={o.id} title={o.note}>{o.label}</option>{/each}
    <option value={OTHER}>other (voice ID)…</option>
  </select>
  {#if typing || !listed}<input placeholder="voice ID" {value} {disabled} oninput={(e) => onpick(e.currentTarget.value.trim())} />{/if}
  {#if chosen && hear}{#key chosen.id}<VoiceExample voice={chosen} {hear} />{/key}{/if}
</span>

<style>
  .pick { display: flex; gap: 6px; flex-wrap: wrap; }
  select, input { min-width: 0; flex: 1 1 140px; padding: 6px 8px; border: 1px solid #c7ccd6; border-radius: 6px; font-size: 14px; }
</style>
