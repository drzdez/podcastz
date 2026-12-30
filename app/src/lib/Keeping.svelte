<script lang="ts">
  // Where podcasts are kept: texts and sources (git or a backed-up folder) and the copy of recordings (a backed-up
  // folder or S3 storage). The same settings are the introduction at the first start (`first`) and a part of Settings.
  import { onMount } from 'svelte';
  import { open as pickFolder } from '@tauri-apps/plugin-dialog';
  import { openPath, openUrl } from '@tauri-apps/plugin-opener';
  import { cli, DOCS, type PlaceStatus, type RecordingsConfig } from './api';

  interface Props {
    /** The default folder for podcasts, or the suggested one until it is set. */
    place: string;
    isDefault: boolean;
    first?: boolean;
    onChoose: () => Promise<void>;
    onAccept: () => Promise<void>;
    onChanged?: () => void;
    onDone?: () => void;
  }
  let { place, isDefault, first = false, onChoose, onAccept, onChanged, onDone }: Props = $props();

  type Kind = 'folder' | 's3' | 'together' | 'none';
  let way = $state<'git' | 'one' | null>(null); // the answer to the first question of the introduction
  let texts = $state<PlaceStatus | null>(null);
  let textsMsg = $state('');
  let remote = $state('');
  let config = $state<RecordingsConfig | null>(null);
  let kind = $state<Kind>('none');
  let link = $state('');
  let s3 = $state({ endpoint: '', region: '', bucket: '', prefix: '', id: '', secret: '' });
  let msg = $state('');
  let ok = $state(false);
  let busy = $state(false);

  const text = (e: unknown) => String((e as Error).message ?? e);

  async function loadTexts() {
    if (!place) return;
    try { texts = await cli<PlaceStatus>(['workspace', 'place', place]); textsMsg = ''; }
    catch (e) { texts = null; textsMsg = text(e); }
  }
  $effect(() => { void place; loadTexts(); });

  function take(c: RecordingsConfig) {
    config = c;
    kind = c.kind ?? 'none';
    link = c.link ?? '';
    if (c.kind === 's3') s3 = { ...s3, endpoint: c.endpoint ?? '', region: c.region ?? '', bucket: c.bucket ?? '', prefix: c.prefix ?? '' };
  }
  onMount(async () => { try { take(await cli<RecordingsConfig>(['recordings', 'config'])); } catch (e) { msg = text(e); } });

  async function makeGit() {
    busy = true; textsMsg = '';
    try {
      if (!isDefault) await onAccept();
      texts = await cli<PlaceStatus>(['workspace', 'git', place, ...(remote.trim() ? ['--remote', remote.trim()] : [])]);
      remote = '';
      onChanged?.();
    } catch (e) { textsMsg = text(e); }
    finally { busy = false; }
  }

  /** Save the setting of recordings and check that the place works. */
  async function save(args: string[]) {
    busy = true; msg = ''; ok = false;
    try {
      take(await cli<RecordingsConfig>(['recordings', 'config', ...args, ...(link.trim() ? ['--link', link.trim()] : [])]));
      if (kind === 'folder' || kind === 's3') {
        await cli(['recordings', 'test']);
        ok = true; msg = 'Saved. A test file was written there and read back.';
      }
      onChanged?.();
    } catch (e) { msg = text(e); }
    finally { busy = false; }
  }

  async function chooseFolder() {
    const dir = await pickFolder({ directory: true, title: 'A backed-up folder for the copy of recordings', defaultPath: config?.path });
    if (typeof dir === 'string') { link = ''; await save(['--folder', dir]); }
    else if (config?.kind !== 'folder') kind = config?.kind ?? 'none';
  }

  async function choose(k: Kind) {
    kind = k; msg = ''; ok = false;
    if (k === 'folder' && config?.kind !== 'folder') await chooseFolder();
    if (k === 'together') await save(['--together']);
    if (k === 'none') await save(['--none']);
  }

  async function saveS3() {
    if (s3.id.trim() && s3.secret.trim()) {
      try { await cli(['recordings', 'set-keys'], undefined, `${s3.id.trim()}\n${s3.secret.trim()}\n`); s3.id = s3.secret = ''; }
      catch (e) { msg = text(e); return; }
    }
    const opt = (name: string, v: string) => (v.trim() ? [name, v.trim()] : []);
    await save(['--s3', ...opt('--endpoint', s3.endpoint), ...opt('--region', s3.region), ...opt('--bucket', s3.bucket), ...opt('--prefix', s3.prefix)]);
  }

  async function pickWay(w: 'git' | 'one') {
    way = w;
    if (w === 'one' && config?.kind !== 'together') await choose('together');
    if (w === 'git' && config?.kind === 'together') await choose('none');
  }

  async function finish() {
    if (!isDefault) await onAccept();
    onDone?.();
  }
  const oneFolderOnly = $derived(first && way === 'one');
</script>

<div class:first>
  {#if first}
    <div class="head"><h2>Where to keep your podcasts</h2><button onclick={onDone}>Later (in Settings)</button></div>
    <p>Texts and sources are your work, and recordings cost money. Choose where they are safe:</p>
    <div class="ways">
      <button class:active={way === 'git'} aria-pressed={way === 'git'} disabled={busy} onclick={() => pickWay('git')}><strong>Git and a backed-up place</strong>
        <span>Recommended. Texts and sources in a Git repository with versions, recordings copied to a backed-up folder (OneDrive, …) or S3 storage.</span></button>
      <button class:active={way === 'one'} aria-pressed={way === 'one'} disabled={busy} onclick={() => pickWay('one')}><strong>One backed-up folder</strong>
        <span>Without Git. Texts, sources and recordings together, for example in OneDrive.</span></button>
    </div>
  {:else}
    <h2>Where podcasts are kept</h2>
  {/if}

  {#if !first || way}
    <h3>{oneFolderOnly ? 'The backed-up folder' : 'Texts and sources'}</h3>
    <div class="row">
      <code>{place}</code>{#if !isDefault}<small>suggested, not set yet</small>{/if}
      <button disabled={busy} onclick={onChoose}>{isDefault ? 'Change…' : 'Choose…'}</button>
      {#if isDefault}<button onclick={() => openPath(place)}>Open folder</button>{:else}<button disabled={busy} onclick={onAccept}>Use this folder</button>{/if}
    </div>
    {#if texts?.kind === 'git' && !oneFolderOnly}
      {#if texts.remote}<p class="good">✓ Git repository, sent to {texts.remote_url}. Each podcast has Push… and Save a version….</p>
      {:else}
        <p class="warn">Git repository without a remote: versions work, but everything is only on this computer. Create an empty private repository, for example on GitHub, and write its address:</p>
        <form class="row" onsubmit={(e) => { e.preventDefault(); makeGit(); }}>
          <input bind:value={remote} aria-label="Address of the repository" placeholder="https://github.com/name/podcasts.git" /><button disabled={busy || !remote.trim()}>Connect</button></form>
      {/if}
    {:else if texts?.service}<p class="good">✓ In {texts.service}, which backs it up.</p>
    {:else if texts}
      <p class="warn">{texts.kind === 'git' ? 'Recordings are not part of the Git repository, so this folder does not back them up.' : 'Only on this computer.'}
        {#if oneFolderOnly}Choose a folder in OneDrive, Google Drive or Dropbox, or make sure that you back this one up yourself.
        {:else}Make it a Git repository, or choose a folder that is one or that is synchronised (OneDrive, …).{/if}</p>
      {#if !oneFolderOnly}<div class="row"><button disabled={busy} onclick={makeGit}>Make it a Git repository</button></div>{/if}
    {/if}
    {#if textsMsg}<p class="bad">{textsMsg}</p>{/if}
    <p><small>The default folder for your new podcasts, each in its own subfolder; another place can be picked for every new podcast. Changing it moves nothing.</small></p>

    {#if !oneFolderOnly}
      <h3>Backup of recordings</h3>
      <p><small>The backup holds <strong>all the parts</strong>: the episodes and every paid sentence they are made of, so that nothing is paid twice. It is updated after each
        generation and nothing is ever deleted there. It is for you, not for listening and not for sharing; the phone has its own folder with
        <strong>finished podcasts in ZIP</strong> (Settings → Phone app). The podcast's <code>recordings.json</code> says where they are.</small></p>
      <div class="kinds">
        <label><input type="radio" name="rec" checked={kind === 'folder'} disabled={busy} onclick={() => choose('folder')} /> Copy to a backed-up folder (OneDrive, Google Drive, a network drive…)</label>
        {#if kind === 'folder' && config?.kind === 'folder'}
          <div class="row sub"><code>{config.path}</code><button disabled={busy} onclick={chooseFolder}>Change…</button><button onclick={() => openPath(config!.path!)}>Open folder</button></div>
          <p class="sub {config.available ? config.service ? 'good' : '' : 'bad'}"><small>{config.available ? config.service ? `✓ In ${config.service}.` : 'Not recognised as synchronised: make sure that you back it up.' : 'The folder is not available now.'}</small></p>
        {/if}
        <label><input type="radio" name="rec" checked={kind === 's3'} disabled={busy} onclick={() => choose('s3')} /> Copy to S3 storage (Amazon S3, Cloudflare R2, Backblaze B2, your own server…)</label>
        {#if kind === 's3'}
          <form class="s3 sub" onsubmit={(e) => { e.preventDefault(); saveS3(); }}>
            <label>Address <input bind:value={s3.endpoint} placeholder="https://… (empty for Amazon S3)" /></label>
            <label>Region <input bind:value={s3.region} placeholder="eu-central-1, for R2 auto" /></label>
            <label>Bucket <input bind:value={s3.bucket} required /></label>
            <label>Folder in the bucket <input bind:value={s3.prefix} placeholder="optional" /></label>
            <label>Access key ID <input type="password" autocomplete="off" bind:value={s3.id} placeholder={config?.keys ? 'stored; paste to replace' : ''} /></label>
            <label>Secret key <input type="password" autocomplete="off" bind:value={s3.secret} placeholder={config?.keys ? 'stored; paste to replace' : ''} /></label>
            <button class="primary" disabled={busy || !s3.bucket.trim() || !(s3.endpoint.trim() || s3.region.trim())}>{busy ? 'Checking…' : 'Save and check'}</button>
            <small>The keys are stored only in the credential store of the operating system. They need to list, read and write objects of this bucket; podcastz never deletes there.</small>
          </form>
        {/if}
        <label class:off={texts?.kind === 'git' && !texts.service}><input type="radio" name="rec" checked={kind === 'together'} disabled={busy || (texts?.kind === 'git' && !texts.service)} onclick={() => choose('together')} />
          No copy needed, the folder with texts is backed up as a whole</label>
        <label><input type="radio" name="rec" checked={kind === 'none'} disabled={busy} onclick={() => choose('none')} /> No copy: recordings are only on this computer</label>
      </div>
      {#if config && (config.kind === 'folder' || config.kind === 's3') && kind === config.kind}
        <form class="row" onsubmit={(e) => { e.preventDefault(); save(config!.kind === 'folder' ? ['--folder', config!.path!] : ['--s3', '--endpoint', config!.endpoint!, '--region', config!.region!, '--bucket', config!.bucket!, ...(config!.prefix ? ['--prefix', config!.prefix] : [])]); }}>
          <input bind:value={link} aria-label="Web link to the recordings" placeholder="Web link to the place (optional), https://…" /><button disabled={busy || link.trim() === (config.link ?? '')}>Save the link</button></form>
        <p><small>The link is saved with the texts, also to Git: use one that opens only for you.</small></p>
      {/if}
      {#if msg}<p class={ok ? 'good' : 'bad'}>{ok ? '✓ ' : ''}{msg}</p>{/if}
    {/if}
    <div class="row">
      {#if first}<button class="primary" disabled={busy} onclick={finish}>Done</button>{/if}
      <button class="link" onclick={() => openUrl(DOCS.keeping)}>More about keeping podcasts safe</button>
    </div>
  {/if}
</div>

<style>
  .first { background: white; border: 1px solid #b6cdf5; border-radius: 8px; padding: 12px 16px; margin: 0 0 16px; }
  .head { display: flex; justify-content: space-between; align-items: center; }
  .head h2 { margin: 0; font-size: 18px; }
  h3 { margin: 16px 0 6px; font-size: 15px; }
  p { margin: 6px 0; }
  .ways { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  .ways button { display: flex; flex-direction: column; gap: 3px; text-align: left; padding: 10px 14px; white-space: normal; }
  .ways button.active { border-color: #1e4fa8; background: #eef3fc; }
  .ways span { font-size: 13px; color: #4b5563; }
  .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin: 6px 0; }
  .row input { flex: 1; min-width: 260px; }
  .kinds { display: grid; gap: 8px; font-size: 14px; }
  .sub { margin: 0 0 4px 24px; }
  .off { opacity: 0.5; }
  .s3 { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 12px; max-width: 760px; }
  .s3 label { display: grid; gap: 3px; font-size: 13px; color: #4b5563; }
  .s3 small { grid-column: 1 / -1; }
  .s3 button { justify-self: start; }
  input:not([type='radio']) { padding: 6px 8px; border: 1px solid #c7ccd6; border-radius: 6px; font: inherit; font-size: 14px; }
  button { padding: 6px 12px; border: 1px solid #c7ccd6; border-radius: 6px; background: white; cursor: pointer; font: inherit; font-size: 14px; }
  button.primary { background: #1e4fa8; border-color: #1e4fa8; color: white; }
  button.link { border: none; background: none; padding: 0 4px; color: #1e4fa8; text-decoration: underline; }
  button:disabled { opacity: 0.5; cursor: default; }
  .good { color: #1c6b3a; } .warn { color: #8a5a00; } .bad { color: #a12622; }
</style>
