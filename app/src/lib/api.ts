// Thin layer over the Rust commands: everything goes through the podcastz CLI (`--json`).
import { invoke, convertFileSrc } from '@tauri-apps/api/core';
import { listen, type UnlistenFn } from '@tauri-apps/api/event';

export type Stage = 'interview' | 'research' | 'script' | 'review' | 'ready';

export interface ProjectState { stage?: Stage; message?: string; updated?: string }
export interface RepoInfo { name: string; root: string; about: string }
/** How a podcast looks in lists (`podcastz look`); `chosen` = set by the user, the rest is suggested. */
export interface PodcastLook { description: string; icon: string; cover: string; chosen: string[]; version: string }
export interface ProjectSummary {
  slug: string; dir: string; owner?: 'own' | 'client'; repo?: RepoInfo | null; title?: string; language?: string | null; look: PodcastLook; state: ProjectState; episodes: number;
  sources: { proposed: number; approved: number; rejected: number };
  /** The AI session of this podcast (only in `workspace status`). */
  session?: SessionInfo | null;
}
export interface SessionInfo { state: 'idle' | 'busy' | 'ended'; updated?: string; project?: string | null; session_id?: string; /** Its conversation is there to continue. */ resumable?: boolean }
export interface Request { id: string; project?: string | null; text: string; status: string; created: string; result?: string }
export interface WorkspaceStatus {
  workspace: string; projects_dir: string; repo?: RepoInfo | null; projects: ProjectSummary[]; session: SessionInfo | null; app: unknown; requests: Request[];
}
/** Where a podcast is kept (`podcastz storage status`); the fields after `service` are there only for git. */
export interface StorageStatus {
  kind: 'git' | 'synced' | 'local'; service: string | null;
  root?: string; branch?: string | null; remote?: string | null; remote_url?: string | null; ignored?: boolean;
  files?: { path: string; change: 'new' | 'changed' | 'deleted' }[];
  ahead?: number | null; to_push?: boolean;
  versions?: { name: string; date: string; message: string }[]; next_version?: string;
}
/** Where the folder with podcasts is (`podcastz workspace place`). */
export interface PlaceStatus {
  path: string; kind: 'git' | 'synced' | 'local'; service: string | null;
  root?: string; branch?: string | null; remote?: string | null; remote_url?: string | null;
}
/** The folder for the phone app (`podcastz phone config`) and the podcasts saved there (`podcastz phone status`). */
export interface PhoneFolder { path: string | null; service: string | null; available: boolean }
export interface PhonePodcast { dir: string; slug: string; title: string; own: boolean; on: boolean; episodes: number; saved: 'current' | 'older' | null }
/** The user's place for the copy of recordings (`podcastz recordings config`); never key values. */
export interface RecordingsConfig {
  kind: 'folder' | 's3' | 'together' | null; label: string; keys: string | null; link?: string;
  path?: string; service: string | null; available: boolean | null;
  endpoint?: string; region?: string; bucket?: string; prefix?: string;
}
export interface RecordingsStatus {
  config: RecordingsConfig; own: boolean; files: number; bytes: number; pending: number; pending_bytes: number; at: string | null;
  /** From recordings.json: where the recordings are, and episodes that are not on this computer. */
  kept_in: { kind: string; service?: string | null; folder: string; bucket?: string; link?: string } | null; missing: string[];
}
export interface Source {
  id: string; title: string; origin: string; file?: string; original?: string; kind?: string;
  status: 'proposed' | 'approved' | 'rejected'; added_by: string; note?: string;
  /** What the source says, written by the AI session. */
  summary?: string; topics?: string[];
  /** The origin as a local file or folder inside the project or its repository (from `source list`). */
  origin_path?: string; origin_dir?: boolean; origin_text?: boolean;
}
/** A file under the project's sources/ folder; `source` is the id of the source that refers to it. */
export interface SourceFile { name: string; path: string; size: number; ext: string; text: boolean; source: string | null }
export interface SourceList { project: string; dir: string; sources: Source[]; files: SourceFile[] }
export interface Issue { file: string; line: number; level: 'error' | 'warning'; message: string }
export interface Estimate {
  project: string; language: string; model: string; rate: string; chars: number; to_generate: number;
  /** The check of recordings: its model is installed; size of the one-time download. */
  usd_complete_max: number; check_ready: boolean; check_download: number;
  est_hours: number; usd_total: number; usd_to_generate: number; usd_per_hour: number; audio_min: number;
  episodes: {
    episode: string; lines: number; chars: number; to_generate: number; lines_to_generate: number; usd_to_generate: number;
    /** Generated lines with missing words, their price, and lines whose recording was not checked yet. */
    faulty: number; usd_faulty: number; unchecked: number;
    /** none: no audio yet · mix: all lines generated, the MP3 needs assembling (free) · regenerate: changed lines cost money · current */
    status: 'none' | 'mix' | 'regenerate' | 'current'; est_min: number; audio_min: number;
  }[];
}
export interface EpisodeLine {
  index: number; speaker: string; text: string; start?: number; end?: number;
  /** Words the recording leaves out (found by `verify`), and what generating the line again costs. */
  missing?: string; generated?: boolean; usd?: number;
}
export interface EpisodeChapter { title: string; first_line: number; start?: number }
export interface EpisodeView {
  episode: string; file: string; title: string; chapters: EpisodeChapter[]; lines: EpisodeLine[];
  audio: { file: string; version: number; duration: number | null; timed: boolean; changed_since: boolean } | null;
}

/** An episode's MP3 as a URL the webview can play (only MP3s inside the open workspace are allowed). */
export async function audioUrl(path: string, project: string): Promise<string> {
  await invoke('allow_audio', { path, project });
  return convertFileSrc(path);
}

export interface KeyStatus { store: boolean; keys: { provider: string; source: string | null; env: string[] }[] }

/** Run a CLI command; the last JSON line is the result. Errors come back as {event:'error'}. */
export async function cli<T>(args: string[], cwd?: string, stdin?: string): Promise<T> {
  let raw: string;
  try {
    raw = await invoke<string>('cli', { args, cwd: cwd ?? null, stdin: stdin ?? null });
  } catch (e) {
    raw = String(e);
  }
  const lines = raw.trim().split(/\r?\n/).filter(Boolean);
  const last = lines.length ? safeParse(lines[lines.length - 1]) : null;
  if (!last) throw new Error(raw.trim() || 'no output from podcastz');
  if (last.event === 'error') throw new Error(last.message);
  return last as T;
}

function safeParse(line: string): any {
  try { return JSON.parse(line); } catch { return null; }
}

export interface JobLine { event?: string; [k: string]: unknown }

/** Start a long CLI task; onLine gets each JSON line, the promise resolves with the exit code. */
export async function job(args: string[], cwd: string, onLine: (l: JobLine) => void, onStart?: (id: number) => void): Promise<number | null> {
  let unlisten: UnlistenFn | undefined;
  let id = -1;
  const buffered: any[] = [];
  return new Promise(async (resolve, reject) => {
    const handle = (p: any) => {
      if (p.done) { unlisten?.(); resolve(p.code ?? null); return; }
      if (p.line) { const l = safeParse(p.line); if (l) onLine(l); }
      if (p.stderr) onLine({ event: 'log', message: p.stderr });
    };
    unlisten = await listen<any>('job', (e) => {
      if (id < 0) { buffered.push(e.payload); return; }
      if (e.payload.id === id) handle(e.payload);
    });
    try {
      id = await invoke<number>('start_job', { args, cwd });
      onStart?.(id);
      buffered.filter((p) => p.id === id).forEach(handle);
    } catch (e) { unlisten?.(); reject(e); }
  });
}

export const cancelJob = (id: number) => invoke('cancel_job', { id });

// API keys live in the OS credential store, handled in Rust (one entry shared with the CLI).
export const keyStatus = () => invoke<KeyStatus>('key_status');
export const keySet = (provider: string, value: string) => invoke<void>('key_set', { provider, value });
export const keyDelete = (provider: string) => invoke<boolean>('key_delete', { provider });

// App settings (workspace, AI client command, update policy, last key checks) in the Tauri store,
// not in the webview. Never key values.
import { load, type Store } from '@tauri-apps/plugin-store';
let settingsStore: Promise<Store> | null = null;
const settings = () => (settingsStore ??= load('settings.json', { autoSave: true, defaults: {} }));
export async function getSetting<T = string>(key: string): Promise<T | null> {
  return ((await (await settings()).get<T>(key)) ?? null);
}
export async function setSetting<T = string>(key: string, value: T) {
  await (await settings()).set(key, value);
}

export interface KeyCheck { ok: boolean; message: string; at: number }

export interface Diagnostics {
  app_version: string; os: string; arch: string;
  cli: string | null; cli_error: string | null; cli_version: string | null;
  ffmpeg: string | null; ffprobe: string | null;
}
export const diagnostics = () => invoke<Diagnostics>('diagnostics');

export const REPO_URL = 'https://github.com/drzdez/podcastz';
export const DOCS = {
  gettingStarted: `${REPO_URL}/blob/main/docs/getting-started.md`,
  keeping: `${REPO_URL}/blob/main/docs/getting-started.md#keep-your-podcasts-safe`,
  howItWorks: `${REPO_URL}/blob/main/docs/how-it-works.md`,
  skills: `${REPO_URL}/blob/main/plugin/README.md`,
  issues: `${REPO_URL}/issues`,
  releases: `${REPO_URL}/releases`,
};
export const setWorkspace = (workspace: string | null) => invoke('set_workspace', { workspace });
/** Show, continue or start the AI session of one podcast (it runs in the podcast's folder). */
export const openSession = (folder: string, focusOnly: boolean, continuePrevious: boolean, client?: string) =>
  invoke<string>('open_session', { folder, focusOnly, continuePrevious, client: client ?? null });

/** A podcast folder given on the command line at startup (taken once). */
export const startupProject = () => invoke<string | null>('startup_project');

/** A recently used workspace or podcast folder (kept in the app settings, newest first). */
export interface RecentEntry {
  kind: 'workspace' | 'podcast'; dir: string; title: string; external: boolean;
  repo?: RepoInfo | null; at: number;
}
export async function rememberRecent(entry: Omit<RecentEntry, 'at'>, max = 12): Promise<RecentEntry[]> {
  const norm = (d: string) => d.replace(/[\\/]+$/, '').toLowerCase();
  const list = ((await getSetting<RecentEntry[]>('recent')) ?? []).filter((e) => norm(e.dir) !== norm(entry.dir));
  const next = [{ ...entry, at: Date.now() }, ...list].slice(0, max);
  await setSetting('recent', next);
  return next;
}
export async function forgetRecent(dir: string): Promise<RecentEntry[]> {
  const next = ((await getSetting<RecentEntry[]>('recent')) ?? []).filter((e) => e.dir !== dir);
  await setSetting('recent', next);
  return next;
}
/** Fingerprint of a podcast's scripts (text/*.md → [modified ms, size]) and of sources/index.json. */
export interface ProjectStamp { scripts: Record<string, [number, number]>; sources: number }
export const projectStamp = (project: string) => invoke<ProjectStamp>('project_stamp', { project });

/** markdownz (Markdown viewer), if installed. */
export const markdownzApp = () => invoke<string | null>('markdownz_app');
export const openInMarkdownz = (path: string, project: string) => invoke<void>('open_in_markdownz', { path, project });
