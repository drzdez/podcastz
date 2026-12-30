<script lang="ts">
  // Start a new podcast: an own one (only a name; its folder is created in the default place, or in another one picked here),
  // or one made in another project, by a prompt for the AI session there.
  import { cli } from './api';

  interface Props {
    /** The place offered for own podcasts, and whether it is the default set by the user (otherwise a suggestion). */
    place: string;
    isDefault: boolean;
    /** Pick another folder; '' when cancelled. */
    onPlace: () => Promise<string>;
    onCreate: (title: string, place: string, makeDefault: boolean) => Promise<string>;
    onOpenFolder: () => void;
    onClose?: () => void;
  }
  let { place, isDefault, onPlace, onCreate, onOpenFolder, onClose }: Props = $props();

  let kind = $state<'own' | 'other' | null>(null);
  let title = $state('');
  let where = $state<'offered' | 'another'>('offered');
  let another = $state('');
  let makeDefault = $state(false);
  let otherTitle = $state('');
  let prompt = $state('');
  let msg = $state('');
  let copied = $state(false);
  let busy = $state(false);

  async function create() {
    if (!title.trim() || busy) return;
    busy = true; msg = '';
    // creating in the suggested place accepts it as the default
    try { msg = where === 'another' ? await onCreate(title.trim(), another, makeDefault) : await onCreate(title.trim(), place, !isDefault); }
    finally { busy = false; }
  }

  async function pick() {
    const dir = await onPlace();
    if (dir) { if (!another) makeDefault = !isDefault; another = dir; }
    where = another ? 'another' : 'offered';
  }

  $effect(() => {
    if (kind !== 'other') return;
    const args = ['handoff', '--prompt', ...(otherTitle.trim() ? ['--title', otherTitle.trim()] : [])];
    let current = true;
    const t = setTimeout(() => {
      cli<{ text: string }>(args).then((r) => { if (current) { prompt = r.text; copied = false; } })
        .catch((e) => (msg = String((e as Error).message ?? e)));
    }, prompt ? 250 : 0);
    return () => { current = false; clearTimeout(t); };
  });

  async function copy() {
    try { await navigator.clipboard.writeText(prompt); copied = true; }
    catch { msg = 'The text could not be copied; select it and press Ctrl+C.'; }
  }
</script>

<div class="new">
  <div class="head"><h2>Start a new podcast</h2>{#if onClose}<button onclick={onClose}>Close</button>{/if}</div>
  <div class="kinds">
    <button class:active={kind === 'own'} aria-pressed={kind === 'own'} onclick={() => { kind = 'own'; msg = ''; }}>
      <strong>My podcast</strong><span>For me, kept with my other podcasts.</span></button>
    <button class:active={kind === 'other'} aria-pressed={kind === 'other'} onclick={() => { kind = 'other'; msg = ''; }}>
      <strong>For another project or person</strong><span>Kept in their project; their AI session prepares it. I give them a prompt.</span></button>
  </div>

  {#if kind === 'own'}
    <form class="row" onsubmit={(e) => { e.preventDefault(); create(); }}>
      <!-- svelte-ignore a11y_autofocus -->
      <input bind:value={title} autofocus aria-label="Name of the podcast" placeholder="Name of the podcast, for example How DNS works" />
      <button class="primary" disabled={!title.trim() || !place || busy}>{busy ? 'Creating…' : 'Create'}</button>
    </form>
    <fieldset>
      <legend>Where to keep it</legend>
      <label><input type="radio" name="where" value="offered" bind:group={where} />
        <code>{place}</code> <small>{isDefault ? 'default place' : 'suggested; it becomes your default place'}</small></label>
      <div class="other">
        <label><input type="radio" name="where" value="another" checked={where === 'another'} onclick={(e) => { if (another) where = 'another'; else { e.preventDefault(); pick(); } }} />
          {#if another}<code>{another}</code>{:else}Another place…{/if}</label>
        {#if another}<button type="button" class="link" onclick={pick}>Change…</button>{/if}
      </div>
      {#if where === 'another'}<label class="sub"><input type="checkbox" bind:checked={makeDefault} /> Use it as the default place from now on</label>{/if}
    </fieldset>
    <p><small>The podcast gets its own subfolder there. In a folder used for the first time podcastz also adds its settings; your files stay as they are. The default place is in Settings.
      Recommended: a Git repository or a synchronised folder such as OneDrive, so that scripts and sources are not lost.
      Topic, length, language and sources are agreed with the AI session in the next step.</small></p>
  {:else if kind === 'other'}
    <div class="row"><input bind:value={otherTitle} aria-label="Name or topic" placeholder="Name or topic (optional)" /></div>
    <textarea readonly rows="13" value={prompt} aria-label="Prompt for the other AI session"></textarea>
    <div class="row">
      <button class="primary" disabled={!prompt} onclick={copy}>{copied ? '✓ Copied' : 'Copy the prompt'}</button>
      <small>Paste it into the AI session of that project, or send it to the person. When the scripts are ready on this computer, the session opens the podcast here;
        you can also <button class="link" onclick={onOpenFolder}>open its folder</button> yourself.</small>
    </div>
  {/if}
  {#if msg}<p class="warn">{msg}</p>{/if}
</div>

<style>
  .new { background: white; border: 1px solid #b6cdf5; border-radius: 8px; padding: 12px 16px; margin: 0 0 16px; }
  .head { display: flex; justify-content: space-between; align-items: center; }
  h2 { margin: 0 0 8px; font-size: 18px; }
  .kinds { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  .kinds button { display: flex; flex-direction: column; gap: 3px; text-align: left; padding: 10px 14px; }
  .kinds button.active { border-color: #1e4fa8; background: #eef3fc; }
  .kinds span { font-size: 13px; color: #4b5563; }
  .row { display: flex; gap: 10px; align-items: center; margin: 12px 0 0; }
  fieldset { border: none; padding: 0; margin: 12px 0 0; display: grid; gap: 6px; font-size: 14px; }
  legend { padding: 0; margin-bottom: 6px; font-weight: 600; }
  .other { display: flex; gap: 10px; align-items: center; }
  .sub { margin-left: 22px; }
  .row input { flex: 1; padding: 8px 10px; border: 1px solid #c7ccd6; border-radius: 6px; font-size: 14px; }
  textarea { width: 100%; box-sizing: border-box; margin-top: 10px; padding: 8px 10px; border: 1px solid #c7ccd6; border-radius: 6px; font-size: 13px; font-family: inherit; }
  p { margin: 8px 0 0; }
  .warn { color: #8a5a00; }
  button { padding: 6px 12px; border: 1px solid #c7ccd6; border-radius: 6px; background: white; cursor: pointer; white-space: nowrap; font: inherit; font-size: 14px; }
  .kinds button { white-space: normal; }
  button.primary { background: #1e4fa8; border-color: #1e4fa8; color: white; }
  button.link { padding: 0; border: none; background: none; color: #1e4fa8; text-decoration: underline; font-size: inherit; }
  button:disabled { opacity: 0.5; cursor: default; }
</style>
