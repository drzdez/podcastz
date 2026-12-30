"""Loudness normalization, concatenation and probing via ffmpeg / ffprobe."""
import hashlib
import io
import os
import shutil
import subprocess
import wave

from . import PodcastzError
from .project import done, save_json


# Constant bitrate: with a variable one, players land up to seconds away from the line they jump to.
# Synthetic voices leave stretches of exact digital silence. Bluetooth headphones, amplifiers and cars mute on it and
# wake up late, which swallows the next words, so a faint noise is mixed in. About -54 dBFS kept every word in a
# listening test on a Bluetooth amplifier; -61 dBFS did not.
NOISE = 'aeval=val(ch)+0.00345*(2*random(0)-1):c=same'
# The same devices need a moment at the beginning, so every episode starts with a second of that noise.
LEAD = 1.0  # seconds
# A part of every episode's manifest: episodes made with another encoding are offered for assembling again (free).
ENCODING = 'mp3 cbr, noise floor -54 dBFS, lead-in 1 s'


def _tool(name):
    exe = shutil.which(name)
    if not exe:
        raise PodcastzError(f'{name} not found on PATH (install ffmpeg)')
    return exe


def ffmpeg(*args):
    subprocess.run([_tool('ffmpeg'), '-hide_banner', '-loglevel', 'error', '-y', *args], check=True)


def duration(path):
    if not os.path.exists(path):
        return 0.0
    r = subprocess.run([_tool('ffprobe'), '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def join(p, parts, out):
    """Join recordings of parts of one line, evened out in loudness, with a short pause between them."""
    a = p.cfg['audio']
    chains = [f'[{i}:a]loudnorm={a["loudnorm"]},aresample={a["sample_rate"]},aformat=channel_layouts=mono'
              + (',apad=pad_dur=0.25' if i < len(parts) - 1 else '') + f'[p{i}]' for i in range(len(parts))]
    labels = ''.join(f'[p{i}]' for i in range(len(parts)))
    ffmpeg(*[x for f in parts for x in ('-i', f)], '-filter_complex',
           ';'.join(chains) + f';{labels}concat=n={len(parts)}:v=0:a=1', '-codec:a', 'libmp3lame', '-b:a', '128k', out)


def wav_seconds(path):
    with wave.open(path, 'rb') as w:
        return w.getnframes() / w.getframerate()


def normalized(p, segments):
    """Loudness-normalized WAV for each segment (cached under cache/norm)."""
    a = p.cfg['audio']
    tag = hashlib.sha1(f'{a["loudnorm"]}|{a["sample_rate"]}|{a["channels"]}'.encode()).hexdigest()[:6]
    wavs = []
    for seg in segments:
        norm_dir = p.path('cache', 'norm', os.path.basename(os.path.dirname(seg)))
        os.makedirs(norm_dir, exist_ok=True)
        wav = os.path.join(norm_dir, f'{os.path.basename(seg)[:-4]}-{tag}.wav')
        if not done(wav):
            ffmpeg('-i', seg, '-af', 'loudnorm=' + a['loudnorm'],
                   '-ar', str(a['sample_rate']), '-ac', str(a['channels']), wav)
        wavs.append(wav)
    return wavs


def mix(p, segments, out):
    """Loudness-normalize each segment (cached WAV), concat, encode MP3."""
    a = p.cfg['audio']
    wavs = normalized(p, segments)
    lst = p.path('cache', 'norm', 'concat.txt')
    with io.open(lst, 'w', encoding='utf-8', newline='\n') as f:
        for w in wavs:
            f.write("file '" + w.replace('\\', '/').replace("'", "'\\''") + "'\n")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    part = out + '.part'  # a failure (a full disk) leaves the older episode as it was
    try:
        ffmpeg('-f', 'concat', '-safe', '0', '-i', lst, '-af', f'adelay={round(LEAD * 1000)}:all=1,{NOISE}',
               '-codec:a', 'libmp3lame', '-b:a', str(a.get('mp3_bitrate', '96k')), '-ac', str(a['channels']), '-f', 'mp3', part)
        os.replace(part, out)
    finally:
        if os.path.exists(part):
            os.remove(part)
    return out


def manifest(p, md, wavs):
    """Timing of every replica and chapter in the mixed episode (seconds from the start).

    The first replica includes the lead-in, so a jump to the beginning plays it too.
    """
    lines, t = [], 0.0
    for (who, text), wav in zip(p.lines(md), wavs):
        d = wav_seconds(wav) + (0 if lines else LEAD)
        lines.append({'index': len(lines) + 1, 'speaker': who, 'start': round(t, 2), 'end': round(t + d, 2),
                      'text': text})
        t += d
    chapters = []
    for item in p.outline(md):
        if item['type'] == 'chapter':
            start = lines[item['next_line'] - 1]['start'] if item['next_line'] <= len(lines) else round(t, 2)
            chapters.append({'title': item['title'], 'start': start, 'first_line': item['next_line']})
    return {'schema': 1, 'episode': md[:-3], 'title': p.title(md), 'duration': round(t, 2), 'chapters': chapters, 'lines': lines,
            'production': production(p, md, t)}


def production(p, md, seconds):
    """How the episode's audio was made: script and segment fingerprints, TTS provider, model, voices,
    characters and the price at the rates in pricing.json (an estimate of what the whole episode costs)."""
    from datetime import datetime, timezone

    from . import __version__
    from .pricing import PRICING, model_info, provider

    plan = p.plan(md)
    model = p.tts['model']
    chars = sum(len(text) for _, text, _, _ in plan)
    info = model_info(model)
    if 'usd_per_audio_minute' in info:
        usd = seconds / 60 * info['usd_per_audio_minute']
    else:
        usd = chars / 1000 * info['usd_per_1k_chars']
    with io.open(p.path('text', md), 'rb') as f:
        script_sha = hashlib.sha256(f.read().replace(b'\r\n', b'\n')).hexdigest()
    voices = {}
    for who, _, voice, _ in plan:
        voices.setdefault(who, voice)
    return {'created': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'podcastz': __version__,
            'provider': provider(model), 'model': model, 'language': p.lang, 'voices': voices,
            'tts_settings': {k: v for k, v in p.tts.items() if k not in ('model',)},
            'encoding': ENCODING, 'characters': chars, 'usd': round(usd, 4), 'prices_as_of': PRICING.get('as_of'),
            'script_sha256': script_sha, 'segments_sha256': segments_sha(plan)}


def segments_sha(plan):
    """Fingerprint of the recordings an episode is made of."""
    return hashlib.sha256('\n'.join(os.path.basename(seg) for *_, seg in plan).encode()).hexdigest()


def mix_episode(p, md, out_dir=None):
    """Mix one episode from cached segments and write its timing manifest next to the MP3.

    Returns the MP3 path, or None if segments are missing.
    """
    plan = p.plan(md)
    if any(not done(seg) for *_, seg in plan):
        return None
    out = os.path.join(out_dir or p.path('audio'), md[:-3] + '.mp3')
    segments = [seg for *_, seg in plan]
    mix(p, segments, out)
    save_json(out[:-4] + '.json', manifest(p, md, normalized(p, segments)))
    return out
