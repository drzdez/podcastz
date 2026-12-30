"""A podcast as one ZIP for players (the phone app): audio, episode manifests and podcast.json with the order.

The format is described in schemas/podcast-package.schema.json. Only what a listener needs goes in: no sources,
notes, voices, prices or settings.
"""
import hashlib
import json
import os
import zipfile

from . import PodcastzError, look
from .project import load_json, now

SCHEMA = 1
SUFFIX = '.podcast.zip'
FOR_PLAYERS = ('schema', 'episode', 'title', 'duration', 'chapters', 'lines')


def _sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def pack(p, out=None, episodes=None):
    """Write the package; returns {file, bytes, episodes, missing (no audio), untimed (audio without a manifest)}."""
    out = os.path.abspath(out or p.path('delivery', p.slug + SUFFIX))
    if os.path.isdir(out):
        out = os.path.join(out, p.slug + SUFFIX)
    listed, files, missing, untimed = [], [], [], []
    for md in p.episodes(episodes):
        eid, mp3 = md[:-3], p.path('audio', md[:-3] + '.mp3')
        if not os.path.isfile(mp3):
            missing.append(eid)
            continue
        entry = {'id': eid, 'title': p.title(md), 'audio': eid + '.mp3', 'duration': None}
        man = mp3[:-4] + '.json'
        if os.path.isfile(man):
            made = {'schema': SCHEMA, **load_json(man)}
            entry.update(title=made.get('title') or entry['title'], manifest=eid + '.json', duration=made.get('duration'))
            files.append((eid + '.json', {k: made[k] for k in FOR_PLAYERS if k in made}))
        else:
            untimed.append(eid)
        entry['sha256'] = _sha256(mp3)
        listed.append(entry)
        files.append((eid + '.mp3', mp3))
    if not listed:
        raise PodcastzError('No episode has audio yet; generate it first')
    seen = look.of(p)
    cover, image = look.picture(p, seen)
    files.append((cover, image))
    about = {'schema': SCHEMA, 'id': p.slug, 'title': p.cfg.get('title') or p.slug, 'description': seen['description'],
             'icon': seen['icon'], 'cover': cover, 'language': p.lang, 'created': now(), 'episodes': listed}
    os.makedirs(os.path.dirname(out), exist_ok=True)
    part = out + '.part'
    try:
        with zipfile.ZipFile(part, 'w', zipfile.ZIP_DEFLATED) as z:
            for name, content in [('podcast.json', about), *files]:
                if isinstance(content, dict):
                    z.writestr(name, json.dumps(content, ensure_ascii=False, indent=1))
                elif isinstance(content, bytes):
                    z.writestr(name, content, zipfile.ZIP_STORED)
                else:
                    z.write(content, name, zipfile.ZIP_STORED)  # audio is compressed already
        os.replace(part, out)
    finally:
        if os.path.exists(part):
            os.remove(part)
    return {'file': out, 'bytes': os.path.getsize(out), 'episodes': [e['id'] for e in listed], 'missing': missing, 'untimed': untimed}
