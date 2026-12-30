<script lang="ts">
  // The podcast's sources: the curated list (approve / reject) and a reader for the files in sources/.
  // Text and Markdown are shown here; web pages open in the browser, downloaded documents (PDF, Word, ...)
  // in the system's default program, Markdown optionally in markdownz.
  import { openPath, openUrl, revealItemInDir } from '@tauri-apps/plugin-opener';
  import { cli, markdownzApp, openInMarkdownz, type Source, type SourceFile, type SourceList } from './api';
  import { renderMarkdown } from './markdown';

  interface Props {
    project: string; cwd: string; external: boolean; reloadKey: number;
    onAsk: (text: string) => void; onChanged: () => void;
  }
  let { project, cwd, external, reloadKey, onAsk, onChanged }: Props = $props();

  let list = $state<SourceList | null>(null);
  let error = $state('');
  let reading = $state<{ name: string; text: string; source: Source | null } | null>(null);
  let readError = $state('');
  let markdownz = $state<string | null>(null);

  const byName = $derived(new Map((list?.files ?? []).map((f) => [f.name, f])));
  const loose = $derived((list?.files ?? []).filter((f) => !f.source));
  const isWeb = (o?: string) => !!o && /^https?:\/\//i.test(o);
  const isMd = (name: string) => /\.(md|markdown)$/i.test(name);
  const fileOf = (name?: string) => (name ? byName.get(name.replace(/\\/g, '/')) : undefined);
  const size = (n: number) => n < 1024 ? `${n} B` : n < 1048576 ? `${Math.round(n / 1024)} kB` : `${(n / 1048576).toFixed(1)} MB`;

  async function load() {
    try {
      list = await cli<SourceList>(['source', 'list', project], cwd);
      error = '';
      // keep the open file up to date when the session edits it
      if (reading) await read(reading.name, reading.source, true);
    } catch (e) { list = null; error = String((e as Error).message ?? e); }
  }

  async function read(name: string, source: Source | null = null, quiet = false) {
    const f = fileOf(name);
    if (f && !f.text) { await openPath(f.path); return; }
    try {
      const r = await cli<{ file: string; text: string }>(['source', 'read', project, name], cwd);
      reading = { name: r.file, text: r.text, source };
      readError = '';
    } catch (e) {
      if (!quiet) { reading = null; readError = String((e as Error).message ?? e); }
    }
  }

  async function setStatus(s: Source, st: 'approved' | 'rejected') {
    await cli(['source', 'set', project, s.id, '--status', st], cwd);
    await load();
    onChanged();
  }

  async function mdz(name: string) {
    const f = fileOf(name);
    if (f) await mdzPath(f.path);
  }
  async function mdzPath(path: string) {
    try { await openInMarkdownz(path, project); } catch (e) { readError = String(e); }
  }
  async function open(path: string) {
    try { await openPath(path); } catch (e) { readError = String(e); }
  }
  async function reveal(path: string) {
    try { await revealItemInDir(path); } catch (e) { readError = String(e); }
  }

  /** Links in the reader: web links open in the browser, links to other files in sources/ open here. */
  function onReaderClick(e: MouseEvent) {
    const a = (e.target as HTMLElement).closest('a');
    if (!a) return;
    e.preventDefault();
    const href = a.getAttribute('href') ?? '';
    if (/^(https?|mailto):/i.test(href)) { openUrl(href); return; }
    const base = reading?.name.includes('/') ? reading.name.slice(0, reading.name.lastIndexOf('/') + 1) : '';
    const target = decodeURIComponent(href.split('#')[0]);
    const parts: string[] = [];
    for (const p of (base + target).split('/')) { if (p === '..') parts.pop(); else if (p && p !== '.') parts.push(p); }
    const name = parts.join('/');
    if (byName.has(name)) read(name);
  }

  $effect(() => { project; cwd; reloadKey; load(); });
  $effect(() => { markdownzApp().then((p) => (markdownz = p)).catch(() => (markdownz = null)); });
</script>

{#if error}<p class="error">{error}</p>{/if}

<div class="layout" class:open={!!reading}>
  <div class="list">
    {#each list?.sources ?? [] as s (s.id)}
      {@const text = fileOf(s.file)}
      {@const orig = fileOf(s.original)}
      <div class="source {s.status}" class:active={reading?.source?.id === s.id}>
        <div class="head">
          {#if text}<button class="title" onclick={() => read(text.name, s)} title="Read in the app">{s.title}</button>
          {:else if s.origin_text}<button class="title" onclick={() => read(s.id, s)} title="Read in the app">{s.title}</button>
          {:else}<strong>{s.title}</strong>{/if}
          <span class="status {s.status}">{s.status}</span>
        </div>
        <small>
          {#if isWeb(s.origin)}<a href={s.origin} onclick={(e) => { e.preventDefault(); openUrl(s.origin); }} title="Open in the browser">{s.origin}</a>
          {:else if s.origin_path}<a href={s.origin_path} onclick={(e) => { e.preventDefault(); open(s.origin_path!); }} title={s.origin_path}>{s.origin}</a>
          {:else}{s.origin}{/if}
          {s.note ? ' – ' + s.note : ''} · {s.kind ? s.kind + ' · ' : ''}by {s.added_by}
        </small>
        {#if s.summary}<details class="summary"><summary>Summary</summary>{s.summary}{#if s.topics?.length}<br /><small>Topics: {s.topics.join(', ')}</small>{/if}</details>{/if}
        <div class="actions">
          {#if text}<button onclick={() => read(text.name, s)}>Read</button>
          {:else if s.origin_text}<button onclick={() => read(s.id, s)}>Read</button>{/if}
          {#if s.origin_path}
            <button onclick={() => open(s.origin_path!)} title={s.origin_path}>{s.origin_dir ? 'Open folder' : 'Open file'}</button>
            {#if !s.origin_dir}<button onclick={() => reveal(s.origin_path!)} title="Show the file in its folder">Show in folder</button>{/if}
            {#if !s.origin_dir && markdownz && isMd(s.origin_path)}<button onclick={() => mdzPath(s.origin_path!)}>markdownz</button>{/if}
          {/if}
          {#if isWeb(s.origin)}<button onclick={() => openUrl(s.origin)} title={s.origin}>Web page</button>{/if}
          {#if orig}<button onclick={() => openPath(orig.path)} title={`sources/${orig.name} (${size(orig.size)})`}>Original {orig.ext}</button>{/if}
          {#if text && markdownz && isMd(text.name)}<button onclick={() => mdz(text.name)}>markdownz</button>{/if}
          {#if s.status !== 'approved'}<button onclick={() => setStatus(s, 'approved')}>Approve</button>{/if}
          {#if s.status !== 'rejected'}<button onclick={() => setStatus(s, 'rejected')}>Reject</button>{/if}
          {#if !external}<button onclick={() => onAsk(`Re-check source ${s.id} (${s.title}) and summarise what it adds.`)}>Re-check</button>{/if}
        </div>
      </div>
    {:else}
      <p><small>No sources listed yet.</small></p>
    {/each}

    {#if loose.length}
      <h4>Other files in sources/</h4>
      {#each loose as f (f.name)}
        <div class="file" class:active={reading?.name === f.name}>
          <button class="title" onclick={() => read(f.name)} title={f.text ? 'Read in the app' : 'Open in its program'}>{f.name}</button>
          <small>{size(f.size)}</small>
          {#if markdownz && isMd(f.name)}<button onclick={() => mdz(f.name)}>markdownz</button>{/if}
        </div>
      {/each}
    {/if}
    {#if list}<p><button onclick={() => openPath(list!.dir)}>Open the sources folder</button></p>{/if}
  </div>

  {#if reading}
    {@const f = fileOf(reading.name)}
    {@const path = f?.path ?? reading.source?.origin_path}
    <div class="reader">
      <div class="bar">
        <strong title={path}>{reading.source?.title ?? reading.name}</strong>
        {#if reading.source && isWeb(reading.source.origin)}<button onclick={() => openUrl(reading!.source!.origin)}>Web page</button>{/if}
        {#if path}<button onclick={() => open(path)}>Open in its program</button>
          <button onclick={() => reveal(path)}>Show in folder</button>{/if}
        {#if path && markdownz && isMd(path)}<button onclick={() => mdzPath(path)}>markdownz</button>{/if}
        <button onclick={() => (reading = null)} title="Close the reader">×</button>
      </div>
      <small class="path">{f ? `sources/${reading.name}` : (path ?? reading.name)}</small>
      <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
      <div class="doc" onclick={onReaderClick}>
        {#if isMd(reading.name)}{@html renderMarkdown(reading.text)}
        {:else}<pre>{reading.text}</pre>{/if}
      </div>
    </div>
  {/if}
</div>
{#if readError}<p class="error">{readError}</p>{/if}

<style>
  .layout { display: grid; grid-template-columns: 1fr; gap: 16px; align-items: start; }
  .layout.open { grid-template-columns: minmax(280px, 380px) 1fr; }
  .source, .file { background: white; border: 1px solid #e3e6ec; border-left: 3px solid #e3e6ec; border-radius: 6px; padding: 8px 10px; margin: 0 0 8px; }
  .source.approved { border-left-color: #0a7a3d; }
  .source.rejected { opacity: 0.55; }
  .source.active, .file.active { border-color: #1e4fa8; background: #eef3fc; }
  .head { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; }
  .status { font-size: 11px; padding: 1px 6px; border-radius: 8px; background: #eceef2; color: #6b7280; }
  .status.approved { background: #d7efe0; color: #0a7a3d; }
  .status.proposed { background: #fdecc8; color: #8a5a00; }
  small { color: #6b7280; word-break: break-word; }
  small a { color: #1e4fa8; }
  .actions { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 6px; }
  .actions button, .file button:not(.title) { font-size: 12px; padding: 3px 8px; }
  button.title { all: unset; cursor: pointer; font-weight: 600; color: #1d2330; }
  button.title:hover { text-decoration: underline; color: #1e4fa8; }
  .file { display: flex; gap: 8px; align-items: center; }
  .file button.title { flex: 1; font-weight: 500; word-break: break-all; }
  h4 { margin: 14px 0 6px; font-size: 13px; color: #4b5563; }
  .reader { position: sticky; top: calc(var(--top, 0px) + 8px); background: white; border: 1px solid #e3e6ec; border-radius: 8px; padding: 10px 16px; max-height: calc(100vh - var(--top, 0px) - 40px); display: flex; flex-direction: column; }
  .bar { display: flex; gap: 6px; align-items: center; }
  .bar strong { flex: 1; }
  .bar button { font-size: 12px; padding: 3px 8px; }
  .path { margin: 2px 0 8px; }
  .doc { overflow: auto; line-height: 1.55; padding-right: 6px; }
  .doc :global(h1) { font-size: 22px; } .doc :global(h2) { font-size: 18px; } .doc :global(h3) { font-size: 16px; }
  .doc :global(pre) { background: #f3f4f6; color: #1d2330; padding: 10px; border-radius: 6px; white-space: pre-wrap; max-height: none; }
  .doc :global(code) { background: #f3f4f6; padding: 0 3px; border-radius: 3px; }
  .doc :global(blockquote) { border-left: 3px solid #d9dde5; margin: 8px 0; padding: 0 12px; color: #4b5563; }
  .doc :global(table) { border-collapse: collapse; margin: 8px 0; }
  .doc :global(th), .doc :global(td) { border: 1px solid #e3e6ec; padding: 4px 8px; }
  .doc :global(a) { color: #1e4fa8; }
  .error { color: #b42318; }
  .summary { font-size: 14px; margin: 4px 0; }
  .summary summary { cursor: pointer; color: #4b5563; }
</style>
