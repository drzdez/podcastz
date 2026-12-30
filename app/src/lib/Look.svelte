<script lang="ts">
  // How a podcast looks in lists, here and on the phone: description, icon, picture (built-in or own).
  import { cli, type PodcastLook } from './api';
  import Cover from './Cover.svelte';

  interface Props { dir: string; look: PodcastLook; disabled?: boolean; onChanged: () => Promise<void> }
  let { dir, look, disabled = false, onChanged }: Props = $props();

  interface Theme { id: string; name: string; icon: string; image: string }
  let open = $state(false);
  let themes = $state<Theme[]>([]);
  let description = $state('');
  let icon = $state('');
  let busy = $state(false);
  let msg = $state('');
  let files = $state<HTMLInputElement>();
  const own = (k: string) => look.chosen.includes(k);

  async function show() {
    open = !open; msg = '';
    if (!open) return;
    description = look.description;
    icon = own('icon') ? look.icon : '';
    if (!themes.length) try { themes = (await cli<{ themes: Theme[] }>(['look', '--themes', '--image'])).themes; } catch (e) { msg = String((e as Error).message ?? e); }
  }

  async function save(args: string[], stdin?: string) {
    busy = true; msg = '';
    try { await cli(['look', dir, ...args], undefined, stdin); await onChanged(); } catch (e) { msg = String((e as Error).message ?? e); }
    busy = false;
  }

  /** An own picture is cut to a square and made smaller here, which also leaves out the data of the camera. */
  async function upload() {
    const file = files?.files?.[0];
    if (!file) return;
    try {
      const image = await createImageBitmap(file);
      const side = Math.min(image.width, image.height), size = Math.min(side, 800);
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = size;
      const g = canvas.getContext('2d')!;
      g.fillStyle = 'white'; g.fillRect(0, 0, size, size);
      g.drawImage(image, (image.width - side) / 2, (image.height - side) / 2, side, side, 0, 0, size, size);
      await save(['--cover', '-'], canvas.toDataURL('image/jpeg', 0.88));
    } catch { msg = 'This picture could not be read. Use PNG, JPEG or WebP.'; }
    files!.value = '';
  }
</script>

<div class="head">
  <Cover {dir} {look} size={72} />
  <div><p>{#if look.description}{look.description}{:else}<small>No description yet.</small>{/if}</p>
    <button onclick={show} aria-expanded={open}>{open ? 'Close' : 'Description, icon and picture…'}</button></div>
</div>
{#if open}
  <div class="look">
    <form onsubmit={(e) => { e.preventDefault(); save(['--description', description, '--icon', icon]); }}>
      <label class="wide">Short description <input bind:value={description} maxlength="300" placeholder="optional, one or two sentences" /></label>
      <label>Icon <input bind:value={icon} maxlength="16" placeholder={own('icon') ? '' : `${look.icon} suggested`} title="An emoji: press Win + . to choose one; empty = suggested" /></label>
      <button class="primary" disabled={busy || disabled || (description.trim() === look.description && icon.trim() === (own('icon') ? look.icon : ''))}>Save</button>
    </form>
    <div class="icons">{#each themes as t (t.id)}<button aria-label="Icon {t.name}" title={t.name} class:active={icon === t.icon} onclick={() => (icon = t.icon)}>{t.icon}</button>{/each}</div>
    <p><strong>Picture</strong> <small>{look.cover === 'own' ? 'your own' : own('cover') ? 'chosen' : 'suggested by the title and episodes'}</small></p>
    <div class="covers">
      {#each themes as t (t.id)}
        <button class:active={look.cover === t.id} aria-pressed={look.cover === t.id} title={t.name} disabled={busy || disabled} onclick={() => save(['--cover', t.id])}><img src={t.image} alt={t.name} /></button>
      {/each}
    </div>
    <div class="row">
      <button disabled={busy || disabled} onclick={() => files?.click()}>Own picture…</button>
      <input bind:this={files} type="file" accept="image/png,image/jpeg,image/webp" hidden onchange={upload} />
      {#if own('cover')}<button disabled={busy || disabled} onclick={() => save(['--cover', ''])}>Back to the suggested one</button>{/if}
      <small>{busy ? 'Saving…' : 'It goes to the phone with the podcast; when the phone folder is on, right away.'}</small>
    </div>
    {#if msg}<p class="bad">{msg}</p>{/if}
  </div>
{/if}

<style>
  .head { display: flex; gap: 14px; align-items: center; margin: 4px 0 12px; }
  .head p { margin: 0 0 6px; max-width: 760px; }
  .look { background: white; border: 1px solid #d5dae3; border-radius: 8px; padding: 12px 14px; margin: 0 0 14px; }
  form { display: flex; gap: 10px; align-items: end; flex-wrap: wrap; }
  label { display: grid; gap: 3px; font-size: 13px; color: #4b5563; }
  label.wide { flex: 1; min-width: 320px; }
  input { padding: 6px 8px; border: 1px solid #c7ccd6; border-radius: 6px; font: inherit; font-size: 14px; }
  p { margin: 12px 0 6px; }
  .icons { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 8px; }
  .icons button { font-size: 18px; padding: 2px 7px; }
  .covers { display: flex; flex-wrap: wrap; gap: 8px; }
  .covers button { padding: 2px; border-width: 2px; border-radius: 12px; line-height: 0; }
  .covers img { width: 72px; height: 72px; border-radius: 9px; }
  .active { border-color: #1e4fa8 !important; }
  .row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-top: 10px; }
  button { padding: 6px 12px; border: 1px solid #c7ccd6; border-radius: 6px; background: white; cursor: pointer; font: inherit; font-size: 14px; }
  button.primary { background: #1e4fa8; border-color: #1e4fa8; color: white; }
  button:disabled { opacity: 0.5; cursor: default; }
  .covers button.active:disabled { opacity: 1; }
  .bad { color: #a12622; }
</style>
