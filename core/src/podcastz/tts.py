"""TTS providers (OpenAI, ElevenLabs) and segment generation with progress callbacks."""
import json
import os
import re
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request

from . import PodcastzError
from . import secrets_store
from .audio import join
from .pricing import PRICING, model_info, provider
from .project import done

ELEVENLABS_API = 'https://api.elevenlabs.io/v1'
OPENAI_SPEECH = 'https://api.openai.com/v1/audio/speech'


class AccountError(PodcastzError):
    """The key or the credit is the problem: every other line would fail the same way."""


def api_key(prov):
    return secrets_store.get(prov)


def http(url, data=None, headers=None, timeout=180, retries=3):
    for a in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=headers or {})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            body = ''
            try:
                body = e.read().decode('utf-8', 'replace')[:300]
            except Exception:
                pass
            if e.code in (429, 500, 502, 503) and a < retries - 1:
                time.sleep(5 * (a + 1))
                continue
            hint = ''
            if 'quota' in body or 'credit' in body:
                hint = 'The credit of your text-to-speech account is used up: add some at the provider, then continue here. '
            elif e.code == 401:
                hint = ('The provider rejected the key (expired, deleted or without rights): create a new one there and save '
                        'it in Settings. A PODCASTZ_<PROVIDER>_API_KEY variable wins over the stored key. ')
            error = AccountError if hint or e.code in (402, 403) else PodcastzError
            raise error(f'{hint}[TTS API HTTP {e.code}: {" ".join(body.split())}]') from None
        except (urllib.error.URLError, TimeoutError) as e:
            if a < retries - 1:
                time.sleep(5)
                continue
            raise PodcastzError(f'TTS API unreachable: {e}') from None


def _elevenlabs(p, speaker, voice, text, prev, nxt):
    t, info = p.tts, model_info(p.tts['model'])
    payload = {'text': text, 'model_id': t['model'], 'voice_settings': t['voice_settings']}
    ctx = t.get('context_chars', 300)
    if ctx and info.get('supports_context', True):
        if prev:
            payload['previous_text'] = prev[-ctx:]
        if nxt:
            payload['next_text'] = nxt[:ctx]
    if info.get('supports_language_code'):
        payload['language_code'] = p.lang
    return http(f'{ELEVENLABS_API}/text-to-speech/{voice}?output_format={t["output_format"]}',
                data=json.dumps(payload).encode('utf-8'),
                headers={'xi-api-key': api_key('elevenlabs'), 'Content-Type': 'application/json'})


def _openai(p, speaker, voice, text, prev, nxt):
    t = p.tts
    payload = {'model': t['model'], 'voice': voice, 'input': text, 'response_format': t['output_format']}
    instr = p.instructions(speaker)
    if instr and model_info(t['model']).get('supports_instructions'):
        payload['instructions'] = instr
    return http(OPENAI_SPEECH, data=json.dumps(payload).encode('utf-8'),
                headers={'Authorization': 'Bearer ' + api_key('openai'), 'Content-Type': 'application/json'})


SYNTH = {'elevenlabs': _elevenlabs, 'openai': _openai}


def synthesize(p, speaker, voice, text, prev, nxt, out):
    audio = SYNTH[provider(p.tts['model'])](p, speaker, voice, text, prev, nxt)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out + '.part', 'wb') as f:
        f.write(audio)
    os.replace(out + '.part', out)


def generate(p, plan, on_progress=None, should_stop=None):
    """Generate missing segments of one episode plan; returns characters sent.

    on_progress(index, total, chars_sent) is called after each line;
    should_stop() lets a caller (the app) cancel between lines.
    """
    sent = 0
    for i, (who, txt, voice, seg) in enumerate(plan):
        if should_stop and should_stop():
            break
        if not done(seg):
            prev = plan[i - 1][1] if i > 0 else ''
            nxt = plan[i + 1][1] if i < len(plan) - 1 else ''
            synthesize(p, who, voice, txt, prev, nxt, seg)
            sent += len(txt)
        if on_progress:
            on_progress(i + 1, len(plan), sent)
    return sent


def regenerate(p, plan, indexes, on_progress=None):
    """Generate the given lines (0-based) again although they are cached; returns characters sent.

    The old recording stays in place until the new one has arrived.
    """
    sent, seen = 0, set()
    for n, i in enumerate(indexes):
        who, txt, voice, seg = plan[i]
        if seg not in seen:  # the same text twice in an episode is one segment
            seen.add(seg)
            synthesize(p, who, voice, txt, plan[i - 1][1] if i else '', plan[i + 1][1] if i + 1 < len(plan) else '', seg)
            drop_normalized(p, seg)
            sent += len(txt)
        if on_progress:
            on_progress(n + 1, len(indexes), sent)
    return sent


def add_missing(p, plan, i, missing):
    """Record the phrase that line i leaves out on its own and join it to the recording; returns characters sent.

    A phrase missing in the middle needs the text around it recorded anew. Returns 0 when it cannot be done.
    """
    who, text, voice, seg = plan[i]
    text = unicodedata.normalize('NFC', text)
    m = re.search(r'\W+'.join(re.escape(w) for w in missing.split()), text)
    if not m:
        return 0
    end = m.end() + len(re.match(r'\W*', text[m.end():]).group())
    before, phrase, after = text[:m.start()].strip(), text[m.start():end].strip(), text[end:].strip()
    before = before if re.search(r'\w', before) else ''
    if not before and not after:
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        files, sent = [], 0
        for n, (part, prev, nxt) in enumerate(((before, '', phrase), (phrase, before, after), (after, phrase, ''))):
            if not part:
                continue
            if part != phrase and not (before and after):
                files.append(seg)  # the recording holds all but the phrase
                continue
            f = os.path.join(tmp, f'{n}.mp3')
            synthesize(p, who, voice, part, prev, nxt, f)
            files.append(f)
            sent += len(part)
        joined = os.path.join(os.path.dirname(seg), os.path.basename(seg)[:-4] + '.joined.mp3')
        join(p, files, joined)
        os.replace(joined, seg)
    drop_normalized(p, seg)
    return sent


def drop_normalized(p, seg):
    """Forget the loudness-normalized copies of a segment that was generated again."""
    folder = p.path('cache', 'norm', os.path.basename(os.path.dirname(seg)))
    key = os.path.basename(seg)[:-4]
    for f in os.listdir(folder) if os.path.isdir(folder) else []:
        if f.startswith(key + '-'):
            os.remove(os.path.join(folder, f))


def list_voices(prov, lang=None, prefer=None):
    """Voices of the account; lang keeps only voices in that language, prefer picks the language of the preview."""
    if prov == 'openai':
        return [{'id': v, 'name': v, 'languages': ['any']} for v in PRICING['providers']['openai']['voices']]
    data = json.loads(http(f'{ELEVENLABS_API}/voices', headers={'xi-api-key': api_key('elevenlabs')}))
    res = []
    for v in data['voices']:
        labels = v.get('labels') or {}
        langs = {labels.get('language', '')} | {x.get('language', '') for x in v.get('verified_languages') or []}
        langs.discard('')
        if lang and lang not in langs:
            continue
        verified = {x.get('language'): x.get('preview_url') for x in v.get('verified_languages') or []}
        res.append({'id': v['voice_id'], 'name': v['name'], 'languages': sorted(langs),
                    'gender': labels.get('gender', ''),
                    'preview': verified.get(lang or prefer) or v.get('preview_url') or ''})
    return res
