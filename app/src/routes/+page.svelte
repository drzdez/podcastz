<script lang="ts">
  import { onMount } from 'svelte';
  import { open as pickFolder, save as pickTarget } from '@tauri-apps/plugin-dialog';
  import { openPath } from '@tauri-apps/plugin-opener';
  import { getVersion } from '@tauri-apps/api/app';
  import { homeDir, join } from '@tauri-apps/api/path';
  import { listen } from '@tauri-apps/api/event';
  import { check, type Update } from '@tauri-apps/plugin-updater';
  import { relaunch } from '@tauri-apps/plugin-process';
  import { getCurrentWindow, UserAttentionType } from '@tauri-apps/api/window';
  import {
    cli, job, cancelJob, audioUrl, setWorkspace, startupProject, openSession, keyStatus, keySet, keyDelete, getSetting, setSetting,
    rememberRecent, forgetRecent, projectStamp, type RecentEntry, type RepoInfo, type ProjectStamp,
    type WorkspaceStatus, type ProjectSummary, type Issue, type Source, type SourceList, type EpisodeView, type Estimate, type KeyStatus, type JobLine, type KeyCheck,
  } from '$lib/api';
  import NewPodcast from '$lib/NewPodcast.svelte';
  import Help from '$lib/Help.svelte';
  import Episodes from '$lib/Episodes.svelte';
  import Sources from '$lib/Sources.svelte';
  import Storage from '$lib/Storage.svelte';
  import Keeping from '$lib/Keeping.svelte';
  import Phone from '$lib/Phone.svelte';
  import Cover from '$lib/Cover.svelte';
  import Look from '$lib/Look.svelte';
  import VoiceSetup, { type Sample } from '$lib/VoiceSetup.svelte';
  import { shouldCheck, shouldOffer } from '$lib/update';
  import { RELEASES, releasesSince, itemHtml, type Release } from '$lib/releaseNotes';

  const STAGES = ['interview', 'research', 'script', 'review', 'ready'];

  let tab = $state<'workspace' | 'project' | 'settings' | 'help'>('workspace');
  let projectView = $state<'sources' | 'listen' | 'audio'>('audio');
  let openEpisode = $state<{ episode: string } | null>(null);
  let topHeight = $state(0);
  /** Show one episode's script (from the audio table). */
  function readScript(episode: string) {
    openEpisode = { episode }; projectView = 'listen';
    window.scrollTo(0, 0);
  }

  // updates and release notes (devstackz ADR 0002 and the release-notes requirement)
  let appVersion = $state('');
  let autoCheck = $state(true);
  let lastCheck = $state<number | null>(null);
  let skippedVersion = $state<string | null>(null);
  let checking = $state(false);
  let updateMsg = $state('');
  let available = $state<Update | null>(null);
  let installing = $state<string | null>(null);
  let whatsNew = $state<Release[]>([]);
  let keyChecks = $state<Record<string, KeyCheck>>({});
  let workspace = $state('');
  // where new podcasts of the user go unless they pick another folder; until it is set, a folder is suggested
  let defaultPlace = $state('');
  /** What stands beside the names in the list of podcasts. */
  let listShow = $state<'picture' | 'icon' | 'none'>('picture');
  let suggestedPlace = $state('');
  // the introduction about where podcasts are kept is offered once, until it is finished or put off
  let keepingAsked = $state(true);
  let storagePanel = $state<{ found: (n: number) => void } | null>(null);
  let client = $state('claude');
  let status = $state<WorkspaceStatus | null>(null);
  let error = $state('');
  let notice = $state('');

  let slug = $state<string | null>(null);
  // recently used workspaces and podcast folders (also those opened by other projects' AI sessions)
  let recent = $state<RecentEntry[]>([]);
  let recentMenu = $state(false);
  const recentPodcasts = $derived(recent.filter((e) => e.kind === 'podcast'));
  const recentWorkspaces = $derived(recent.filter((e) => e.kind === 'workspace'));
  // podcast folders outside the workspace: podcastz works on them but does not manage their storage
  let externals = $state<ProjectSummary[]>([]);
  let newOpen = $state(false);
  let loaded = $state(false);
  // scripts changed on disk (by the AI session or an editor) since the project was loaded
  interface EpisodeChange { episode: string; kind: 'changed' | 'new' | 'renumbered' | 'removed'; from?: string; lines: number[] }
  let scriptChange = $state<{ episodes: EpisodeChange[]; at: number } | null>(null);
  let changeDetails = $state(false);
  let reloadKey = $state(0);
  let stamp: ProjectStamp | null = null;
  let stampDir = '';
  // episodes as last confirmed by the user; the notice shows the net difference against them
  let confirmed: EpisodeView[] = [];
  let latest: EpisodeView[] = [];
  const changedLines = $derived(Object.fromEntries((scriptChange?.episodes ?? []).filter((c) => c.lines.length).map((c) => [c.episode, c.lines])));
  async function episodesOf(dir: string, cwd: string) {
    try { return (await cli<{ episodes: EpisodeView[] }>(['episodes', dir], cwd)).episodes; } catch { return null; }
  }
  function confirmChange() {
    scriptChange = null; changeDetails = false;
    confirmed = latest;
  }
  const lineKey = (l: { speaker: string; text: string }) => `${l.speaker}\u0000${l.text}`;
  const content = (e: EpisodeView) => JSON.stringify([e.title, e.chapters.map((c) => [c.title, c.first_line]), e.lines.map(lineKey)]);
  const nameOf = (episode: string) => episode.replace(/^\d+-/, '');
  /** What differs from the confirmed scripts: a new number with the same name is the same episode, renumbered. */
  function changesSince(old: EpisodeView[], now: EpisodeView[]): EpisodeChange[] {
    const gone = old.filter((o) => !now.some((e) => e.episode === o.episode));
    const out: EpisodeChange[] = [];
    for (const e of now) {
      const same = old.find((o) => o.episode === e.episode);
      const moved = same ? undefined : gone.find((o) => nameOf(o.episode) === nameOf(e.episode));
      if (moved) gone.splice(gone.indexOf(moved), 1);
      const base = same ?? moved;
      const known = new Set(base?.lines.map(lineKey));
      const lines = e.lines.filter((l) => !known.has(lineKey(l))).map((l) => l.index);
      if (!base) out.push({ episode: e.episode, kind: 'new', lines });
      else if (moved) out.push({ episode: e.episode, kind: 'renumbered', from: moved.episode, lines });
      else if (content(base) !== content(e)) out.push({ episode: e.episode, kind: 'changed', lines });
    }
    return [...out, ...gone.map((o) => ({ episode: o.episode, kind: 'removed' as const, lines: [] }))];
  }
  let issues = $state<Issue[]>([]);
  let sourceList = $state<Source[] | null>(null);
  async function loadSources() {
    if (!slug || !projCwd) return;
    try { sourceList = (await cli<SourceList>(['source', 'list', slug], projCwd)).sources; } catch { sourceList = null; }
  }
  let estimate = $state<Estimate | null>(null);
  let estimateError = $state('');
  let requestText = $state('');

  let keys = $state<KeyStatus | null>(null);
  let keyInput = $state<Record<string, string>>({});
  let keyMsg = $state<Record<string, string>>({});

  let jobId = $state<number | null>(null);
  let jobLog = $state<string[]>([]);
  let jobStep = $state('');
  let progress = $state<{ episode: string; line: number; lines: number } | null>(null);

  // slug holds the selected project's folder (workspace projects and folders elsewhere alike)
  const allProjects = $derived([...(status?.projects ?? []).map((p) => ({ ...p, external: false })), ...externals.map((p) => ({ ...p, external: true }))]);
  const project = $derived(allProjects.find((p) => p.dir === slug) ?? null);
  // `project` is a new object after every status refresh; the panels get this text, so they load again only for another podcast
  const projectDir = $derived(project?.dir ?? '');
  /** Where CLI commands for the selected project run: the workspace, or the folder itself for projects elsewhere. */
  const projCwd = $derived(project ? (project.external ? project.dir : status?.workspace ?? project.dir) : '');
  // each own podcast has its AI session, which runs in the podcast's folder
  const alive = (p: ProjectSummary | null) => !!p?.session && p.session.state !== 'ended';
  const sessionAlive = $derived(alive(project));

  let refreshing = false;
  async function refresh() {
    if (!workspace) { status = null; return; }
    if (refreshing) return; // never stack CLI calls when one is slow
    refreshing = true;
    try {
      status = await cli<WorkspaceStatus>(['workspace', 'status'], workspace);
      error = '';
    } catch (e) {
      status = null;
      const msg = String((e as Error).message ?? e);
      // "not a workspace" is shown as a notice with the button to fix it, not as an error
      error = msg.startsWith('Not inside a podcastz workspace') ? '' : msg;
    } finally {
      refreshing = false;
    }
  }

  async function loadProject() {
    if (!slug || !projCwd) return;
    const cwd = projCwd;
    loadSources();
    try { issues = (await cli<{ issues: Issue[] }>(['check', slug], cwd)).issues; } catch { issues = []; }
    try { estimate = await cli<Estimate>(['estimate', slug], cwd); estimateError = ''; }
    catch (e) { estimate = null; estimateError = String((e as Error).message ?? e); }
  }

  /** The default folder for own podcasts (Settings); a folder used for the first time is prepared after a confirmation. */
  async function choosePlace(): Promise<void> {
    const dir = await pickFolder({ directory: true, title: 'The folder for my podcasts', defaultPath: defaultPlace || undefined });
    if (typeof dir !== 'string') return;
    try {
      let place = dir;
      try { place = (await cli<WorkspaceStatus>(['workspace', 'status'], dir)).workspace; }
      catch (e) {
        if (!String((e as Error).message ?? e).startsWith('Not inside a podcastz workspace')) throw e;
        if (!confirm(`Keep your podcasts in this folder?\n\n${dir}\n\nEvery podcast gets its own subfolder. podcastz adds its settings here `
          + '(podcastz.workspace.json, .claude/settings.json, .gitignore entries for generated audio); your files stay as they are.')) return;
        place = await preparePlace(dir);
      }
      await useWorkspace(place);
      await setDefaultPlace(place);
    } catch (e) { notice = String((e as Error).message ?? e); }
  }

  /** The folder as a place for podcasts: the workspace it is in, or a new one (also when the folder does not exist yet). */
  async function preparePlace(dir: string): Promise<string> {
    try { return (await cli<WorkspaceStatus>(['workspace', 'status'], dir)).workspace; }
    catch { return (await cli<{ workspace: string }>(['workspace', 'init', dir])).workspace; }
  }

  /** Use the offered folder as the default place. */
  async function acceptPlace(): Promise<void> {
    try {
      const ws = await preparePlace(status?.workspace || suggestedPlace);
      await useWorkspace(ws);
      await setDefaultPlace(ws);
    } catch (e) { notice = String((e as Error).message ?? e); }
  }

  async function setDefaultPlace(dir: string) {
    defaultPlace = dir;
    await setSetting('defaultPlace', dir);
  }

  /** Let the user pick another folder for one new podcast; '' when cancelled. */
  async function pickPlace(): Promise<string> {
    const dir = await pickFolder({ directory: true, title: 'The folder for this podcast (it gets its own subfolder)' });
    return typeof dir === 'string' ? dir : '';
  }

  async function useWorkspace(dir: string) {
    workspace = dir;
    await setSetting('workspace', dir);
    await refresh();
    if (status) {
      notice = '';
      await setWorkspace(status.workspace);
      recent = await rememberRecent({ kind: 'workspace', dir: status.workspace, external: false, repo: status.repo ?? null,
        title: status.repo?.name ?? status.workspace.split(/[\\/]/).filter(Boolean).pop() ?? status.workspace });
    }
  }

  /** Tooltip text: what the podcast is and which project (repository) it belongs to. */
  function tip(title: string, dir: string, repo?: RepoInfo | null, extra = '') {
    return [title, extra, repo ? `Project: ${repo.name}${repo.about ? ' – ' + repo.about : ''}` : '', dir].filter(Boolean).join('\n');
  }

  async function openRecent(e: RecentEntry) {
    recentMenu = false;
    if (e.kind === 'workspace') { await useWorkspace(e.dir); tab = 'workspace'; }
    else await openProjectDir(e.dir);
  }

  const slugify = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');

  /** Create an own podcast from its name in the given place; returns what went wrong, or ''. */
  async function createPodcast(title: string, place: string, makeDefault: boolean): Promise<string> {
    try {
      const ws = await preparePlace(place);
      const name = slugify(title) || `podcast-${new Date().toISOString().slice(0, 10)}`;
      const r = await cli<{ dir: string }>(['new', name, '--title', title], ws);
      if (makeDefault) await setDefaultPlace(ws);
      status = await cli<WorkspaceStatus>(['workspace', 'status'], ws);
      await useWorkspace(ws);
      newOpen = false; notice = '';
      slug = r.dir; tab = 'project'; projectView = 'sources';
      return '';
    } catch (e) { return String((e as Error).message ?? e); }
  }

  /** The AI session of a podcast: show its window, or start it there (its conversation goes on when there is one). */
  async function session(p: ProjectSummary, focusOnly: boolean) {
    try {
      if (!focusOnly) await cli(['workspace', 'session', p.dir], p.dir); // enables the plugin in that folder
      const r = await openSession(p.dir, focusOnly, !!p.session?.resumable, client);
      notice = r === 'focused' ? 'Switched to the window of the AI session.'
        : `The AI session of "${p.title ?? p.slug}" started in a new window. Answer its questions there; sources and scripts appear here.`;
    } catch (e) { notice = String((e as Error).message ?? e); }
  }

  async function loadExternals() {
    const dirs = (await getSetting<string[]>('externalProjects')) ?? [];
    const found: ProjectSummary[] = [];
    for (const d of dirs) {
      try { found.push(await cli<ProjectSummary>(['info', d], d)); } catch { /* folder gone: keep it listed in settings only */ }
    }
    externals = found;
    loaded = true;
  }

  /** Open a podcast folder: one of the workspace's projects, or a folder elsewhere (remembered in the list). */
  async function openProjectDir(dir: string) {
    try {
      const info = await cli<ProjectSummary>(['info', dir], dir);
      const same = (a: string, b: string) => a.replace(/[\\/]+$/, '').toLowerCase() === b.replace(/[\\/]+$/, '').toLowerCase();
      const inWorkspace = status?.projects.find((p) => same(p.dir, info.dir));
      if (!inWorkspace) {
        const dirs = new Set((await getSetting<string[]>('externalProjects')) ?? []);
        dirs.add(info.dir);
        await setSetting('externalProjects', [...dirs]);
        await loadExternals();
      }
      slug = inWorkspace?.dir ?? info.dir; tab = 'project'; projectView = 'audio';
      notice = '';
    } catch (e) { notice = `Not a podcastz project folder (${dir}): ${(e as Error).message ?? e}`; }
  }

  async function addExternal() {
    const dir = await pickFolder({ directory: true, title: 'A podcast folder (with podcast.json)' });
    if (typeof dir === 'string') await openProjectDir(dir);
  }

  async function removeExternal(dir: string) {
    const dirs = ((await getSetting<string[]>('externalProjects')) ?? []).filter((d) => d !== dir);
    await setSetting('externalProjects', dirs);
    if (slug === dir) { slug = null; tab = 'workspace'; }
    await loadExternals();
  }

  /** Notice script and source changes made outside the app: reload the views and say what changed. */
  let watching = false;
  async function watchProject() {
    const dir = project?.dir;
    if (!dir || watching) return;
    watching = true;
    try {
      const next = await projectStamp(dir);
      if (stampDir !== dir || !stamp) {
        stamp = next; stampDir = dir; scriptChange = null; changeDetails = false;
        latest = (await episodesOf(dir, projCwd)) ?? [];
        confirmed = latest;
        return;
      }
      const before = stamp.scripts, now = next.scripts;
      const scriptsChanged = Object.keys({ ...before, ...now }).some((f) => before[f]?.[0] !== now[f]?.[0] || before[f]?.[1] !== now[f]?.[1]);
      const sourcesChanged = next.sources !== stamp.sources;
      stamp = next;
      if (scriptsChanged) {
        const eps = await episodesOf(dir, projCwd);
        if (eps) {
          latest = eps;
          const episodes = changesSince(confirmed, eps);
          scriptChange = episodes.length ? { episodes, at: Date.now() } : null;
        }
        reloadKey++;
        await loadProject();
        if (scriptChange && !document.hasFocus()) getCurrentWindow().requestUserAttention(UserAttentionType.Informational).catch(() => {});
      } else if (sourcesChanged) {
        reloadKey++;
        await loadSources();
        await refresh();
      }
    } catch { /* folder gone or busy: try again on the next tick */ } finally { watching = false; }
  }

  /** The notice in one sentence, e.g. "2 episodes changed, 1 new". */
  const changeSummary = $derived.by(() => {
    const n = (k: EpisodeChange['kind']) => scriptChange?.episodes.filter((c) => c.kind === k).length ?? 0;
    const parts = (['changed', 'new', 'renumbered', 'removed'] as const).filter(n).map((k) => `${n(k)} ${k}`);
    return parts.join(', ');
  });
  const checkErrors = $derived(project?.episodes ? issues.filter((i) => i.level === 'error').length : 0); // nothing to check before the first script
  /** Episodes whose audio is missing or older than the script. */
  const audioToDo = $derived(estimate?.episodes.filter((e) => e.status !== 'current') ?? []);
  const faulty = $derived(estimate?.episodes.reduce((n, e) => n + e.faulty, 0) ?? 0);
  const usdFaulty = $derived(estimate?.episodes.reduce((n, e) => n + e.usd_faulty, 0) ?? 0);
  const unchecked = $derived(estimate?.episodes.reduce((n, e) => n + e.unchecked, 0) ?? 0);
  const price = (usd: number) => (usd < 0.01 ? 'less than $0.01' : `about $${usd.toFixed(2)}`);
  /** What the audio still needs, in words; one button does it all. */
  const work = $derived.by(() => {
    if (!estimate) return [];
    const lines = estimate.episodes.reduce((n, e) => n + e.lines_to_generate, 0);
    return [
      faulty && `generate ${plural(faulty, 'line')} with missing words again (${price(usdFaulty)})`,
      lines && `generate ${plural(lines, 'missing or changed line')} (${price(estimate.usd_to_generate)})`,
      audioToDo.length && `assemble ${plural(audioToDo.length, 'episode')} (free)`,
      unchecked && `check ${plural(unchecked, 'recorded line')} for missing words (free)`,
    ].filter((x): x is string => !!x);
  });
  /** Do everything also repairs lines until no words are missing (at most three recordings of a line). */
  let repair = $state(true);
  const maxUsd = $derived(Math.max(0.01, Math.ceil((estimate?.usd_complete_max ?? 0) * 100) / 100).toFixed(2));
  const workUsd = $derived(usdFaulty + (estimate?.usd_to_generate ?? 0));
  function doEverything() {
    runJob(['build', slug!, '--complete', ...(repair ? ['--repair'] : []), '--yes'], `This will:\n${work.map((w) => `• ${w}`).join('\n')}\n\n`
      + (estimate!.check_ready ? '' : `It also downloads the speech recognition model for the check (${Math.round(estimate!.check_download / 1e6)} MB, once).\n\n`)
      + (repair && estimate!.usd_complete_max
        ? `Lines that still miss words are repaired, also those found on the way.\n\nPrice in total: ${workUsd ? price(workUsd) : 'nothing if all is well'}, at most $${maxUsd}. Start?`
        : workUsd ? `Price in total: ${price(workUsd)}. Start?` : 'It costs nothing. Start?'));
  }
  /** Samples recorded since the podcast was opened, newest first, to compare models and voices. */
  let samples = $state<(Sample & { project: string })[]>([]);
  async function addSample(l: JobLine) {
    try {
      const url = `${await audioUrl(String(l.file), slug!)}?v=${Date.now()}`;
      const label = `${l.episode}, ${l.model}: ${Object.values(l.voices as Record<string, string>).join(', ')}`;
      // the same episode and model is the same file, recorded over
      samples = [{ label, url, project: slug! }, ...samples.filter((x) => x.url.split('?')[0] !== url.split('?')[0])].slice(0, 6);
    } catch (e) { jobLog = [...jobLog, String(e)]; }
  }
  function redoLine(episode: string, line: { index: number; text: string; usd?: number }) {
    runJob(['redo', slug!, '-e', episode.slice(0, 2), '--line', String(line.index), '--yes'],
      `Make a new recording of this line for ${price(line.usd ?? 0)}?\n\n${line.text}`);
  }
  function showView(view: typeof projectView) {
    projectView = view;
    window.scrollTo(0, 0);
  }
  // state of each tab's page: a color and a symbol, with the reason in the tooltip
  interface TabState { tone: 'ok' | 'todo' | 'bad' | 'busy' | 'none'; mark: string; tip: string }
  const plural = (n: number, what: string) => `${n} ${what}${n === 1 ? '' : 's'}`;
  const sourcesState = $derived.by((): TabState => {
    if (!sourceList) return { tone: 'none', mark: '–', tip: 'The sources are not loaded' };
    const n = (st: Source['status']) => sourceList!.filter((x) => x.status === st).length;
    if (n('proposed')) return { tone: 'todo', mark: `● ${n('proposed')}`, tip: `${plural(n('proposed'), 'source')} to approve or reject` };
    if (!n('approved')) return { tone: 'none', mark: '○', tip: 'No approved sources yet' };
    return { tone: 'ok', mark: '✓', tip: `${plural(n('approved'), 'source')} approved, none waiting for you` };
  });
  const scriptState = $derived.by((): TabState => {
    if (checkErrors) return { tone: 'bad', mark: `✕ ${checkErrors}`, tip: `The check found ${plural(checkErrors, 'error')}` };
    if (scriptChange) return { tone: 'todo', mark: `● ${scriptChange.episodes.length}`, tip: `Scripts updated: ${changeSummary}` };
    if (!project?.episodes) return { tone: 'none', mark: '○', tip: 'No scripts yet' };
    return { tone: 'ok', mark: '✓', tip: 'The check found no errors and nothing changed since you last confirmed' };
  });
  const audioState = $derived.by((): TabState => {
    if (jobId !== null) return { tone: 'busy', mark: '…', tip: 'An audio task is running' };
    if (!estimate) return estimateError && project?.episodes ? { tone: 'bad', mark: '✕', tip: estimateError } : { tone: 'none', mark: '○', tip: 'No audio yet' };
    if (!estimate.episodes.length) return { tone: 'none', mark: '○', tip: 'No episodes yet' };
    if (faulty) return { tone: 'bad', mark: `✕ ${faulty}`, tip: `${plural(faulty, 'line')} with missing words in the recording` };
    if (audioToDo.length) return { tone: 'todo', mark: `⟳ ${audioToDo.length}`, tip: `${plural(audioToDo.length, 'episode')} without current audio` };
    return { tone: 'ok', mark: '✓', tip: 'The audio of all episodes is current' };
  });

  async function ask(text: string) {
    if (!text.trim() || !status || !project || project.external) return;
    await cli(['request', 'add', '--text', text.trim(), '--project', project.slug], status.workspace);
    requestText = '';
    await refresh();
    notice = sessionAlive ? 'Request left for the AI session of this podcast. It sees it with your next message there.'
      : 'Request left for the AI session of this podcast. It gets it when you start it.';
  }

  async function exportForPhone() {
    if (!project) return;
    const file = await pickTarget({ title: 'Export for phone', defaultPath: `${project.slug}.podcast.zip`, filters: [{ name: 'Podcast package', extensions: ['zip'] }] });
    if (file) runJob(['pack', slug!, '--out', file]);
  }

  /** A finished episode shows as current at once; the exact numbers come from the estimate after the whole task. */
  function episodeDone(name: string, seconds: number) {
    const row = estimate?.episodes.find((e) => e.episode === name);
    if (!estimate || !row) return;
    estimate.to_generate -= row.to_generate;
    estimate.usd_to_generate = estimate.to_generate > 0 ? Math.max(0, estimate.usd_to_generate - row.usd_to_generate) : 0;
    Object.assign(row, { status: 'current', to_generate: 0, lines_to_generate: 0, usd_to_generate: 0 });
    if (seconds) row.audio_min = Math.round(seconds / 6) / 10;
  }

  /** Run a long CLI task; returns its last error, or ''. */
  async function runJob(args: string[], confirmText?: string): Promise<string> {
    if (!projCwd || jobId !== null) return 'Another task is running.';
    if (confirmText && !confirm(confirmText)) return '';
    let failure = '';
    jobLog = []; progress = null; jobStep = '';
    const left: Record<string, number> = {};
    const code = await job(args, projCwd, (l: JobLine) => {
      if (l.event === 'progress' || l.event === 'checking') {
        progress = l as any;
        jobStep = l.event === 'checking' ? 'checking the recording' : '';
      } else if (l.event === 'download') jobStep = `downloading the speech recognition model: ${l.percent} %`;
      else if (l.event === 'faulty') {
        left[String(l.episode)] = (left[String(l.episode)] ?? 0) + 1;
        jobLog = [...jobLog, `${l.episode} line ${l.line}: the recording leaves out “${l.missing}”`];
      }
      else if (l.event === 'verified') jobLog = [...jobLog, `Checked ${l.lines} lines, ${l.faulty} with missing words`];
      else if (l.event === 'episode') {
        jobLog = [...jobLog, `${l.episode}: ${l.file ? 'done' : 'segments missing'}`];
        if (l.file && args[0] === 'build') {
          episodeDone(String(l.episode), Number(l.seconds) || 0);
          const row = args.includes('--complete') && estimate?.episodes.find((e) => e.episode === l.episode);
          if (row) Object.assign(row, { faulty: left[row.episode] ?? 0, usd_faulty: left[row.episode] ? row.usd_faulty : 0, unchecked: 0 });
        }
        if (progress?.episode === l.episode) progress = null;
      }
      else if (l.event === 'done') jobLog = [...jobLog, `Finished: ${l.chars_sent} characters, ~$${l.usd}`];
      else if (l.event === 'packed') jobLog = [...jobLog, `Ready for the phone: ${l.file} (${((l.bytes as number) / 1e6).toFixed(1)} MB, ${plural((l.episodes as string[]).length, 'episode')}). Copy it to the phone, for example over a synced folder, and open it in the podcastz app there.`,
        ...((l.missing as string[]).length ? [`Left out, no audio yet: ${(l.missing as string[]).join(', ')}`] : [])];
      else if (l.event === 'phone') jobLog = [...jobLog, l.changed ? `Saved for the phone: ${l.file} (${((l.bytes as number) / 1e6).toFixed(1)} MB)` : 'The phone folder has these recordings already.'];
      else if (l.event === 'published') jobLog = [...jobLog, `Published to ${l.target} (${(l.copied as string[]).length} files)`];
      else if (l.event === 'copying') jobStep = `${l.what} recordings ${l.file}/${l.files}`;
      else if (l.event === 'backup' || l.event === 'restored') {
        jobLog = [...jobLog, `${l.copied} recordings ${l.event === 'backup' ? 'copied to' : 'brought from'} ${l.place}`];
        storagePanel?.found((l.conflicts as string[]).length);
      }
      else if (l.event === 'error') { failure = String(l.message); jobLog = [...jobLog, `Error ${l.episode ?? ''}: ${l.message}`]; }
      else if (l.event === 'sample') { jobLog = [...jobLog, `Sample ready (${l.chars_per_hour} chars/hour)`]; addSample(l); }
      else if (l.event === 'log' && l.message) jobLog = [...jobLog, String(l.message)];
    }, (id) => (jobId = id));
    jobId = null; progress = null; jobStep = '';
    jobLog = [...jobLog, `exit code ${code}`];
    reloadKey++;
    await loadProject();
    await refresh();
    return failure;
  }

  async function loadKeys() {
    try { keys = await keyStatus(); } catch (e) { error = String((e as Error).message ?? e); }
  }

  async function saveKey(provider: string) {
    const value = keyInput[provider]?.trim();
    if (!value) return;
    try {
      await keySet(provider, value);
      keyInput[provider] = '';
      keyMsg[provider] = 'saved';
      await loadKeys();
      await testKey(provider); // verify on save (no cost)
    } catch (e) { keyMsg[provider] = String((e as Error).message ?? e); }
  }

  async function testKey(provider: string) {
    keyMsg[provider] = 'checking…';
    let result: KeyCheck;
    try {
      const r = await cli<{ ok: boolean; message: string }>(['key', 'test', provider]);
      result = { ok: r.ok, message: r.message, at: Date.now() };
    } catch (e) {
      result = { ok: false, message: String((e as Error).message ?? e), at: Date.now() };
    }
    keyMsg[provider] = '';
    keyChecks = { ...keyChecks, [provider]: result };
    await setSetting('keyChecks', keyChecks);
  }

  async function deleteKey(provider: string) {
    await keyDelete(provider);
    keyMsg[provider] = 'deleted from the credential store';
    const { [provider]: _, ...rest } = keyChecks;
    keyChecks = rest;
    await setSetting('keyChecks', keyChecks);
    await loadKeys();
  }

  async function checkForUpdates(manual: boolean) {
    if (checking) return;
    checking = true;
    updateMsg = manual ? 'Checking…' : '';
    lastCheck = Date.now();
    await setSetting('lastUpdateCheck', lastCheck);
    try {
      const u = await check();
      if (u && shouldOffer(appVersion, u.version, manual ? null : skippedVersion)) {
        available = u;
        updateMsg = `podcastz ${u.version} is available.`;
      } else if (manual) {
        updateMsg = `podcastz ${appVersion} is up to date.`;
      }
    } catch (e) {
      // automatic checks stay quiet (offline, or no release published yet)
      const msg = String(e);
      if (manual) updateMsg = /404|Not Found|valid release JSON/i.test(msg)
        ? 'No release with automatic updates has been published yet.'
        : /platform/i.test(msg) ? 'A newer version is out, but its installer for this system is not ready yet. Try again later.'
        : `Cannot check for updates: ${msg}`;
    } finally {
      checking = false;
    }
  }

  async function installUpdate() {
    if (!available || jobId !== null) return;
    installing = 'Downloading…';
    try {
      let total = 0, done = 0;
      await available.downloadAndInstall((ev) => {
        if (ev.event === 'Started') total = ev.data.contentLength ?? 0;
        else if (ev.event === 'Progress') {
          done += ev.data.chunkLength;
          installing = total ? `Downloading… ${Math.round((done / total) * 100)} %` : 'Downloading…';
        } else if (ev.event === 'Finished') installing = 'Installing…';
      });
      await relaunch();
    } catch (e) {
      installing = null;
      updateMsg = `Update failed: ${e}`;
    }
  }

  async function skipUpdate() {
    if (!available) return;
    skippedVersion = available.version;
    await setSetting('skippedVersion', skippedVersion);
    available = null;
  }

  async function setAutoCheck(on: boolean) {
    autoCheck = on;
    await setSetting('checkUpdates', on);
  }

  async function closeWhatsNew() {
    whatsNew = [];
    await setSetting('lastSeenVersion', appVersion);
  }

  onMount(() => {
    (async () => {
      appVersion = await getVersion();
      autoCheck = (await getSetting<boolean>('checkUpdates')) ?? true;
      lastCheck = await getSetting<number>('lastUpdateCheck');
      skippedVersion = await getSetting('skippedVersion');
      keyChecks = (await getSetting<Record<string, KeyCheck>>('keyChecks')) ?? {};
      // release notes once per version, after an install or an update
      whatsNew = releasesSince(RELEASES, await getSetting('lastSeenVersion'), appVersion);
      if (autoCheck && shouldCheck(lastCheck, Date.now())) checkForUpdates(false);
    })();
    (async () => {
      recent = (await getSetting<RecentEntry[]>('recent')) ?? [];
      client = (await getSetting('client')) ?? 'claude';
      defaultPlace = (await getSetting<string>('defaultPlace')) ?? '';
      listShow = (await getSetting<'picture' | 'icon' | 'none'>('listShow')) ?? 'picture';
      keepingAsked = (await getSetting<boolean>('keepingAsked')) ?? false;
      suggestedPlace = await join(await homeDir(), 'Podcasts');
      const ws = (await getSetting<string>('workspace')) || defaultPlace;
      if (ws) await useWorkspace(ws);
      // `podcastz open <folder>` / `podcastz-app <folder>`: show that podcast
      const start = await startupProject();
      if (start) await openProjectDir(start);
    })();
    const unlistenOpen = listen<string>('open-project', (e) => openProjectDir(e.payload));
    loadKeys();
    loadExternals();
    const timer = setInterval(() => { if (jobId === null) refresh(); }, 3000);
    const watcher = setInterval(watchProject, 2000);
    return () => { clearInterval(timer); clearInterval(watcher); unlistenOpen.then((f) => f()); };
  });

  $effect(() => { if (tab === 'project' && slug) loadProject(); });
  // every podcast opened (from the list, the history, `podcastz open` or another session) goes to the history
  let lastRemembered = '';
  $effect(() => {
    const p = project;
    if (!p || p.dir === lastRemembered) return;
    lastRemembered = p.dir;
    rememberRecent({ kind: 'podcast', dir: p.dir, title: p.title ?? p.slug, external: p.external, repo: p.repo ?? null })
      .then((r) => (recent = r));
  });
</script>

{#snippet named(p: (typeof allProjects)[number] | ProjectSummary)}
  <div class="named">
    {#if listShow !== 'none'}<Cover dir={p.dir} look={p.look} show={listShow} size={listShow === 'picture' ? 64 : 44} />{/if}
    <div><strong>{p.title ?? p.slug}</strong>{#if 'external' in p && p.external} <span class="badge other">{p.repo?.name ?? 'other project'}</span>{/if}
      {#if p.look.description}<br /><small>{p.look.description}</small>{/if}
      <br /><small>{'external' in p && p.external ? p.repo?.about || p.dir : `${p.slug} · ${p.language ?? 'language not set'}`}</small></div>
  </div>
{/snippet}

<main style="--top: {topHeight}px">
  <div class="topbar" bind:offsetHeight={topHeight}>
  <header>
    <h1>podcastz</h1>
    <nav>
      <button class:active={tab === 'workspace'} onclick={() => (tab = 'workspace')}>Podcasts</button>
      <button class:active={tab === 'project'} disabled={!slug} onclick={() => (tab = 'project')}
        title={project ? tip(project.title ?? project.slug, project.dir, project.repo, project.external ? 'Podcast of another project' : 'Own podcast') : ''}>
        {project?.slug ?? 'Project'}{#if scriptChange}<span class="dot" title="The script changed">●</span>{/if}
      </button>
      <div class="recentmenu">
        <button class:active={recentMenu} disabled={!recentPodcasts.length} onclick={() => (recentMenu = !recentMenu)}>Recent ▾</button>
        {#if recentMenu}
          <div class="dropdown" role="menu">
            {#each recentPodcasts as e (e.dir)}
              <button role="menuitem" onclick={() => openRecent(e)}
                title={tip(e.title, e.dir, e.repo, e.external ? 'Podcast of another project' : 'Own podcast')}>
                <strong>{e.title}</strong>
                <span class="badge" class:other={e.external}>{e.external ? (e.repo?.name ?? 'other project') : 'own'}</span>
              </button>
            {/each}
          </div>
        {/if}
      </div>
      <button class:active={tab === 'settings'} onclick={() => { tab = 'settings'; loadKeys(); }}>Settings</button>
      <button class:active={tab === 'help'} onclick={() => { tab = 'help'; loadKeys(); }}>Help</button>
    </nav>
    {#if tab === 'project' && project?.external}
      <div class="session" title={tip(project.title ?? project.slug, project.dir, project.repo)}>
        Belongs to <strong>{project.repo?.name ?? 'another project'}</strong>; its AI session keeps the scripts
      </div>
    {:else if tab === 'project' && project}
      <div class="session" class:alive={sessionAlive} title={`The AI session of this podcast runs in ${project.dir}`}>
        AI session: {project.session ? project.session.state : 'not started'}
        {#if sessionAlive}<button onclick={() => session(project!, true)}>Show</button>{/if}
        <button onclick={() => session(project!, false)}>{project.session?.resumable ? 'Continue' : 'Start'}</button>
      </div>
    {/if}
  </header>
  {#if tab === 'project' && project}
    <div class="subnav">
      {#each [['sources', 'Sources', sourcesState], ['listen', 'Script and player', scriptState], ['audio', 'Audio', audioState]] as const as [view, label, st] (view)}
        <button class:active={projectView === view} aria-current={projectView === view} title={st.tip} onclick={() => showView(view)}>
          {label} <span class="mark {st.tone}">{st.mark}</span>
        </button>
      {/each}
    </div>
  {/if}
  </div>

  {#if available}
    <div class="banner">
      <div>
        <strong>podcastz {available.version} is available</strong> <small>(you have {appVersion})</small>
        {#if available.body}<details><summary>What's new</summary><pre class="notes">{available.body}</pre></details>{/if}
      </div>
      {#if installing}
        <span>{installing}</span>
      {:else}
        <button disabled={jobId !== null} title={jobId !== null ? 'Wait until the audio task finishes' : ''}
          onclick={installUpdate}>Install and restart</button>
        <button onclick={skipUpdate}>Skip this version</button>
        <button onclick={() => (available = null)}>Later</button>
      {/if}
    </div>
  {/if}

  {#if whatsNew.length}
    <div class="overlay" role="presentation">
      <div class="dialog" role="dialog" aria-modal="true" aria-label="What's new">
        <h2>{whatsNew.length === 1 && whatsNew[0].version === appVersion ? `What's new in podcastz ${appVersion}` : `podcastz updated to ${appVersion}`}</h2>
        {#each whatsNew as r}
          {#if whatsNew.length > 1}<h4>{r.version} <small>{r.date}</small></h4>{/if}
          <ul>{#each r.items as i}<li>{@html itemHtml(i)}</li>{/each}</ul>
        {/each}
        <p><small>Release notes stay available in Help.</small></p>
        <button onclick={closeWhatsNew}>OK</button>
      </div>
    </div>
  {/if}

  {#if error}<p class="error">{error}</p>{/if}
  {#if notice}<p class="notice">{notice}</p>{/if}

  {#if tab === 'workspace'}
    <section>
      {#if !keepingAsked && suggestedPlace && !newOpen}
        <Keeping first place={defaultPlace || status?.workspace || suggestedPlace} isDefault={!!defaultPlace} onChoose={choosePlace} onAccept={acceptPlace}
          onDone={async () => { keepingAsked = true; await setSetting('keepingAsked', true); }} />
      {/if}
      {#if newOpen || (loaded && !status?.projects.length && !externals.length)}
        <NewPodcast place={defaultPlace || status?.workspace || suggestedPlace} isDefault={!!defaultPlace} onPlace={pickPlace} onCreate={createPodcast} onOpenFolder={addExternal}
          onClose={newOpen ? () => (newOpen = false) : undefined} />
      {:else}
        <div class="row"><button class="primary start" onclick={() => (newOpen = true)}>+ Start a new podcast</button></div>
      {/if}
      {#if recent.length}
        <div class="history">
          <small>Recent:</small>
          {#each recent as e (e.dir)}
            <span class="chip" class:current={e.dir === status?.workspace || e.dir === slug}>
              <button onclick={() => openRecent(e)}
                title={tip(e.title, e.dir, e.repo, e.kind === 'workspace' ? 'Podcast projects folder' : e.external ? 'Podcast of another project' : 'Own podcast')}>
                {e.kind === 'workspace' ? '📁' : '🎧'} {e.title}
                {#if e.kind === 'podcast'}<span class="badge" class:other={e.external}>{e.external ? (e.repo?.name ?? 'other project') : 'own'}</span>{/if}
              </button>
              <button class="x" title="Remove from the history" onclick={async () => (recent = await forgetRecent(e.dir))}>×</button>
            </span>
          {/each}
        </div>
      {/if}
      <h3>My podcasts</h3>
      {#if !status}
        <p><small>They are all kept in one folder of your choice, for example a repository.</small></p>
        <button onclick={choosePlace}>Choose the folder with my podcasts…</button>
      {:else}
        <p class="place"><small>Kept in <code>{status.projects_dir}</code>, one subfolder each.</small>
          <button class="link" onclick={() => openPath(status!.projects_dir)}>Open folder</button>
          {#if !defaultPlace}<button class="link" onclick={() => setDefaultPlace(status!.workspace)}>Make it the default place</button>
          {:else if defaultPlace !== status.workspace}<small>This is not your default place.</small>
            <button class="link" onclick={() => useWorkspace(defaultPlace)}>Show the default place</button>
            <button class="link" onclick={() => setDefaultPlace(status!.workspace)}>Make this the default</button>
          {:else}<button class="link" onclick={() => (tab = 'settings')}>Change in Settings…</button>{/if}</p>
        <table>
          <thead><tr><th>Podcast <span class="shows">{#each [['picture', 'Pictures'], ['icon', 'Icons'], ['none', 'Names only']] as const as [k, label]}<button
            class:active={listShow === k} aria-pressed={listShow === k} onclick={() => { listShow = k; setSetting('listShow', k); }}>{label}</button>{/each}</span></th><th>Stage</th><th>Episodes</th><th>Sources</th><th></th></tr></thead>
          <tbody>
            {#each status.projects as p (p.slug)}
              <tr title={tip(p.title ?? p.slug, p.dir, p.repo, `${p.state.stage ?? 'interview'}: ${p.state.message ?? ''}`)}>
                <td>{@render named(p)}</td>
                <td>
                  <div class="stages">
                    {#each STAGES as st}<span class:done={STAGES.indexOf(st) <= STAGES.indexOf(p.state.stage ?? 'interview')}>{st}</span>{/each}
                  </div>
                  <small>{p.state.message ?? ''}</small>
                  {#if alive(p)}<br /><small class="running">AI session: {p.session!.state}</small>{/if}
                </td>
                <td>{p.episodes}</td>
                <td>{p.sources.approved} approved<br /><small>{p.sources.proposed} to review</small></td>
                <td><button onclick={() => { slug = p.dir; tab = 'project'; }}>Open</button>
                  <button onclick={() => openPath(p.dir)} title={p.dir}>Folder</button></td>
              </tr>
            {:else}
              <tr><td colspan="5">No podcasts yet.</td></tr>
            {/each}
          </tbody>
        </table>
        {#if status.requests.length}
          <h3>Requests waiting for the AI sessions</h3>
          <ul>{#each status.requests as r}<li>{r.text} <small>({r.project ?? 'no podcast; for a session started in the podcasts folder'})</small></li>{/each}</ul>
        {/if}
      {/if}

      <h3>Podcasts of other projects</h3>
      <p><small>Kept in the project they belong to, for example another repository. podcastz checks their scripts and makes the audio there.</small></p>
      {#if externals.length}
        <table>
          <tbody>
            {#each externals as p (p.dir)}
              <tr title={tip(p.title ?? p.slug, p.dir, p.repo, 'Podcast of another project')}>
                <td>{@render named(p)}</td>
                <td>{p.state.stage ?? 'interview'}</td>
                <td>{p.episodes} episodes</td>
                <td class="actions">
                  <button onclick={() => { slug = p.dir; tab = 'project'; }}>Open</button>
                  <button onclick={() => openPath(p.dir)}>Folder</button>
                  <button onclick={() => removeExternal(p.dir)} title="Remove from this list (the folder stays)">Remove</button>
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
      {/if}
      <button onclick={addExternal}>Open a podcast folder…</button>
    </section>
  {:else if tab === 'project' && project}
    <section>
      <h2>{project.title ?? project.slug}</h2>
      <p><small>{project.state.stage}: {project.state.message ?? ''}</small>
        <button onclick={() => openPath(projectDir)}>Open folder</button></p>
      <Look dir={projectDir} look={project.look} disabled={jobId !== null} onChanged={async () => { await Promise.all([refresh(), loadExternals()]); reloadKey++; }} />
      <Storage bind:this={storagePanel} project={projectDir} cwd={projCwd} title={project.title ?? project.slug} external={project.external}
        owner={project.repo?.name} {reloadKey} busy={jobId !== null} step={jobStep}
        onJob={(args) => runJob(args)} onCancel={() => jobId !== null && cancelJob(jobId)} onSettings={() => { tab = 'settings'; loadKeys(); }} />
      {#if !project.episodes}
        <div class="next">
          {#if project.external}
            <strong>There are no scripts yet.</strong> The AI session of {project.repo?.name ?? 'the project it belongs to'} writes them; they appear here by themselves.
          {:else}
            <p><strong>Next step: tell the AI session what the podcast should be about.</strong>
              It asks about the topic, length, language and sources, then finds sources for you to approve and writes the scripts. Then you make the audio here.</p>
            {#if sessionAlive}
              <div class="row"><button class="primary" onclick={() => session(project!, true)}>Show the AI session</button>
                <small>It is running in its own window.</small></div>
            {:else}
              <div class="row"><button class="primary" onclick={() => session(project!, false)}>{project.session?.resumable ? 'Continue in the AI session' : 'Start the AI session'}</button>
                <small>It opens in a new window, in the folder of this podcast.</small></div>
            {/if}
          {/if}
        </div>
      {/if}
      {#if scriptChange}
        <div class="changed" role="status">
          <div class="line">
            <span><strong>Scripts updated:</strong> {changeSummary}.</span>
            <button class="link" aria-expanded={changeDetails} onclick={() => (changeDetails = !changeDetails)}>{changeDetails ? 'Hide details' : 'Details'}</button>
            <button class="ok" onclick={confirmChange} title="Hide this message and the green highlights in the scripts">Got it</button>
          </div>
          <div class="line">
            {#if checkErrors}
              <span>Next step: the check found {checkErrors} {checkErrors === 1 ? 'error' : 'errors'} to fix before generating audio.</span>
              <button class="link" onclick={() => showView('listen')}>Show errors</button>
            {:else if audioToDo.length && estimate}
              <span>Next step: when the scripts are final, generate audio for {audioToDo.length} {audioToDo.length === 1 ? 'episode' : 'episodes'} ({estimate.usd_to_generate ? `about $${estimate.usd_to_generate.toFixed(2)}` : 'free'}).</span>
              <button class="link" onclick={() => showView('audio')}>Go to audio</button>
            {:else if estimate}
              <span>Nothing to do, the audio is current.</span>
            {/if}
          </div>
          {#if changeDetails}
            <ul>
              {#each scriptChange.episodes as c (c.episode)}
                <li>
                  {#if c.kind === 'removed'}{c.episode}{:else}<button class="link" onclick={() => readScript(c.episode)} title="Read the script">{c.episode}</button>{/if}
                  <small>{c.kind === 'renumbered' ? `renumbered, was ${c.from}` : c.kind}{c.kind === 'new' || c.kind === 'removed' ? '' : c.lines.length ? `, ${c.lines.length} new or reworded lines` : c.kind === 'changed' ? ', only headings, order or removed lines' : ', same text'}</small>
                </li>
              {/each}
            </ul>
          {/if}
        </div>
      {/if}
    {#if projectView === 'listen'}
      {#if checkErrors}
        <div class="errors">
          <strong>Fix before generating audio:</strong>
          <ul>
            {#each issues.filter((i) => i.level === 'error') as i}
              <li><button class="link" onclick={() => readScript(i.file.replace(/^.*[\\/]/, '').replace(/\.md$/, ''))} title="Read the script">{i.file}</button> line {i.line}: {i.message}</li>
            {/each}
          </ul>
        </div>
      {/if}
      <Episodes workspace={projCwd} slug={projectDir} {reloadKey} {changedLines} open={openEpisode} onRedo={redoLine} busy={jobId !== null || checkErrors > 0} />
    {:else if projectView === 'sources'}
      <Sources project={projectDir} cwd={projCwd} external={project.external} {reloadKey}
        onAsk={(t) => ask(t)} onChanged={() => { loadSources(); refresh(); }} />
      {#if project.external}
        <p><small>This podcast belongs to another project; its AI session writes and keeps the scripts and sources.</small></p>
      {:else}
      <div class="row">
        <input bind:value={requestText} placeholder="Ask about this podcast, e.g. Find a primary source on DNSSEC" />
        <button onclick={() => ask(requestText)}>Leave request</button>
      </div>
      {/if}
    {:else}
      {#if checkErrors}
        <p class="error">Audio cannot be generated: the check found {plural(checkErrors, 'error')} in the scripts.
          <button class="link" onclick={() => showView('listen')}>Show errors</button></p>
      {/if}
      <VoiceSetup project={projectDir} cwd={projCwd} {reloadKey} disabled={jobId !== null} blocked={checkErrors > 0} onSaved={loadProject}
        samples={samples.filter((x) => x.project === slug)}
        onSample={(args, question) => runJob(['sample', slug!, ...args, '--yes'], question)}
        onRecord={() => runJob(['build', slug!, '--complete', '--repair', '--yes'])} onSettings={() => { tab = 'settings'; loadKeys(); }} />
      {#if estimate}
        {@const current = estimate.episodes.filter((e) => e.status === 'current').length}
        {@const toGen = estimate.episodes.reduce((n, e) => n + e.lines_to_generate, 0)}
        {@const allCurrent = current === estimate.episodes.length}
        <p class="audiosum">
          <strong>{current} of {estimate.episodes.length} episodes have current audio.</strong>
          {#if estimate.to_generate}To generate: {estimate.episodes.reduce((n, e) => n + e.lines_to_generate, 0)} lines,
            {estimate.to_generate.toLocaleString()} characters, <strong>${estimate.usd_to_generate.toFixed(2)}</strong>.
          {:else if faulty}No new lines to generate, but some recordings have missing words.
          {:else if current < estimate.episodes.length}Nothing to pay: Generate audio only assembles the MP3s from lines already generated.
          {:else}Nothing to generate.{/if}
        </p>
        <table>
          <thead><tr><th>Episode</th><th>Audio</th><th>Lines to generate</th><th>Price</th><th>Length</th></tr></thead>
          <tbody>
            {#each estimate.episodes as e}
              <tr class="st-{e.status}">
                <td><button class="link" onclick={() => readScript(e.episode)} title="Read the script">{e.episode}</button></td>
                <td>{#if jobId !== null && progress?.episode === e.episode}<span class="st working">{progress.line < progress.lines ? `… ${jobStep ? 'checking' : 'line'} ${progress.line} of ${progress.lines}` : '… assembling'}</span>
                  {:else}                {#if e.faulty}<span class="st faulty">✕ {plural(e.faulty, 'line')} with missing words</span><br />{/if}<span class="st {e.status}">{{ current: '✓ current', regenerate: '⟳ regenerate changed lines', mix: '⟳ assemble again (free)', none: '○ not generated' }[e.status]}</span>{/if}</td>
                <td>{e.lines_to_generate ? `${e.lines_to_generate} of ${e.lines}` : `0 of ${e.lines}`}
                  <br /><small>{e.to_generate ? `${e.to_generate.toLocaleString()} of ${e.chars.toLocaleString()} characters` : `${e.chars.toLocaleString()} characters, all generated`}</small></td>
                <td>{e.usd_to_generate ? `$${e.usd_to_generate.toFixed(2)}` : '–'}</td>
                <td>{e.audio_min ? `${e.audio_min} min` : '–'}<br /><small>estimate {e.est_min} min</small></td>
              </tr>
            {/each}
          </tbody>
        </table>
        <p><small>{estimate.model}, {estimate.rate}: all lines ${estimate.usd_total.toFixed(2)} (${estimate.usd_per_hour.toFixed(2)} per audio hour).
          Generated lines are kept in the project's cache, so only new or changed lines are paid again.</small></p>
        <h3>What the audio needs</h3>
        <Phone dirs={[projectDir]} single {reloadKey} disabled={jobId !== null} onSettings={() => { tab = 'settings'; loadKeys(); }} />
        <div class="steps">
          <button disabled={jobId !== null || checkErrors > 0}
            onclick={() => runJob(['build', slug!, '--yes'], toGen
              ? `Generate ${toGen} missing or changed lines for about $${estimate!.usd_to_generate.toFixed(2)}? Lines already generated are reused for free.`
              : 'Assemble the audio from lines already generated? This costs nothing.')}>
            {toGen ? `Generate missing lines – ${price(estimate.usd_to_generate)}` : 'Assemble audio – free'}
          </button>
          <span>{#if toGen}<strong>{plural(toGen, 'missing or changed line')}</strong> ({estimate.to_generate.toLocaleString()} characters). The other lines are reused for free and the episodes are assembled again.
            {:else if !allCurrent}<strong>{plural(audioToDo.length, 'episode')} to assemble</strong> from lines already generated.
            {:else}✓ The audio matches the scripts.{/if}</span>

          <button disabled={jobId !== null || checkErrors > 0 || !faulty} onclick={() => runJob(['redo', slug!, '--faulty', '--yes'],
            `Make new recordings of ${plural(faulty, 'line')} for ${price(usdFaulty)}?`)}>Generate faulty lines again{faulty ? ` – ${price(usdFaulty)}` : ''}</button>
          <span>{#if faulty}<strong class="error">{plural(faulty, 'line')} with missing words</strong>, marked red in the scripts: the voice left out a sentence.
            {:else if unchecked}No faulty lines known; some are not checked yet.
            {:else}✓ No words are missing in the recordings.{/if}</span>

          <button disabled={jobId !== null || !unchecked} onclick={() => runJob(['verify', slug!, '--yes'], estimate!.check_ready ? undefined
            : `Download the speech recognition model (${Math.round(estimate!.check_download / 1e6)} MB) and check the recordings?`)}>Check recordings – free</button>
          <span>{#if unchecked}<strong>{plural(unchecked, 'line')} not checked yet</strong> for missing words.{:else}✓ All generated lines are checked.{/if}
            The check runs on this computer and sends nothing anywhere; new lines are checked automatically.
            {#if !estimate.check_ready}The first check downloads a speech recognition model ({Math.round(estimate.check_download / 1e6)} MB, once).{/if}</span>
        </div>
        {#if jobId !== null}
          <div class="row all"><button onclick={() => cancelJob(jobId!)}>Cancel</button>
            {#if progress}<span><progress max={progress.lines} value={progress.line}></progress> {progress.episode} {progress.line}/{progress.lines} {jobStep}</span>
            {:else}<span>{jobStep || 'Working…'}</span>{/if}</div>
        {:else if work.length}
          <div class="row all"><button class="primary" disabled={checkErrors > 0} onclick={doEverything}>Do everything – {workUsd ? price(workUsd) : 'free'}</button>
            <label title="A line is recorded again, and if that does not help, the missing words are recorded separately and joined to it. A line gets at most three recordings, then it stays red.">
              <input type="checkbox" bind:checked={repair} /> Repair until no words are missing, also in lines found on the way{estimate.usd_complete_max ? ` (at most $${maxUsd} in total)` : ''}</label></div>
        {/if}
        <div class="row">
          <button disabled={jobId !== null} onclick={() => runJob(['publish', slug!])}>Publish</button>
          <button disabled={jobId !== null} onclick={exportForPhone} title="One file with the episodes, their text and chapters for the podcastz app on the phone">Export for phone…</button>
          <button onclick={() => openPath(projectDir + '\\audio')}>Audio folder</button>
        </div>
      {:else}
        <p><small>{estimateError || 'No estimate yet.'}</small></p>
        {#if jobId !== null}<div class="row"><button onclick={() => cancelJob(jobId!)}>Cancel</button><span>Working…</span></div>{/if}
      {/if}
      {#if jobLog.length}<pre>{jobLog.join('\n')}</pre>{/if}
    {/if}
    </section>
  {:else if tab === 'settings'}
    <section>
      <Keeping place={defaultPlace || status?.workspace || suggestedPlace} isDefault={!!defaultPlace} onChoose={choosePlace} onAccept={acceptPlace} onChanged={() => reloadKey++} />
      <Phone dirs={allProjects.map((p) => p.dir)} />
      <h2>API keys for text-to-speech</h2>
      <p><small>Keys are stored in the operating system credential store ({keys?.store === false ? 'not available' : 'Windows Credential Manager, macOS Keychain or Linux Secret Service'}),
        shared with the podcastz CLI. The app never shows a key; saving checks it with a free request to the provider.
        Order: <code>PODCASTZ_&lt;PROVIDER&gt;_API_KEY</code> (explicit override), then the stored key, then the provider's own variable.
        One key is enough; it is only needed for audio.</small></p>
      {#if keys}
        {#each keys.keys as k}
          {@const kc = keyChecks[k.provider]}
          <div class="key">
            <strong>{k.provider}</strong>
            <span>{k.source ? (k.source === 'store' ? 'stored' : `from ${k.source}`) : 'missing'}</span>
            <input type="password" autocomplete="off" placeholder={k.source === 'store' ? 'paste a new key to replace' : 'paste key'}
              bind:value={keyInput[k.provider]} onkeydown={(e) => e.key === 'Enter' && saveKey(k.provider)} />
            <button disabled={!keyInput[k.provider]?.trim()} onclick={() => saveKey(k.provider)}>Save</button>
            <button disabled={!k.source} onclick={() => testKey(k.provider)}>Test</button>
            <button disabled={k.source !== 'store'} onclick={() => deleteKey(k.provider)}>Remove</button>
            <small class:bad={kc && !kc.ok} class:good={kc?.ok}>
              {keyMsg[k.provider] || (kc ? `${kc.ok ? '✓' : '✗'} ${kc.message} · checked ${new Date(kc.at).toLocaleString()}` : '')}
              {#if k.source && k.source !== 'store' && k.source.startsWith('PODCASTZ_')} · the override variable wins over a stored key{/if}
            </small>
          </div>
        {/each}
      {/if}
      <h2>Updates</h2>
      <label class="check"><input type="checkbox" checked={autoCheck} onchange={(e) => setAutoCheck(e.currentTarget.checked)} />
        Check for updates automatically (at start, at most once a day)</label>
      <div class="row">
        <button disabled={checking} onclick={() => checkForUpdates(true)}>{checking ? 'Checking…' : 'Check now'}</button>
        <small>{updateMsg || (lastCheck ? `Last check ${new Date(lastCheck).toLocaleString()}` : 'Not checked yet')}</small>
        {#if installing}<small>{installing}</small>
        {:else if available}<button class="primary" disabled={jobId !== null} onclick={installUpdate}
          title={jobId !== null ? 'Wait until the audio task finishes' : ''}>Update now to {available.version}</button>{/if}
        {#if skippedVersion}<small>· skipped {skippedVersion}
          <button class="link" onclick={async () => { skippedVersion = null; await setSetting('skippedVersion', null); }}>undo</button></small>{/if}
      </div>
      <p><small>Updates are downloaded from the GitHub Releases of drzdez/podcastz and verified with the release signing key before they are installed. Nothing is sent except the request for the latest version.</small></p>
      <h2>AI session</h2>
      <div class="row">
        <label for="client">Command</label>
        <input id="client" bind:value={client} onchange={() => setSetting('client', client)} />
      </div>
      <p><small>Each podcast has its own AI session, started in the folder of the podcast in its own terminal window: a new one gets
        <code>/podcastz:prepare</code>, an earlier conversation goes on with <code>--continue</code>. The app never talks to the model itself.
        The command is run in PowerShell, so it can also set something first, for example a Claude configuration folder of its own:
        <code>$env:CLAUDE_CONFIG_DIR='D:\my-claude'; claude</code></small></p>
    </section>
  {:else if tab === 'help'}
    <Help {status} {workspace} {keys} {checking} {updateMsg} {autoCheck} {lastCheck}
      availableVersion={available?.version ?? null} {installing} installBlocked={jobId !== null} onInstall={installUpdate}
      onCheckUpdates={() => checkForUpdates(true)} onOpenSettings={() => (tab = 'settings')} />
  {/if}
</main>

<style>
  :global(body) { margin: 0; font-family: system-ui, sans-serif; background: #f6f7f9; color: #1d2330; }
  main { padding: 0 20px 40px; }
  header { display: flex; align-items: center; gap: 20px; border-bottom: 1px solid #d9dde5; padding: 10px 0; }
  h1 { font-size: 20px; margin: 0; }
  nav button { background: none; border: none; padding: 6px 10px; cursor: pointer; border-radius: 6px; }
  nav button.active { background: #dbe7fd; color: #1e4fa8; font-weight: 700; }
  .session { margin-left: auto; display: flex; gap: 8px; align-items: center; font-size: 14px; color: #6b7280; }
  .session.alive, .running { color: #0a7a3d; }
  section { max-width: 1100px; }
  .row { display: flex; gap: 8px; margin: 12px 0; align-items: center; }
  .row input { flex: 1; }
  input { padding: 6px 8px; border: 1px solid #c7ccd6; border-radius: 6px; }
  button { padding: 6px 12px; border: 1px solid #c7ccd6; border-radius: 6px; background: white; cursor: pointer; }
  button:disabled { opacity: 0.5; cursor: default; }
  table { width: 100%; border-collapse: collapse; background: white; margin: 8px 0; }
  th, td { text-align: left; padding: 8px; border-bottom: 1px solid #eceef2; vertical-align: top; }
  .actions { white-space: nowrap; }
  .stages { display: flex; gap: 4px; }
  .stages span { font-size: 11px; padding: 1px 5px; border-radius: 4px; background: #eceef2; color: #8a90a0; }
  .stages span.done { background: #d7efe0; color: #0a7a3d; }
  .errors { background: #fdeceb; border: 1px solid #f1b5af; border-left: 4px solid #b42318; border-radius: 6px; padding: 8px 12px; margin: 10px 0 14px; font-size: 14px; }
  .errors ul { margin: 6px 0 0; padding-left: 18px; max-height: 240px; overflow-y: auto; }
  .error { color: #b42318; }
  .notice { color: #1e4fa8; }
  .key { display: grid; grid-template-columns: 110px 220px 1fr auto auto auto; gap: 8px; align-items: center; margin: 8px 0; }
  .key small { grid-column: 2 / -1; color: #6b7280; }
  .key small.good { color: #0a7a3d; }
  .key small.bad { color: #b42318; }
  .check { display: flex; gap: 8px; align-items: center; }
  .history { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin: -4px 0 12px; }
  .chip { display: inline-flex; align-items: center; border: 1px solid #d9dde5; border-radius: 16px; background: white; }
  .chip.current { border-color: #1e4fa8; background: #eef3fc; }
  .chip button { border: none; background: none; padding: 3px 4px 3px 10px; font-size: 13px; border-radius: 16px; }
  .chip button.x { padding: 3px 8px 3px 2px; color: #8a90a0; }
  .named { display: flex; gap: 12px; align-items: center; }
  .named strong { font-size: 17px; }
  .shows { margin-left: 10px; font-weight: normal; }
  .shows button { font-size: 12px; padding: 2px 8px; }
  .shows button.active { border-color: #1e4fa8; background: #eef3fc; }
  .badge { font-size: 11px; padding: 1px 6px; border-radius: 8px; background: #d7efe0; color: #0a7a3d; margin-left: 4px; }
  .badge.other { background: #fdecc8; color: #8a5a00; }
  .recentmenu { position: relative; display: inline-block; }
  .dropdown { position: absolute; top: 100%; left: 0; z-index: 20; background: white; border: 1px solid #d9dde5; border-radius: 8px; box-shadow: 0 8px 24px rgba(0,0,0,.12); min-width: 300px; padding: 4px; display: flex; flex-direction: column; }
  .dropdown button { text-align: left; display: flex; justify-content: space-between; gap: 10px; border: none; padding: 8px 10px; }
  .dropdown button:hover { background: #eef3fc; }
  .place { display: flex; gap: 12px; align-items: center; margin: 0 0 8px; }
  button.primary { background: #1e4fa8; border-color: #1e4fa8; color: white; }
  .start { font-size: 15px; padding: 9px 18px; }
  .next { background: #f3f6fc; border: 1px solid #b6cdf5; border-radius: 8px; padding: 12px 16px; margin: 0 0 14px; }
  .next p { margin: 0 0 8px; }
  .next .row { margin: 0; flex-wrap: wrap; }

  .steps { display: grid; grid-template-columns: max-content 1fr; gap: 8px 14px; align-items: center; font-size: 13px; color: #4b5563; }
  .steps button { width: 100%; }
  .all { margin: 12px 0 18px; padding-top: 12px; border-top: 1px solid #d5dae3; font-size: 13px; color: #4b5563; }
  .audiosum { margin: 10px 0 4px; }
  .st { font-size: 12px; padding: 2px 8px; border-radius: 10px; white-space: nowrap; }
  .st.current { background: #d7efe0; color: #0a7a3d; }
  .st.regenerate { background: #fde7d9; color: #9a3412; font-weight: 600; }
  .st.mix { background: #e3e8f2; color: #1e4fa8; }
  .st.working { background: #1e4fa8; color: white; font-weight: 600; }
  .st.faulty { background: #b42318; color: white; font-weight: 600; }
  .st.none { background: #eceef2; color: #4b5563; }
  tr.st-regenerate td:first-child { border-left: 3px solid #f59e0b; }
  .dot { color: #c2410c; margin-left: 4px; font-size: 12px; }
  .changed { background: #fff8ec; border: 1px solid #f0c57a; border-left: 4px solid #f59e0b; border-radius: 6px; padding: 6px 12px; margin: 10px 0 14px; font-size: 14px; }
  .changed .line { display: flex; gap: 8px; align-items: center; min-height: 26px; }
  .changed .ok { margin-left: auto; padding: 3px 12px; }
  .changed ul { margin: 6px 0 4px; padding-left: 18px; max-height: 240px; overflow-y: auto; }
  .topbar { position: sticky; top: 0; z-index: 5; background: #f6f7f9; margin: 0 -20px; padding: 0 20px; box-shadow: 0 1px 4px rgba(20, 24, 33, 0.12); }
  .subnav { display: flex; gap: 8px; padding: 8px 0; }
  .subnav button { font-size: 15px; font-weight: 600; padding: 8px 18px; color: #1e4fa8; border-color: #b6cdf5; }
  .subnav button:hover { background: #eef3fc; }
  .mark { display: inline-block; margin-left: 6px; font-size: 12px; font-weight: 700; line-height: 18px; min-width: 18px; box-sizing: border-box; padding: 0 6px; border-radius: 9px; text-align: center; }
  .mark.ok { background: #d7efe0; color: #0a7a3d; }
  .mark.todo { background: #fdd9a0; color: #7c2d12; }
  .mark.bad { background: #b42318; color: white; }
  .mark.busy { background: #cfe0ff; color: #1e4fa8; }
  .mark.none { background: #e3e6ec; color: #4b5563; }
  .subnav button.active { background: #1e4fa8; border-color: #1e4fa8; color: white; }
  button.link { border: none; background: none; padding: 0 4px; color: #1e4fa8; text-decoration: underline; }
  .banner { display: flex; gap: 10px; align-items: center; background: #e8f0fe; border: 1px solid #b6cdf5; border-radius: 8px; padding: 10px 14px; margin: 12px 0; }
  .banner > div { flex: 1; }
  pre.notes { background: white; color: #1d2330; white-space: pre-wrap; }
  .overlay { position: fixed; inset: 0; background: rgba(20, 24, 33, 0.35); display: flex; align-items: center; justify-content: center; z-index: 10; }
  .dialog { background: white; border-radius: 10px; padding: 20px 24px; max-width: 620px; max-height: 80vh; overflow: auto; box-shadow: 0 10px 40px rgba(0, 0, 0, 0.25); }
  pre { background: #1d2330; color: #e6e9ef; padding: 10px; border-radius: 6px; max-height: 240px; overflow: auto; }
  progress { width: 300px; }
  small { color: #6b7280; }
</style>
