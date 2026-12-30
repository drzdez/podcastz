"""Voices as they are offered to the user: what the provider says, what is measured, and what the user thinks of them.

What the user thinks: a rating of one to three stars, a note, and whether it sounds like a woman or a man.

A setting of the user on this computer (voices.json), the same for all podcasts; nothing of it is sent anywhere.

Woman or man is found out each time a provider's voices are listed, because providers change them: the provider's own
word first, else the pitch measured from its example of the voice (kept in voice-info.json until the example changes,
looked at again after a week), else podcastz's own estimate from pricing.json. The user's word wins over all.
"""
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

from . import PodcastzError, recordings, voice_pitch
from .pricing import PRICING
from .project import load_json, save_json
from .tts import http

GENDERS = ('female', 'male', 'neutral')
MAX_STARS = 3
MAX_NOTE = 500
LOOK_AGAIN = 7 * 24 * 3600


def config_file():
    return os.path.join(os.path.dirname(recordings.config_file()), 'voices.json')


def load():
    """{provider: {voice ID: {stars, note, gender}}}, only what the user has set."""
    f = config_file()
    return load_json(f) if os.path.exists(f) else {}


def save(prov, voice, stars=None, note=None, gender=None):
    """None leaves a value as it is; 0 stars or an empty text removes it. Returns what is now known of the voice."""
    voice = (voice or '').strip()
    if not voice:
        raise PodcastzError('Which voice? Give its ID')
    if stars is not None and not 0 <= stars <= MAX_STARS:
        raise PodcastzError(f'A voice has 0 to {MAX_STARS} stars')
    if gender and gender not in GENDERS:
        raise PodcastzError(f'A voice sounds {", ".join(GENDERS)}, or give an empty text')
    every = load()
    mine = every.setdefault(prov, {}).setdefault(voice, {})
    if note is not None:
        note = ' '.join(note.split())[:MAX_NOTE]
    for key, value in (('stars', stars), ('note', note), ('gender', gender)):
        if value:
            mine[key] = value
        elif value is not None:
            mine.pop(key, None)
    if not mine:
        del every[prov][voice]
    os.makedirs(os.path.dirname(config_file()), exist_ok=True)
    save_json(config_file(), every)
    return mine


def stated(gender):
    """The provider's word for it as one of GENDERS, or ''."""
    g = (gender or '').strip().lower()
    return {'woman': 'female', 'man': 'male', 'non-binary': 'neutral', 'androgynous': 'neutral'}.get(g, g if g in GENDERS else '')


def _measure(url):
    """{url, gender, hz, at} of an example, or None when it cannot be fetched or decoded; never spoils the list."""
    f = None
    try:
        data = http(url, timeout=20, retries=1)
        fd, f = tempfile.mkstemp()
        with os.fdopen(fd, 'wb') as out:
            out.write(data)
        gender, hz = voice_pitch.sounds(f)
        return {'url': url, 'gender': gender, 'hz': hz, 'at': int(time.time())}
    except (PodcastzError, OSError, ValueError):
        return None
    finally:
        if f:
            os.remove(f)


def _measured(prov, voices):
    """{voice ID: gender} from the examples of the given voices."""
    store = os.path.join(os.path.dirname(config_file()), 'voice-info.json')
    try:
        every = load_json(store) if os.path.exists(store) else {}
    except ValueError:
        every = {}
    known = every.setdefault(prov, {})

    def fresh(v):
        k = known.get(v['id'])
        return k and k['url'] == v['preview'] and time.time() - k['at'] < LOOK_AGAIN
    todo = [v for v in voices if v.get('preview') and not fresh(v)]
    if todo:
        with ThreadPoolExecutor(8) as pool:
            for v, found in zip(todo, pool.map(lambda v: _measure(v['preview']), todo)):
                if found:
                    known[v['id']] = found
                elif known.get(v['id'], {}).get('url') != v['preview']:
                    known.pop(v['id'], None)  # another example than the one measured
        os.makedirs(os.path.dirname(store), exist_ok=True)
        save_json(store, every)
    return {v['id']: known[v['id']]['gender'] for v in voices if v['id'] in known}


def described(prov, voices):
    """Provider's voices ({id, name, ...}) with 'gender' and where it comes from ('gender_from': provider, measured,
    estimate, user or ''), and the user's rating; the best rated first, otherwise in the given order."""
    mine, info = load().get(prov, {}), PRICING['providers'][prov].get('voice_info') or {}
    res = []
    for v in voices:
        gender = stated(v.get('gender'))
        res.append({**info.get(v['id'], {}), **v, 'gender': gender, 'gender_from': 'provider' if gender else ''})
    measured = _measured(prov, [v for v in res if not v['gender']])
    for v in res:
        for source, gender in (('measured', measured.get(v['id'])), ('estimate', info.get(v['id'], {}).get('gender'))):
            if not v['gender'] and gender:
                v.update(gender=gender, gender_from=source)
        own = mine.get(v['id'], {})
        v.update(found_gender=v['gender'], found_from=v['gender_from'], stars=own.get('stars', 0), note=own.get('note', ''))
        if own.get('gender'):
            v.update(gender=own['gender'], gender_from='user')
    return sorted(res, key=lambda v: -v['stars'])
