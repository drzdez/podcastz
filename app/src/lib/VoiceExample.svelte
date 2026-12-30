<script lang="ts" module>
  // one sound at a time, wherever it was started
  let player: HTMLAudioElement | null = null;
  let stopLast: () => void = () => {};
</script>

<script lang="ts">
  // Listen to a voice: in the language of the podcast when there is a recording, else the provider's example, and
  // recording an own example for the price shown.
  import type { Voice } from './VoicePicker.svelte';
  export interface Hear { language: string; price: string; canRecord: boolean; audio: (voice: string, record: boolean) => Promise<string> }
  interface Props { voice: Voice; hear: Hear }
  let { voice, hear }: Props = $props();

  let doing = $state<'' | 'wait' | 'play'>('');
  let error = $state('');

  function stop() { if (doing) { player?.pause(); doing = ''; } }
  async function play(record: boolean) {
    if (doing) return stop();
    stopLast();
    stopLast = stop;
    error = '';
    doing = 'wait';
    try {
      const src = voice.example || record ? await hear.audio(voice.id, record) : voice.preview!;
      if (doing !== 'wait') return; // stopped or another voice started meanwhile
      const a = (player = new Audio(src));
      a.onended = () => { if (player === a) doing = ''; };
      await a.play();
      doing = 'play';
    } catch (e) {
      if (!doing) return;
      doing = '';
      error = record ? String((e as Error).message ?? e) : 'The example cannot be played.';
    }
  }
  $effect(() => () => stop());
</script>

<span class="hear">
  {#if voice.example || voice.preview}
    <button onclick={() => play(false)} aria-label="Listen to {voice.name}"
      title={voice.example ? `Listen in ${hear.language} (free)` : "Listen to the provider's example (free)"}>{doing === 'wait' ? '…' : doing ? '■' : voice.own && !voice.example ? '▶ in English' : '▶'}</button>
  {/if}
  {#if !voice.example && hear.canRecord && (!voice.preview || voice.own)}
    <button class="record" disabled={!!doing} onclick={() => play(true)}
      title="Records one sentence of your podcast with this voice and keeps it: {hear.price}">{doing === 'wait' ? 'Recording…' : `▶ in ${hear.language} · ${hear.price}`}</button>
  {/if}
  {#if error}<small role="alert" title={error}>{error.split(' [TTS API')[0]}</small>{/if}
</span>

<style>
  .hear { display: inline-flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  button { padding: 4px 9px; border: 1px solid #c7ccd6; border-radius: 6px; background: white; cursor: pointer; white-space: nowrap; }
  button:disabled { opacity: 0.5; cursor: default; }
  .record { font-size: 12px; }
  small { color: #8a5a00; white-space: normal; }
</style>
