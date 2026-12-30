"""Workspace: a folder with podcast projects that the app opens. Each podcast has its own AI session,
which runs in the podcast's folder.

Runtime files in <workspace>/.podcastz/ connect the app and the sessions:
  session.json        an AI session started in the workspace folder itself, as reported by the plugin hooks;
                      the session of one podcast is in <podcast>/.podcastz/session.json
  app.json            present while the app runs (pid, version), written by the app
  events.jsonl        events from the session and the CLI for the app (one JSON object per line)
  requests/<id>.json  requests from the app to the session
"""
import json
import os
import secrets

from . import PodcastzError
from .project import load_json, now, save_json

MARKER = 'podcastz.workspace.json'
RUNTIME = '.podcastz'
SETTINGS = ('.claude', 'settings.json')
PLUGIN = 'podcastz@podcastz'
DEFAULT_MARKETPLACE = 'drzdez/podcastz'


def find(start=None):
    """The workspace containing start (default: current directory), or None."""
    d = os.path.abspath(start or os.getcwd())
    while True:
        if os.path.exists(os.path.join(d, MARKER)):
            return Workspace(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def init(path, marketplace=DEFAULT_MARKETPLACE):
    """Create (or complete) a workspace: marker, runtime folder, project-scoped plugin settings."""
    path = os.path.abspath(os.path.expanduser(path))
    if os.path.exists(os.path.join(path, 'podcast.json')):
        raise PodcastzError(f'{path} is one podcast; choose the folder that holds all of them')
    os.makedirs(os.path.join(path, RUNTIME, 'requests'), exist_ok=True)
    marker = os.path.join(path, MARKER)
    if not os.path.exists(marker):
        save_json(marker, {'projects_dir': '.', 'created': now()})
    with open(os.path.join(path, RUNTIME, '.gitignore'), 'w', encoding='utf-8', newline='\n') as f:
        f.write('# runtime files of podcastz (session, app, requests)\n*\n')
    # generated audio is never committed, also for projects created before podcastz wrote their own .gitignore
    gi = os.path.join(path, '.gitignore')
    old = open(gi, encoding='utf-8').read() if os.path.exists(gi) else ''
    if 'podcastz: generated audio' not in old:
        with open(gi, 'w', encoding='utf-8', newline='\n') as f:
            f.write(old + ('\n' if old and not old.endswith('\n') else '') + WORKSPACE_GITIGNORE)
    settings_path = os.path.join(path, *SETTINGS)
    os.makedirs(os.path.dirname(settings_path), exist_ok=True)
    settings = load_json(settings_path) if os.path.exists(settings_path) else {}
    if os.path.isdir(marketplace):
        source = {'source': 'directory', 'path': os.path.abspath(marketplace)}
    else:
        source = {'source': 'github', 'repo': marketplace}
    settings.setdefault('extraKnownMarketplaces', {})['podcastz'] = {'source': source}
    settings.setdefault('enabledPlugins', {})['podcastz@podcastz'] = True
    save_json(settings_path, settings)
    return Workspace(path)


WORKSPACE_GITIGNORE = """# podcastz: generated audio and caches are never committed (metadata in */audio/*.json is)
*/audio/**/*.mp3
*/audio/**/*.wav
*/audio/**/*.m4a
*/audio/**/*.ogg
*/cache/
*/delivery/
"""


class Workspace:
    def __init__(self, path):
        self.dir = os.path.abspath(path)
        self.cfg = load_json(os.path.join(self.dir, MARKER))

    def path(self, *parts):
        return os.path.join(self.dir, *parts)

    def rt(self, *parts):
        return os.path.join(self.dir, RUNTIME, *parts)

    @property
    def projects_dir(self):
        return os.path.normpath(os.path.join(self.dir, self.cfg.get('projects_dir', '.')))

    def projects(self):
        d = self.projects_dir
        if not os.path.isdir(d):
            return []
        return sorted(n for n in os.listdir(d) if os.path.exists(os.path.join(d, n, 'podcast.json')))

    def project_of(self, path):
        """Slug of the project containing path, or None."""
        p = os.path.abspath(path)
        base = self.projects_dir
        rel = os.path.relpath(p, base)
        if rel.startswith('..'):
            return None
        slug = rel.split(os.sep)[0]
        return slug if slug in self.projects() else None

    def enable_plugin(self, slug):
        """Settings of Claude Code for a podcast: the plugin is enabled for sessions started in the podcast's folder (Claude Code reads .claude/settings.json
        only from the folder it starts in) and its own memory is off. What the podcast's settings already say is kept. True when changed."""
        path = os.path.join(self.projects_dir, slug, *SETTINGS)
        own = load_json(path) if os.path.exists(path) else {}
        shared = load_json(self.path(*SETTINGS)) if os.path.exists(self.path(*SETTINGS)) else {}
        source = shared.get('extraKnownMarketplaces', {}).get('podcastz') or {'source': {'source': 'github', 'repo': DEFAULT_MARKETPLACE}}
        before = json.dumps(own, sort_keys=True)
        own.setdefault('extraKnownMarketplaces', {}).setdefault('podcastz', source)
        own.setdefault('enabledPlugins', {}).setdefault(PLUGIN, True)
        # Claude Code's own memory lies outside the podcast and is one for all folders of a repository;
        # what is worth remembering goes to the podcast's notes/ (podcastz note)
        own.setdefault('autoMemoryEnabled', False)
        if json.dumps(own, sort_keys=True) == before:
            return False
        os.makedirs(os.path.dirname(path), exist_ok=True)
        save_json(path, own)
        return True

    # ----- sessions (written by plugin hooks): one per podcast, or one in the workspace folder (slug None) -----

    def session_file(self, slug=None):
        return os.path.join(self.projects_dir, slug, RUNTIME, 'session.json') if slug else self.rt('session.json')

    def session(self, slug=None):
        """The last reported session; `resumable` says whether its conversation can be continued."""
        p = self.session_file(slug)
        if not os.path.exists(p):
            return None
        try:
            s = load_json(p)
        except ValueError:
            return None
        s['resumable'] = bool(s.get('transcript') and os.path.exists(s['transcript']))
        return s

    def session_home(self, session_id, cwd):
        """Where a session belongs: a known one stays where it started, even when it changes its folder."""
        if session_id:
            for slug in [None, *self.projects()]:
                if (self.session(slug) or {}).get('session_id') == session_id:
                    return slug
        return self.project_of(cwd or self.dir)

    def set_session(self, slug=None, **fields):
        path = self.session_file(slug)
        if not os.path.isdir(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
            with open(os.path.join(os.path.dirname(path), '.gitignore'), 'w', encoding='utf-8', newline='\n') as f:
                f.write('*\n')
        s = self.session(slug) or {}
        s.pop('resumable', None)
        if fields.get('state') == 'ended' and s.get('session_id') not in (None, fields.get('session_id')):
            return s  # an older session ended; the newer one in the same folder goes on
        if fields.get('state') == 'started' or s.get('session_id') != fields.get('session_id', s.get('session_id')):
            s = {'started': now()}
        s.update({k: v for k, v in fields.items() if v is not None})
        s['updated'] = now()
        save_json(path, s)
        return s

    # ----- requests from the app to the session -----

    def requests(self, include_done=False):
        d = self.rt('requests')
        if not os.path.isdir(d):
            return []
        items = [load_json(os.path.join(d, f)) for f in sorted(os.listdir(d)) if f.endswith('.json')]
        return items if include_done else [r for r in items if r.get('status') == 'pending']

    def add_request(self, text, project=None, kind='task'):
        os.makedirs(self.rt('requests'), exist_ok=True)
        rid = now().replace(':', '').replace('-', '').replace('+0000', 'Z')[:15] + '-' + secrets.token_hex(2)
        r = {'id': rid, 'project': project, 'kind': kind, 'text': text, 'status': 'pending', 'created': now()}
        save_json(self.rt('requests', rid + '.json'), r)
        return r

    def finish_request(self, rid, result=None):
        p = self.rt('requests', rid + '.json')
        if not os.path.exists(p):
            raise PodcastzError(f'No request {rid}')
        r = load_json(p)
        r.update({'status': 'done', 'done': now(), 'result': result})
        save_json(p, r)
        return r

    # ----- the app: app.json while it runs; it watches events.jsonl -----

    def app(self):
        p = self.rt('app.json')
        return load_json(p) if os.path.exists(p) else None

    def emit(self, kind, message=None, project=None, **extra):
        """Append an event for the app (it watches the file; harmless when the app isn't running)."""
        os.makedirs(self.rt(), exist_ok=True)
        ev = {'time': now(), 'kind': kind, 'project': project, 'message': message, **extra}
        with open(self.rt('events.jsonl'), 'a', encoding='utf-8', newline='\n') as f:
            f.write(json.dumps({k: v for k, v in ev.items() if v is not None}, ensure_ascii=False) + '\n')
        return ev


def pending_requests_text(ws, slug=None):
    """Context text for a session about requests waiting from the app: the session of a podcast gets those for
    that podcast; one in the workspace folder gets the rest, except for podcasts that have their own session."""
    if slug:
        reqs = [r for r in ws.requests() if r.get('project') == slug]
    else:
        reqs = [r for r in ws.requests() if not r.get('project') or (ws.session(r['project']) or {}).get('state', 'ended') == 'ended']
    if not reqs:
        return ''
    lines = ['podcastz: the user left requests in the podcastz app for this session. '
             'Handle them (ask the user if unclear) and mark each done with `podcastz request done <id> -m "<result>"`:']
    for r in reqs:
        where = f' [project {r["project"]}]' if r.get('project') else ''
        lines.append(f'- {r["id"]}{where}: {r["text"]}')
    return '\n'.join(lines)
