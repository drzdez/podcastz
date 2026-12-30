<script lang="ts">
  // Where the podcast's scripts and sources are kept: git (save and push, versions as tags), a synchronised folder,
  // or only this computer; and the copy of its recordings. For a podcast of another project only the state is shown;
  // that project saves it itself.
  import { openUrl } from '@tauri-apps/plugin-opener';
  import { cli, DOCS, type RecordingsStatus, type StorageStatus } from './api';

  interface Props { project: string; cwd: string; title: string; external: boolean; owner?: string; reloadKey: number; busy: boolean;
    /** What the running task does, shown while recordings are copied. */
    step: string;
    onJob: (args: string[]) => Promise<string>; onCancel: () => void; onSettings: () => void }
  let { project, cwd, title, external, owner, reloadKey, busy, step, onJob, onCancel, onSettings }: Props = $props();

  let st = $state<StorageStatus | null>(null);
  let error = $state('');
  let done = $state('');
  let open = $state<'push' | 'version' | null>(null);
  let message = $state('');
  let name = $state('');
  let saving = $state(false);
  let rec = $state<RecordingsStatus | null>(null);
  let recError = $state('');
  let conflicts = $state(0);
  let copying = $state(false);
  let shown = '';

  async function load() {
    const p = project;
    try { const r = await cli<StorageStatus>(['storage', 'status', p], cwd); if (p === project) { st = r; if (!saving) error = ''; } }
    catch (e) { if (p === project) { st = null; error = String((e as Error).message ?? e); } }
  }
  $effect(() => {
    void reloadKey;
    if (project !== shown) { shown = project; st = null; open = null; done = ''; error = ''; rec = null; recError = ''; conflicts = 0; }
    load();
    loadRecordings();
  });

  async function loadRecordings() {
    const p = project;
    if (external) { rec = null; return; }
    try { const r = await cli<RecordingsStatus>(['recordings', 'status', p], cwd); if (p === project) rec = r; }
    catch (e) { if (p === project) { rec = null; if (!copying) recError = String((e as Error).message ?? e); } }
  }

  /** Copy to the place, or bring from it; `prefer` decides about recordings that differ on both sides. */
  async function copy(what: 'backup' | 'restore', prefer?: 'local' | 'copy') {
    copying = true; recError = ''; conflicts = 0;
    recError = await onJob(['recordings', what, project, ...(prefer ? ['--prefer', prefer] : [])]);
    copying = false; // the finished task reloads the state (reloadKey)
  }
  export function found(n: number) { conflicts = n; }

  function show(what: 'push' | 'version') {
    open = open === what ? null : what;
    done = ''; error = '';
    message = what === 'push' ? `${title}: update scripts and sources` : '';
    name = st?.next_version ?? '';
  }

  async function save() {
    if (!open || saving) return;
    saving = true; error = ''; done = '';
    const args = ['storage', open, project, ...(open === 'version' ? ['--name', name.trim()] : []), ...(message.trim() ? ['-m', message.trim()] : [])];
    try {
      const r = await cli<{ version?: string; pushed: boolean }>(args, cwd);
      done = `${r.version ? `Version ${r.version}` : 'Changes'} saved${r.pushed ? ' and pushed' : ' on this computer'}.`;
      open = null;
      await load();
    } catch (e) {
      const text = String((e as Error).message ?? e);
      await load(); // a commit may have succeeded even when the push did not
      error = text;
    } finally { saving = false; }
  }

  const size = (b: number) => (b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(b / 1e6))} MB`);
  const hasPlace = $derived(rec?.config.kind === 'folder' || rec?.config.kind === 's3');
  const files = $derived(st?.files ?? []);
  const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`;
  const summary = $derived.by(() => {
    if (!st || st.kind !== 'git') return '';
    const parts = [files.length ? `${plural(files.length, 'file')} changed` : 'all changes saved'];
    if (st.to_push) parts.push(st.ahead ? `${plural(st.ahead, 'commit')} not pushed yet` : 'not pushed yet');
    if (st.versions?.length) parts.push(`last version ${st.versions[0].name} (${new Date(st.versions[0].date).toLocaleDateString()})`);
    return parts.join(' · ');
  });
</script>

{#if st || error}
  <div class="storage">
    {#if st && external}
      <small>{#if st.kind === 'git'}Scripts and sources are versioned with {owner ?? 'the project they belong to'}.
        {:else if st.kind === 'synced'}Kept in {st.service}.{:else}Kept only on this computer, without versions or a backup.{/if}</small>
    {:else if st?.kind === 'synced'}
      <small>✓ Kept in {st.service}, which also backs it up. Nothing else is needed.</small>
    {:else if st?.kind === 'local'}
      <small>⚠ Scripts and sources are only on this computer. Keep them in a Git repository or in a synchronised folder such as OneDrive.</small>
      <button class="link" onclick={() => openUrl(DOCS.keeping)}>How</button>
    {:else if st?.ignored}
      <small>⚠ The repository ignores this podcast (.gitignore), so it is not versioned.</small>
    {:else if st}
      <div class="line">
        <small title={`${st.root}\nBranch: ${st.branch ?? 'none'}\nRemote: ${st.remote_url ?? 'none'}`}><strong>Git:</strong> {summary}</small>
        <button disabled={busy || saving || !st.branch || !(files.length || st.to_push)} class:active={open === 'push'} onclick={() => show('push')}>{st.remote ? 'Push…' : 'Save…'}</button>
        <button disabled={busy || saving || !st.branch} class:active={open === 'version'} onclick={() => show('version')}>Save a version…</button>
      </div>
      {#if !st.remote}<small>⚠ The repository has no remote, so everything is only on this computer.
        <button class="link" onclick={() => openUrl(DOCS.keeping)}>How to add one</button></small>{/if}
      {#if open}
        <form onsubmit={(e) => { e.preventDefault(); save(); }}>
          {#if open === 'version'}<label>Version <input class="name" bind:value={name} /></label>{/if}
          <label class="wide">What changed <input bind:value={message} placeholder={open === 'version' ? 'optional, for example Clearer introduction' : ''} /></label>
          <button class="primary" disabled={saving || (open === 'version' && !name.trim())}>{saving ? 'Saving…'
            : open === 'version' ? (st.remote ? 'Save and push the version' : 'Save the version') : st.remote ? 'Save and push' : 'Save'}</button>
        </form>
        {#if files.length}
          <ul>{#each files.slice(0, 200) as f}<li><span>{f.change}</span> <code>{f.path}</code></li>{/each}
            {#if files.length > 200}<li>and {files.length - 200} more</li>{/if}</ul>
        {/if}
        <small>{files.length ? 'Only these files are saved; other changes in the repository stay as they are.' : 'There are no unsaved changes.'}
          {#if st.remote}They go to {st.remote_url}, branch {st.branch}{#if st.ahead}, together with {plural(st.ahead, 'earlier commit')} not pushed yet{/if}.{/if}
          Recordings are not in Git.</small>
      {/if}
    {/if}
    {#if done && !files.length}<p class="done">✓ {done}</p>{/if}
    {#if error}<p class="warn">{error}</p>{/if}
    {#if rec && (rec.files || rec.missing.length)}
      <div class="line rec">
        {#if copying}<small>{step || 'Working…'}</small><button onclick={onCancel}>Cancel</button>
        {:else}
          <small><strong>Recordings:</strong>
            {#if rec.missing.length}{plural(rec.missing.length, 'episode')} not on this computer, kept in {rec.kept_in?.service ?? rec.kept_in?.bucket ?? rec.kept_in?.folder ?? 'another place'}
            {:else if rec.config.kind === 'together'}{size(rec.bytes)}, kept with the texts
            {:else if !hasPlace}⚠ {size(rec.bytes)}, only on this computer
            {:else if rec.pending}{plural(rec.pending, 'file')} ({size(rec.pending_bytes)}) not copied to {rec.config.label} yet
            {:else}✓ copied to {rec.config.label} ({size(rec.bytes)}){/if}</small>
          {#if rec.missing.length && hasPlace}<button disabled={busy} onclick={() => copy('restore')}>Get them</button>{/if}
          {#if hasPlace && rec.pending && !conflicts}<button disabled={busy} onclick={() => copy('backup')}>Copy now</button>{/if}
          {#if !hasPlace && rec.config.kind !== 'together'}<button onclick={onSettings}>Choose where to copy them…</button>{/if}
          {#if rec.kept_in?.link}<button class="link" onclick={() => openUrl(rec!.kept_in!.link!)}>Open the place</button>{/if}
        {/if}
      </div>
      {#if conflicts && !copying}
        <div class="line rec"><small>⚠ {plural(conflicts, 'recording')} {conflicts === 1 ? 'is' : 'are'} different in {rec.config.label}, probably made on another computer. Nothing was overwritten. Keep</small>
          <button disabled={busy} onclick={() => copy('restore', 'copy')}>those from {rec.config.label}</button>
          <button disabled={busy} onclick={() => copy('backup', 'local')}>those from this computer</button></div>
      {/if}
    {/if}
    {#if recError}<p class="warn">{recError}</p>{/if}
  </div>
{/if}

<style>
  .storage { margin: 0 0 14px; font-size: 14px; }
  .line { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .rec { margin-top: 6px; }
  form { display: flex; gap: 10px; align-items: end; margin: 10px 0 8px; flex-wrap: wrap; }
  label { display: grid; gap: 4px; font-size: 13px; color: #4b5563; }
  label.wide { flex: 1; min-width: 260px; }
  input { padding: 6px 8px; border: 1px solid #c7ccd6; border-radius: 6px; font: inherit; font-size: 14px; }
  input.name { width: 100px; }
  ul { max-height: 180px; overflow: auto; margin: 0 0 8px; padding: 8px 12px; list-style: none; background: white; border: 1px solid #e3e6ec; border-radius: 6px; font-size: 13px; }
  li span { display: inline-block; width: 62px; color: #6b7280; }
  p { margin: 6px 0 0; }
  .done { color: #1c6b3a; }
  .warn { color: #8a5a00; white-space: pre-wrap; }
  button { padding: 4px 10px; border: 1px solid #c7ccd6; border-radius: 6px; background: white; cursor: pointer; font: inherit; font-size: 13px; }
  button.active { border-color: #1e4fa8; background: #eef3fc; }
  button.primary { padding: 7px 12px; background: #1e4fa8; border-color: #1e4fa8; color: white; }
  button.link { padding: 0; border: none; background: none; color: #1e4fa8; text-decoration: underline; }
  button:disabled { opacity: 0.5; cursor: default; }
</style>
