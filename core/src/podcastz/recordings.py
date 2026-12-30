"""A second copy of the recordings, which are too large for git: in a backed-up folder (OneDrive, …) or S3 storage.

podcastz works with the recordings in the podcast folder and copies the episodes (`audio/`) and the paid speech
segments (`cache/tts/`) to `<place>/<podcast>/`, with their fingerprints in `manifest.json` there. The podcast's
`recordings.json`, which belongs in git, says where the recordings of these scripts are. Nothing is ever deleted in
the copy, and a file changed on another computer is not overwritten without the user's decision.

The place is a setting of the user on this computer, never of the podcast; S3 keys are in the OS credential store.
"""
import hashlib
import json
import os
import re
import shutil
import sys
import uuid

from . import PodcastzError, secrets_store
from .project import load_json, now, save_json
from .s3 import S3, check_endpoint
from .storage import synced_service
from .workspace import MARKER, find

POINTER, MANIFEST, STATE, HASHES = 'recordings.json', 'manifest.json', 'backup.json', 'backup-hashes.json'
KINDS = ('folder', 's3', 'together')
SAVE_EVERY = 25  # files between two saves of the manifest, so that a cancelled copy continues where it ended
FILE_RE = re.compile(r'(audio|cache/tts)/([^/\\:]+/)*[^/\\:]+\.(mp3|m4a|wav|ogg)', re.I)


# ---------- the user's setting ----------

def config_file():
    d = os.environ.get('PODCASTZ_CONFIG_DIR')
    if not d:
        home = os.path.expanduser('~')
        base = {'win32': os.environ.get('APPDATA') or os.path.join(home, 'AppData', 'Roaming'),
                'darwin': os.path.join(home, 'Library', 'Application Support')}.get(
                    sys.platform, os.environ.get('XDG_CONFIG_HOME') or os.path.join(home, '.config'))
        d = os.path.join(base, 'podcastz')
    return os.path.join(d, 'recordings.json')


def config():
    """{'kind': None | 'folder' | 's3' | 'together', …}; together = the podcasts folder itself is backed up."""
    f = config_file()
    return load_json(f) if os.path.exists(f) else {'kind': None}


def set_config(kind, folder=None, endpoint=None, region=None, bucket=None, prefix=None, link=None):
    link = (link or '').strip()
    if link and not re.match(r'https://[^\s@]+$', link):
        raise PodcastzError('The link must start with https://')
    if kind == 'folder':
        folder = os.path.abspath(os.path.expanduser((folder or '').strip() or '.'))
        if not os.path.isdir(folder):
            raise PodcastzError(f'The folder does not exist: {folder}')
        if find(folder) or os.path.exists(os.path.join(folder, 'podcast.json')):
            raise PodcastzError('This folder is inside the folder with your podcasts; choose another one for the copy of recordings')
        cfg = {'kind': kind, 'path': folder}
    elif kind == 's3':
        region = (region or '').strip()
        endpoint = check_endpoint(endpoint or (f'https://s3.{region}.amazonaws.com' if region else ''))
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{1,62}', (bucket or '').strip()):
            raise PodcastzError('Write the name of the bucket')
        prefix = (prefix or '').strip().strip('/')
        if any(part in ('', '.', '..') for part in prefix.split('/')) and prefix:
            raise PodcastzError('The folder in the bucket is not valid')
        cfg = {'kind': kind, 'endpoint': endpoint, 'region': region or 'us-east-1', 'bucket': bucket.strip(), 'prefix': prefix}
    elif kind in ('together', None):
        cfg = {'kind': kind}
    else:
        raise PodcastzError(f'Unknown kind {kind}')
    if link and kind in ('folder', 's3'):
        cfg['link'] = link
    os.makedirs(os.path.dirname(config_file()), exist_ok=True)
    save_json(config_file(), cfg)
    return cfg


def label(cfg):
    if cfg['kind'] == 'folder':
        return synced_service(cfg['path']) or cfg['path']
    return f'{cfg["bucket"]} ({cfg["endpoint"].split("://")[1]})' if cfg['kind'] == 's3' else ''


def described(cfg=None):
    """The setting for the app: also what it is called and whether the keys are there (never their values)."""
    cfg = cfg or config()
    return {**cfg, 'label': label(cfg), 'service': synced_service(cfg['path']) if cfg['kind'] == 'folder' else None,
            'available': os.path.isdir(cfg['path']) if cfg['kind'] == 'folder' else None, 'keys': secrets_store.s3_source()}


# ---------- places ----------

class Folder:
    def __init__(self, cfg):
        self.root = cfg['path']
        if not os.path.isdir(self.root):  # never created: a missing drive must not become a new folder
            raise PodcastzError(f'The place for recordings is not available: {self.root}')

    def read(self, rel):
        f = os.path.join(self.root, *rel.split('/'))
        if not os.path.exists(f):
            return None
        with open(f, 'rb') as fh:
            return fh.read()

    def _replace(self, rel, fill):
        f = os.path.join(self.root, *rel.split('/'))
        os.makedirs(os.path.dirname(f), exist_ok=True)
        tmp = f + '.part'
        try:
            fill(tmp)
            os.replace(tmp, f)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    def write(self, rel, data):
        def fill(tmp):
            with open(tmp, 'wb') as fh:
                fh.write(data)
        self._replace(rel, fill)

    def upload(self, rel, path, sha, size):
        self._replace(rel, lambda tmp: shutil.copyfile(path, tmp))

    def download(self, rel, path):
        f = os.path.join(self.root, *rel.split('/'))
        if not os.path.exists(f):
            return False
        shutil.copyfile(f, path)
        return True

    def list(self, prefix):
        res, base = {}, os.path.join(self.root, *prefix.strip('/').split('/'))
        for d, _, files in os.walk(base):
            for f in files:
                full = os.path.join(d, f)
                res[os.path.relpath(full, self.root).replace(os.sep, '/')] = os.path.getsize(full)
        return res


class Bucket:
    def __init__(self, cfg):
        key_id, secret = secrets_store.s3_keys()
        self.s3 = S3(cfg['endpoint'], cfg['bucket'], cfg['region'], key_id, secret)
        self.pre = cfg['prefix'] + '/' if cfg['prefix'] else ''

    def read(self, rel):
        return self.s3.read(self.pre + rel)

    def write(self, rel, data):
        self.s3.write(self.pre + rel, data)

    def upload(self, rel, path, sha, size):
        self.s3.upload(self.pre + rel, path, sha, size)

    def download(self, rel, path):
        return self.s3.download(self.pre + rel, path)

    def list(self, prefix):
        return {k[len(self.pre):]: v for k, v in self.s3.list(self.pre + prefix).items()}


def place(cfg=None):
    cfg = cfg or config()
    if cfg['kind'] not in ('folder', 's3'):
        raise PodcastzError('No separate place for recordings is set (app: Settings → Where podcasts are kept, '
                            'or `podcastz recordings config`)')
    return (Folder if cfg['kind'] == 'folder' else Bucket)(cfg)


def test():
    """Write and read a small file in the place."""
    b, data = place(), b'{"app": "podcastz"}\n'
    b.write('podcastz-storage.json', data)
    if b.read('podcastz-storage.json') != data:
        raise PodcastzError('The place returned something else than was written')


# ---------- one podcast ----------

def own(p):
    """A podcast in the user's workspace; podcasts of other projects are never copied by themselves."""
    return os.path.exists(os.path.join(os.path.dirname(p.dir), MARKER))


def _where(cfg):
    return json.dumps({k: v for k, v in cfg.items() if k != 'link'}, sort_keys=True)


def _pointer_where(cfg, folder):
    """What recordings.json says about the place: understandable on another computer, without the user's name in a path."""
    if cfg['kind'] == 's3':
        w = {'kind': 's3', 'endpoint': cfg['endpoint'], 'bucket': cfg['bucket'], 'folder': '/'.join(x for x in (cfg['prefix'], folder) if x)}
    else:
        home, path = os.path.expanduser('~'), cfg['path']
        if os.path.normcase(path + os.sep).startswith(os.path.normcase(home + os.sep)):
            path = '~' + path[len(home):]
        w = {'kind': 'folder', 'service': synced_service(cfg['path']), 'folder': (path + os.sep + folder).replace('\\', '/')}
    return {**w, **({'link': cfg['link']} if cfg.get('link') else {})}


def _sha(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


class Copy:
    """The recordings of one podcast and what is known about their copy (cache/backup.json, on this computer only)."""

    def __init__(self, p):
        self.p, self.cfg = p, config()
        self.file = p.path('cache', STATE)
        st = load_json(self.file) if os.path.exists(self.file) else {}
        try:
            self.hashes = load_json(p.path('cache', HASHES))
        except (OSError, ValueError):
            self.hashes = {}
        same = st.get('where') == _where(self.cfg)
        self.synced = st.get('synced', {}) if same else {}
        self.at = st.get('at') if same else None
        self.pointer = load_json(p.path(POINTER)) if os.path.exists(p.path(POINTER)) else {}
        self.local = self._scan()

    def _scan(self):
        res = {}
        for top in ('audio', 'cache/tts'):
            for d, dirs, files in os.walk(self.p.path(*top.split('/'))):
                if top == 'audio' and d == self.p.path('audio'):
                    dirs[:] = [x for x in dirs if x != 'samples']
                for f in files:
                    full = os.path.join(d, f)
                    rel = os.path.relpath(full, self.p.dir).replace(os.sep, '/')
                    if FILE_RE.fullmatch(rel):
                        st = os.stat(full)
                        known = self.hashes.get(rel)
                        if not known or known[:2] != [st.st_size, st.st_mtime_ns]:
                            known = self.hashes[rel] = [st.st_size, st.st_mtime_ns, _sha(full)]
                        res[rel] = {'size': st.st_size, 'sha256': known[2]}
        self.hashes = {k: v for k, v in self.hashes.items() if k in res}
        return res

    def save_hashes(self):
        """Only a memory that saves reading the files again: several commands may write it at once, and it may fail."""
        f = self.p.path('cache', HASHES)
        tmp = f'{f}.{uuid.uuid4().hex}.tmp'
        try:
            os.makedirs(os.path.dirname(f), exist_ok=True)
            with open(tmp, 'w', encoding='utf-8') as fh:
                json.dump(self.hashes, fh)
            os.replace(tmp, f)
        except OSError:
            if os.path.exists(tmp):
                os.remove(tmp)

    def save(self):
        """What is copied; written only by a copy or a restore, never by status, which may run at the same time."""
        os.makedirs(os.path.dirname(self.file), exist_ok=True)
        save_json(self.file, {'where': _where(self.cfg), 'at': self.at, 'synced': self.synced})
        self.save_hashes()

    def open(self, create):
        """(place, folder, manifest) of this podcast; another podcast of the same name gets another folder."""
        b, pid = place(self.cfg), self.pointer.get('id')
        for n in range(1, 100):
            folder = self.p.slug + (f'-{n}' if n > 1 else '')
            raw = b.read(f'{folder}/{MANIFEST}')
            if raw is None:
                if not create:
                    raise PodcastzError(f'There are no recordings of this podcast in {label(self.cfg)}'
                                        + (f'; they were kept in {self.pointer["kept_in"].get("folder")}' if self.pointer.get('kept_in') else ''))
                return b, folder, {'id': pid or uuid.uuid4().hex, 'title': self.p.cfg.get('title'), 'files': {}}
            try:
                m = json.loads(raw)
                m['files'] = {k: v for k, v in m['files'].items() if FILE_RE.fullmatch(k) and '..' not in k.split('/')}
            except (ValueError, KeyError, AttributeError):
                raise PodcastzError(f'{folder}/{MANIFEST} in {label(self.cfg)} is damaged')
            if m.get('id') == pid or (not pid and m.get('title') == self.p.cfg.get('title')):
                return b, folder, m
        raise PodcastzError('Too many podcasts of the same name')

    def write_pointer(self, folder, m):
        stems = tuple(md[:-3] for md in self.p.episodes()) if os.path.isdir(self.p.path('text')) else ()
        eps = {k: v for k, v in sorted(m['files'].items()) if k.startswith('audio/') and os.path.basename(k).startswith(stems)}
        seg = [v['size'] for k, v in m['files'].items() if k.startswith('cache/')]
        data = {'about': 'Where the recordings of this podcast are kept; written by podcastz.', 'id': m['id'],
                'kept_in': _pointer_where(self.cfg, folder), 'episodes': eps, 'segments': {'files': len(seg), 'bytes': sum(seg)}}
        if data != self.pointer:
            save_json(self.p.path(POINTER), data)
            self.pointer = data


def status(p):
    """What is copied and what is not, from this computer only (no network)."""
    c = Copy(p)
    c.save_hashes()
    pending = [k for k, v in c.local.items() if c.synced.get(k) != v['sha256']]
    return {'config': described(c.cfg), 'own': own(p), 'files': len(c.local), 'bytes': sum(v['size'] for v in c.local.values()),
            'pending': len(pending), 'pending_bytes': sum(c.local[k]['size'] for k in pending), 'at': c.at,
            'kept_in': c.pointer.get('kept_in'), 'missing': [k for k in c.pointer.get('episodes', {}) if k not in c.local]}


def backup(p, prefer_local=False, on_progress=None):
    c = Copy(p)
    if not c.local:
        return {'copied': 0, 'bytes': 0, 'conflicts': [], 'place': label(c.cfg)}
    b, folder, m = c.open(create=True)
    there = b.list(f'{folder}/')
    todo, conflicts = [], []
    for rel, v in c.local.items():
        r = m['files'].get(rel)
        if r and r['sha256'] == v['sha256'] and there.get(f'{folder}/{rel}') == v['size']:
            c.synced[rel] = v['sha256']
        elif r and r['sha256'] not in (v['sha256'], c.synced.get(rel)) and not prefer_local:
            conflicts.append(rel)  # changed there by another computer since this one saw it
        else:
            todo.append(rel)

    def save():
        b.write(f'{folder}/{MANIFEST}', (json.dumps(m, ensure_ascii=False, indent=1) + '\n').encode())
        c.save()
    done_bytes = 0
    for n, rel in enumerate(todo, 1):
        v = c.local[rel]
        b.upload(f'{folder}/{rel}', p.path(*rel.split('/')), v['sha256'], v['size'])
        m['files'][rel] = v
        c.synced[rel] = v['sha256']
        done_bytes += v['size']
        if on_progress:
            on_progress(n, len(todo))
        if n % SAVE_EVERY == 0:
            save()
    if not conflicts:
        c.at = now()
    if todo:
        save()
    else:
        c.save()
    c.write_pointer(folder, m)
    return {'copied': len(todo), 'bytes': done_bytes, 'conflicts': conflicts, 'place': label(c.cfg)}


def restore(p, prefer_backup=False, on_progress=None):
    """Bring the recordings to this computer; files changed here since the last copy are left alone."""
    c = Copy(p)
    b, folder, m = c.open(create=False)
    todo, conflicts = [], []
    for rel, r in m['files'].items():
        v = c.local.get(rel)
        if v and v['sha256'] == r['sha256']:
            c.synced[rel] = r['sha256']
        elif v and v['sha256'] != c.synced.get(rel) and not prefer_backup:
            conflicts.append(rel)
        else:
            todo.append(rel)
    got = 0
    try:
        for n, rel in enumerate(todo, 1):
            r, dst = m['files'][rel], p.path(*rel.split('/'))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + '.part'
            try:
                if not b.download(f'{folder}/{rel}', tmp):
                    raise PodcastzError(f'{rel} is missing in {label(c.cfg)}')
                if _sha(tmp) != r['sha256']:
                    raise PodcastzError(f'{rel} in {label(c.cfg)} is damaged or not completely uploaded yet')
                os.replace(tmp, dst)
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
            c.synced[rel] = r['sha256']
            got += r['size']
            if on_progress:
                on_progress(n, len(todo))
    finally:
        c.save()
    if not c.pointer:
        c.write_pointer(folder, m)
    return {'copied': len(todo), 'bytes': got, 'conflicts': conflicts, 'place': label(c.cfg)}
