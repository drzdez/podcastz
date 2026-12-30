"""A short example of each voice in the language of the podcast, to hear before choosing it.

A line of the podcast already recorded with the voice costs nothing. Otherwise one sentence of the script is recorded
once, for a fraction of a cent, and kept for all podcasts in that language next to the user's settings.
"""
import base64
import hashlib
import os
import re

from . import recordings
from .pricing import cost, provider
from .project import Project, done
from .tts import synthesize

LONGEST = 200
# before there is a script
SENTENCES = {
    'cs': 'Dobrý den, takhle zním. Za chvíli vám vysvětlím něco nového, klidně a srozumitelně, a na konci to spolu shrneme.',
    'en': 'Hello, this is how I sound. In a moment I will explain something new, calmly and clearly, and then we will sum it up.',
}


def _folder(prov, lang):
    return os.path.join(os.path.dirname(recordings.config_file()), 'voice-examples', f'{prov}-{lang}')


def _file(prov, lang, voice):
    name = voice if re.fullmatch(r'[A-Za-z0-9_-]+', voice) else hashlib.sha1(voice.encode()).hexdigest()
    return os.path.join(_folder(prov, lang), name + '.mp3')


def _plans(p):
    for md in p.episodes(None):
        try:
            yield p.plan(md)
        except Exception:  # voices not chosen yet
            continue


def recorded(p):
    """{voice: recording} of lines of this podcast, long enough to judge the voice."""
    res = {}
    for plan in _plans(p):
        for _, text, voice, seg in plan:
            if voice not in res and 60 <= len(text) <= 400 and done(seg):
                res[voice] = seg
    return res


def text(p):
    lines = [p.spoken(t) for md in p.episodes(None) for _, t in p.lines(md)]
    for line in sorted((t for t in lines if len(t) >= 60), key=lambda t: len(t) > LONGEST):
        if len(line) <= LONGEST:
            return line
        whole = ''
        for sentence in re.findall(r'.+?[.!?…]+(?:\s+|$)', line):
            if len(whole + sentence) > LONGEST:
                break
            whole += sentence
        if len(whole) >= 60:
            return whole.strip()
    return SENTENCES.get(p.lang) or SENTENCES['en']


def find(p, prov, voice):
    """The recording to play, or None. Lines are looked up with the saved model, p may have another one just tried."""
    saved = Project(p.dir)
    if saved.tts.get('model') and prov == provider(saved.tts['model']) and (seg := recorded(saved).get(voice)):
        return seg
    f = _file(prov, p.lang, voice)
    return f if done(f) else None


def available(p, prov):
    """IDs of the voices that can be heard in the podcast's language at once."""
    folder = _folder(prov, p.lang)
    kept = {f[:-4] for f in os.listdir(folder) if f.endswith('.mp3') and done(os.path.join(folder, f))} if os.path.isdir(folder) else set()
    return sorted(kept | set(recorded(p) if prov == provider(p.tts['model']) else ()))


def price(p, model):
    return cost(len(text(p)), model, p.lang)


def record(p, voice):
    """Record the example with the model set in p; paid."""
    f = _file(provider(p.tts['model']), p.lang, voice)
    synthesize(p, p.cfg['speakers'][0], voice, text(p), '', '', f)
    return f


def as_uri(path):
    with open(path, 'rb') as f:
        return 'data:audio/mpeg;base64,' + base64.b64encode(f.read()).decode()
