<script lang="ts">
  // The folder for the phone app: chosen in Settings, with the podcasts that are saved there; in a podcast (`single`)
  // only its own switch and state.
  import { untrack } from 'svelte';
  import { open as pickFolder } from '@tauri-apps/plugin-dialog';
  import { openPath } from '@tauri-apps/plugin-opener';
  import { cli, type PhoneFolder, type PhonePodcast } from './api';

  interface Props { dirs: string[]; single?: boolean; reloadKey?: number; disabled?: boolean; onSettings?: () => void }
  let { dirs, single = false, reloadKey = 0, disabled = false, onSettings }: Props = $props();

  let folder = $state<PhoneFolder | null>(null);
  let podcasts = $state<PhonePodcast[]>([]);
  let busy = $state(false);
  let msg = $state('');

  const text = (e: unknown) => String((e as Error).message ?? e);
  const waiting = $derived(podcasts.filter((p) => folder?.path && p.on && p.episodes && p.saved !== 'current'));

  async function load() {
    const asked = list;
    try {
      const f = await cli<PhoneFolder>(['phone', 'config']);
      const p = dirs.length && (single || f.path) ? (await cli<{ podcasts: PhonePodcast[] }>(['phone', 'status', ...dirs])).podcasts : [];
      if (asked === list) { folder = f; podcasts = p; }
    } catch (e) { msg = text(e); }
  }
  // the list is a new array after every status refresh; its text changes only with the podcasts
  const list = $derived(dirs.join('\n'));
  $effect(() => { list; reloadKey; untrack(load); });

  async function run(args: string[], done = '') {
    busy = true; msg = '';
    try { await cli(['phone', ...args]); msg = done; } catch (e) { msg = text(e); }
    await load();
    busy = false;
  }

  async function choose() {
    const dir = await pickFolder({ directory: true, title: 'The folder for the phone app', defaultPath: folder?.path ?? undefined });
    if (typeof dir === 'string') await run(['config', '--folder', dir]);
  }

  /** Ticking without a folder asks for it first; the box then shows what is really set. */
  async function toggle(p: PhonePodcast, box: HTMLInputElement) {
    if (box.checked && !folder?.path) await choose();
    if (!box.checked || folder?.path) await run([box.checked ? 'on' : 'off', p.dir]);
    box.checked = !!folder?.path && !!podcasts.find((x) => x.dir === p.dir)?.on;
  }
</script>

{#snippet state_(p: PhonePodcast)}
  {#if !folder?.path}<small>you choose a folder first, for example in OneDrive</small>
  {:else if !p.on}<small>not saved for the phone</small>
  {:else if !p.episodes}<small>saved there after the first generation</small>
  {:else if p.saved === 'current'}<small class="good">✓ the phone folder is up to date</small>
  {:else}<small class="warn">{p.saved ? 'the phone folder has an older recording' : 'not in the phone folder yet'}</small>{/if}
{/snippet}

{#if single}
  {#if folder && podcasts.length}
    {@const p = podcasts[0]}
    <div class="row">
      <label><input type="checkbox" checked={!!folder.path && p.on} disabled={busy || disabled} onchange={(e) => toggle(p, e.currentTarget)} /> After generating, save to the phone folder</label>
      {@render state_(p)}
      {#if waiting.length}<button disabled={busy || disabled} onclick={() => run(['save', p.dir])}>{busy ? 'Saving…' : 'Save now'}</button>{/if}
      <button class="link" onclick={onSettings}>Settings</button>
    </div>
    {#if msg}<p class="bad">{msg}</p>{/if}
  {/if}
{:else if folder}
  <h2>Phone app</h2>
  <p><small>This folder holds <strong>finished podcasts, each as one ZIP</strong> with its episodes, text and chapters, replaced after each generation. It is not a backup: the paid parts
    are only in the backup of recordings, which needs another folder. Put the folder in OneDrive, share it
    there with “Anyone with the link” for viewing, and paste the link into Settings of the podcastz app on the phone: it then downloads what is new by itself.</small></p>
  {#if folder.path}
    <div class="row"><code>{folder.path}</code><button disabled={busy} onclick={choose}>Change…</button><button onclick={() => openPath(folder!.path!)}>Open folder</button>
      <button disabled={busy} onclick={() => run(['config', '--none'])}>Stop using it</button></div>
    <p class={folder.available ? (folder.service ? 'good' : 'warn') : 'bad'}><small>{folder.available ? (folder.service ? `✓ In ${folder.service}.` : 'Not recognised as synchronised: the phone can read only a folder shared from OneDrive.') : 'The folder is not available now.'}</small></p>
    <p><small>Whoever has the link can download everything in the folder. Podcasts of other projects are therefore saved only when you tick them, here or in the podcast's Audio tab. Unticking takes the file out of the folder; phones keep what they have.</small></p>
    {#each podcasts as p (p.dir)}
      <div class="row"><label title={p.dir}><input type="checkbox" checked={p.on} disabled={busy} onchange={(e) => toggle(p, e.currentTarget)} /> {p.title}{p.own ? '' : ' (another project)'}</label>{@render state_(p)}</div>
    {:else}<p><small>No podcasts yet.</small></p>{/each}
    {#if waiting.length}<div class="row"><button class="primary" disabled={busy || !folder.available} onclick={() => run(['save', ...waiting.map((p) => p.dir)], 'Saved.')}>{busy ? 'Saving…' : `Save now (${waiting.length})`}</button></div>{/if}
  {:else}
    <div class="row"><button disabled={busy} onclick={choose}>Choose a folder…</button></div>
  {/if}
  {#if msg}<p class={msg === 'Saved.' ? 'good' : 'bad'}>{msg}</p>{/if}
{/if}

<style>
  .row { display: flex; gap: 8px 12px; align-items: center; flex-wrap: wrap; margin: 6px 0; }
  label { display: flex; gap: 6px; align-items: center; font-size: 14px; }
  p { margin: 6px 0; }
  button { padding: 6px 12px; border: 1px solid #c7ccd6; border-radius: 6px; background: white; cursor: pointer; font: inherit; font-size: 14px; }
  button.primary { background: #1e4fa8; border-color: #1e4fa8; color: white; }
  button.link { border: none; background: none; padding: 0 4px; color: #1e4fa8; text-decoration: underline; }
  button:disabled { opacity: 0.5; cursor: default; }
  .good { color: #1c6b3a; } .warn { color: #8a5a00; } .bad { color: #a12622; }
</style>
