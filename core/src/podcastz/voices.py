"""Choosing the text-to-speech model and voices of a podcast (podcast.json): speakers, single episodes, pronunciation."""
from . import PodcastzError
from .pricing import model_info
from .project import default_tts, default_voices


def choose(cfg, lang, model=None, voices=(), episode_voices=(), pronunciation=None):
    """Apply a choice to a podcast's config (in place, nothing is saved); returns what changed, as text.

    voices: "SPEAKER=VOICE"; episode_voices: "NN:SPEAKER=VOICE", an empty voice means the speaker's usual one;
    pronunciation: {written: spoken}, used by models that take no instructions.
    The settings and voices of the previous provider are put aside in "voice_sets", so switching back finds the
    same voices and the lines already paid for.
    """
    changed = []
    tts = cfg.setdefault('tts', {})
    if model and model != tts.get('model'):
        new, old = model_info(model)['provider'], tts.get('provider')
        if new != old:
            sets = cfg.setdefault('voice_sets', {})
            if old:
                sets[old] = {'tts': tts, 'voices': cfg.get('voices') or {}, 'episodes': cfg.get('episodes') or {}}
            kept = sets.pop(new, None) or {}
            cfg['tts'] = kept.get('tts') or default_tts(model, lang)
            cfg['voices'] = kept.get('voices') or default_voices(model, cfg['speakers'])
            cfg['episodes'] = kept.get('episodes') or {}
            if not sets:
                del cfg['voice_sets']
        cfg['tts']['model'] = model
        changed.append(f'model {model}')
    for item in voices or ():
        who, voice = _speaker_voice(cfg, item, '--voice', 'SPEAKER=VOICE')
        if voice and cfg.setdefault('voices', {}).get(who) != voice:
            cfg['voices'][who] = voice
            changed.append(f'{who} = {voice}')
    for item in episode_voices or ():
        ep, sep, rest = item.partition(':')
        if not sep or not (len(ep) == 2 and ep.isdigit()):
            raise PodcastzError(f'--episode-voice expects NN:SPEAKER=VOICE, got "{item}"')
        who, voice = _speaker_voice(cfg, rest, '--episode-voice', 'NN:SPEAKER=VOICE')
        own = cfg.setdefault('episodes', {}).get(ep, {})
        if voice == own.get(who, ''):
            continue
        if voice:
            cfg['episodes'].setdefault(ep, {})[who] = voice
        else:
            del own[who]
            if not own:
                del cfg['episodes'][ep]
        changed.append(f'{ep} {who} = {voice or "usual voice"}')
    if pronunciation is not None:
        if not isinstance(pronunciation, dict) or not all(isinstance(v, str) for v in pronunciation.values()):
            raise PodcastzError('--pronunciation expects a JSON object {"written": "spoken"}')
        table = {k.strip(): v.strip() for k, v in pronunciation.items() if k.strip() and v.strip()}
        if table != (cfg.get('pronunciation') or {}):
            cfg['pronunciation'] = table
            changed.append(f'pronunciation: {len(table)} entries')
    return changed


def _speaker_voice(cfg, item, option, form):
    if '=' not in item:
        raise PodcastzError(f'{option} expects {form}, got "{item}"')
    who, voice = (s.strip() for s in item.split('=', 1))
    who = who.upper()
    if who not in cfg['speakers']:
        raise PodcastzError(f'Unknown speaker "{who}"; speakers: {", ".join(cfg["speakers"])}')
    return who, voice
