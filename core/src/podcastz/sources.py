"""sources/index.json: the curated list of a project's sources, shared by the AI session and the app."""
import os

from . import PodcastzError
from .project import load_json, now, save_json

STATUSES = ['proposed', 'approved', 'rejected']


def _path(p):
    return p.path('sources', 'index.json')


def load(p):
    path = _path(p)
    return load_json(path) if os.path.exists(path) else {'sources': []}


def items(p, status=None):
    return [s for s in load(p)['sources'] if not status or s.get('status') == status]


def add(p, title, origin, file=None, kind=None, status='proposed', by='session', note=None, original=None):
    if status not in STATUSES:
        raise PodcastzError(f'Unknown status "{status}". Statuses: {", ".join(STATUSES)}')
    for f in (file, original):
        if f and not os.path.exists(p.path('sources', f)):
            raise PodcastzError(f'sources/{f} does not exist (give the file name relative to sources/)')
    idx = load(p)
    for s in idx['sources']:
        if s.get('origin') == origin and s.get('file') == file:
            raise PodcastzError(f'Source already listed as {s["id"]}')
    n = max((int(s['id'][1:]) for s in idx['sources'] if s.get('id', '').startswith('s')), default=0) + 1
    entry = {'id': f's{n:03d}', 'title': title, 'origin': origin, 'file': file, 'original': original,
             'kind': kind, 'status': status, 'added_by': by, 'added': now(), 'note': note}
    idx['sources'].append({k: v for k, v in entry.items() if v is not None})
    os.makedirs(p.path('sources'), exist_ok=True)
    save_json(_path(p), idx)
    return entry


def set_status(p, sid, status=None, note=None):
    if status and status not in STATUSES:
        raise PodcastzError(f'Unknown status "{status}". Statuses: {", ".join(STATUSES)}')
    idx = load(p)
    for s in idx['sources']:
        if s['id'] == sid:
            if status:
                s['status'] = status
            if note is not None:
                s['note'] = note
            s['updated'] = now()
            save_json(_path(p), idx)
            return s
    raise PodcastzError(f'No source {sid}')


# Files the app can show as text; anything else (PDF, Word, images) opens in the system's default program.
TEXT_EXTENSIONS = {'.md', '.markdown', '.txt', '.csv', '.json', '.html', '.htm', '.xml', '.yaml', '.yml'}
MAX_TEXT_BYTES = 2_000_000


def files(p):
    """Every file under sources/ (except the index), with the source that refers to it."""
    root = p.path('sources')
    if not os.path.isdir(root):
        return []
    refs = {}
    for s in load(p)['sources']:
        for key in ('file', 'original'):
            if s.get(key):
                refs[s[key].replace('\\', '/')] = s['id']
    out = []
    for dirpath, dirnames, names in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith('.'))
        for name in sorted(names):
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root).replace(os.sep, '/')
            if rel == 'index.json' or name.startswith('.'):
                continue
            ext = os.path.splitext(name)[1].lower()
            out.append({'name': rel, 'path': full, 'size': os.path.getsize(full), 'ext': ext,
                        'text': ext in TEXT_EXTENSIONS, 'source': refs.get(rel)})
    return out


def read_text(p, name):
    """The text of a file in sources/ (only text formats, only inside sources/)."""
    root = os.path.realpath(p.path('sources'))
    full = os.path.realpath(os.path.join(root, name))
    if os.path.commonpath([root, full]) != root or not os.path.isfile(full):
        raise PodcastzError(f'No file sources/{name}')
    if os.path.splitext(full)[1].lower() not in TEXT_EXTENSIONS:
        raise PodcastzError(f'sources/{name} is not a text file; open it in its own program')
    if os.path.getsize(full) > MAX_TEXT_BYTES:
        raise PodcastzError(f'sources/{name} is too large to show here; open it in its own program')
    with open(full, encoding='utf-8', errors='replace') as f:
        return f.read()
