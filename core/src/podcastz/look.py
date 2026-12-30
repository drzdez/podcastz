"""How a podcast looks in lists: a short description, an icon (emoji) and a picture.

In podcast.json: `description`, `icon`, `cover` (id of a built-in picture, or the file name of an own one in the podcast
folder). All are optional: what is not chosen is suggested from the title, description and episode titles.
"""
import base64
import binascii
import hashlib
import json
import os
import re
import unicodedata
from functools import lru_cache
from importlib import resources

from . import PodcastzError
from .project import save_json

KEYS = ('description', 'icon', 'cover')
MAX_DESCRIPTION, MAX_ICON, MAX_COVER = 300, 16, 5_000_000
DEFAULT = 'podcast'
OWN_RE = re.compile(r'cover\.(png|jpg|webp)')


def _data(*parts):
    return resources.files('podcastz').joinpath('data', *parts)


@lru_cache(maxsize=1)
def themes():
    return {t['id']: t for t in json.loads(_data('covers.json').read_text(encoding='utf-8'))['themes']}


def _words(text):
    plain = ''.join(c for c in unicodedata.normalize('NFKD', text.lower()) if not unicodedata.combining(c))
    return ' ' + ' '.join(re.findall(r'[a-z0-9]+', plain)) + ' '


def suggest(title, description='', episodes=()):
    """Id of the built-in picture that fits best; the title counts most, episode titles only add up."""
    texts = [(6, _words(title)), (3, _words(description)), *((1, _words(e)) for e in episodes)]
    best, points = DEFAULT, 0
    for tid, t in themes().items():
        def hits(keys, text):
            return sum(f' {k[1:]} ' in text if k[0] == '=' else f' {k}' in text for k in keys)
        found = sum(w * (hits(t['keywords'], text) + (0.5 if hits(t.get('weak', ()), text) else 0)) for w, text in texts)
        if found > points:
            best, points = tid, found
    return best


def _type(data):
    return ('png' if data.startswith(b'\x89PNG\r\n\x1a\n') else 'jpg' if data.startswith(b'\xff\xd8\xff')
            else 'webp' if data[:4] == b'RIFF' and data[8:12] == b'WEBP' else None)


def _own(p):
    """Path of the own picture, None when there is none."""
    name = p.cfg.get('cover')
    file = p.path(name) if isinstance(name, str) and OWN_RE.fullmatch(name) else None
    return file if file and os.path.isfile(file) else None


def of(p):
    """`chosen` lists what the user set; the rest is suggested. `version` changes with the picture."""
    text = lambda key, limit: ' '.join(str(p.cfg.get(key) or '').split())[:limit]
    description, icon, cover, own = text('description', MAX_DESCRIPTION), text('icon', MAX_ICON), p.cfg.get('cover'), _own(p)
    known = isinstance(cover, str) and cover in themes()
    base = cover if known else None
    if not base and not (icon and own):
        base = suggest(str(p.cfg.get('title') or p.slug), description, [p.title(md) for md in p.episodes()])
    chosen = [k for k, on in zip(KEYS, (description, icon, own or known), strict=True) if on]
    return {'description': description, 'icon': icon or themes()[base]['icon'], 'cover': 'own' if own else base, 'chosen': chosen,
            'version': f'own-{os.stat(own).st_mtime_ns}' if own else base}


def picture(p, look=None):
    """(file name for a package, bytes)"""
    look = look or of(p)
    if look['cover'] == 'own':
        file = _own(p)
        with open(file, 'rb') as f:
            data = f.read(MAX_COVER + 1)
        if _type(data) and len(data) <= MAX_COVER:
            return f'cover.{_type(data)}', data
        look = {'cover': suggest(str(p.cfg.get('title') or p.slug), look['description'])}
    return 'cover.png', builtin(look['cover'])


def builtin(tid):
    return _data('covers', tid + '.png').read_bytes()


def data_uri(name, data):
    kind = name.rsplit('.', 1)[1]
    return f'data:image/{"jpeg" if kind == "jpg" else kind};base64,{base64.b64encode(data).decode()}'


def fingerprint(p):
    look = of(p)
    return hashlib.sha1(json.dumps([look['description'], look['icon']], ensure_ascii=False).encode() + picture(p, look)[1]).hexdigest()


def change(p, description=None, icon=None, cover=None, image=None):
    """None leaves it, '' returns to the suggestion. `cover` is a built-in id, `image` the bytes (or base64) of an own picture."""
    new = {}
    if description is not None:
        new['description'] = ' '.join(description.split())
        if len(new['description']) > MAX_DESCRIPTION:
            raise PodcastzError(f'The description is too long, at most {MAX_DESCRIPTION} characters')
    if icon is not None:
        new['icon'] = icon.strip()
        if len(new['icon']) > MAX_ICON or re.search(r'\s', new['icon']):
            raise PodcastzError('The icon is one emoji (or one or two letters)')
    if cover is not None:
        new['cover'] = cover.strip()
        if new['cover'] and new['cover'] not in themes():
            raise PodcastzError(f'Unknown picture "{cover}"; choose one of: {", ".join(themes())}')
    if image is not None:
        if isinstance(image, str):
            try:
                image = base64.b64decode(image.split(',', 1)[-1], validate=False)
            except (binascii.Error, ValueError):
                raise PodcastzError('The picture could not be read') from None
        kind = _type(image)
        if not kind:
            raise PodcastzError('The picture must be PNG, JPEG or WebP')
        if len(image) > MAX_COVER:
            raise PodcastzError(f'The picture is too large, at most {MAX_COVER // 1_000_000} MB')
        new['cover'] = f'cover.{kind}'
        old = _own(p)
        part = p.path(new['cover'] + '.part')
        with open(part, 'wb') as f:
            f.write(image)
        os.replace(part, p.path(new['cover']))
        if old and os.path.basename(old) != new['cover']:
            os.remove(old)
    for k, v in new.items():
        if v:
            p.cfg[k] = v
        else:
            p.cfg.pop(k, None)
    if new:
        save_json(p.path('podcast.json'), p.cfg)
    return of(p)
