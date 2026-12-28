<script lang="ts">
  // One voice: a list of the provider's voices, "other…" for a voice ID, and the provider's free preview.
  export interface Voice { id: string; label: string; preview?: string }
  interface Props { value: string; options: Voice[]; empty?: string; disabled?: boolean; onpick: (v: string) => void }
  let { value, options, empty = 'choose a voice…', disabled = false, onpick }: Props = $props();

  const OTHER = '__other__';
  let typing = $state(false);
  const listed = $derived(!value || options.some((o) => o.id === value));
  const preview = $derived(options.find((o) => o.id === value)?.preview);

  function choose(v: string) {
    typing = v === OTHER;
    onpick(typing ? '' : v);
  }
  let player: HTMLAudioElement | null = null;
  function play() {
    player?.pause();
    player = new Audio(preview);
    player.play().catch(() => {});
  }
  $effect(() => () => player?.pause());
</script>

<span class="pick">
  <select value={typing || !listed ? OTHER : value} {disabled} onchange={(e) => choose(e.currentTarget.value)}>
    <option value="">{empty}</option>
    {#each options as o}<option value={o.id}>{o.label}</option>{/each}
    <option value={OTHER}>other (voice ID)…</option>
  </select>
  {#if typing || !listed}<input placeholder="voice ID" {value} {disabled} oninput={(e) => onpick(e.currentTarget.value.trim())} />{/if}
  {#if preview}<button onclick={play} title="Play the provider's preview of this voice (free)">▶</button>{/if}
</span>

<style>
  .pick { display: flex; gap: 6px; }
  select, input { min-width: 0; flex: 1; padding: 6px 8px; border: 1px solid #c7ccd6; border-radius: 6px; font-size: 14px; }
  button { padding: 4px 9px; border: 1px solid #c7ccd6; border-radius: 6px; background: white; cursor: pointer; }
</style>
