"""Check that generated lines say the whole text: transcribe each cached segment locally and compare.

Text-to-speech models sometimes leave out a sentence, mostly the last one. The transcription runs in ffmpeg
(8.0 or newer, built with whisper.cpp) with a model file downloaded once; nothing is sent anywhere and it
costs nothing. Results are kept in cache/verify.json by segment, so a segment is transcribed only once.
"""
import difflib
import hashlib
import os
import re
import subprocess
import sys
import unicodedata
import urllib.request

from . import PodcastzError
from .audio import _tool
from .project import done, load_json, save_json

MODEL = 'ggml-large-v3-turbo-q5_0.bin'
MODEL_URL = 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/' + MODEL
MODEL_SHA256 = '394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2'
MODEL_BYTES = 574041195
MIN_RUN = 3  # words missing in a row; shorter runs are mostly mishearing
RULES = 2  # raise when missing_words changes: stored transcripts are then compared again
NUMBER_RUN = 7  # next to a number written in digits ("1890" is four words in the script)


# ---------- model ----------

def model_dir():
    if sys.platform == 'win32':
        base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~\\AppData\\Local')
    elif sys.platform == 'darwin':
        base = os.path.expanduser('~/Library/Application Support')
    else:
        base = os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share')
    return os.path.join(base, 'podcastz', 'models')


def model_path():
    return os.environ.get('PODCASTZ_WHISPER_MODEL') or os.path.join(model_dir(), MODEL)


def model_ready():
    return os.path.isfile(model_path())


def download_model(on_progress=None):
    """Fetch the speech recognition model and check its fingerprint."""
    path = os.path.join(model_dir(), MODEL)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    digest, got = hashlib.sha256(), 0
    try:
        with urllib.request.urlopen(MODEL_URL, timeout=60) as r, open(path + '.part', 'wb') as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
                digest.update(chunk)
                got += len(chunk)
                if on_progress:
                    on_progress(got, MODEL_BYTES)
    except OSError as e:
        raise PodcastzError(f'The speech recognition model could not be downloaded: {e}') from None
    if digest.hexdigest() != MODEL_SHA256:
        os.remove(path + '.part')
        raise PodcastzError('The downloaded speech recognition model is damaged; try again')
    os.replace(path + '.part', path)
    return path


def supported():
    """Whether this ffmpeg has the transcription filter."""
    try:
        r = subprocess.run([_tool('ffmpeg'), '-hide_banner', '-h', 'filter=whisper'], capture_output=True, text=True,
                           encoding='utf-8', errors='replace')
    except PodcastzError:
        return False
    return 'whisper.cpp' in r.stdout


def transcribe(segment, language):
    model = os.path.abspath(model_path())
    # run in the model's folder: a Windows path (colon, backslashes) cannot be written in a filter reliably
    r = subprocess.run([_tool('ffmpeg'), '-hide_banner', '-loglevel', 'error', '-i', os.path.abspath(segment), '-af',
                        'aresample=16000,apad=pad_dur=1,'
                        f'whisper=model={os.path.basename(model)}:language={language}:queue=120:destination=-:format=text',
                        '-f', 'null', '-'], cwd=os.path.dirname(model), capture_output=True)
    if r.returncode:
        raise PodcastzError('Transcription failed: ' + r.stderr.decode('utf-8', 'replace').strip()[-300:])
    return ' '.join(r.stdout.decode('utf-8', 'replace').split())


# ---------- comparison ----------

def words(text):
    text = unicodedata.normalize('NFD', text.lower())
    return re.findall(r'\w+', ''.join(c for c in text if not unicodedata.combining(c)))


def missing_words(text, heard):
    """The words of the script (as a phrase) that the recording leaves out, or '' when it is complete.

    Words are aligned by similarity, so a misheard word is not a missing one. At the end of the line, where the
    voice leaves words out most often, a single word is enough.
    """
    a, b = words(text), words(heard)
    original = re.findall(r'\w+', unicodedata.normalize('NFC', text))
    if not a:
        return ''
    if not b:
        return text
    gap, n, m, seen = 0.7, len(a), len(b), {}

    def differ(x, y):
        if x == y:
            return 0
        if (x, y) not in seen:
            seen[x, y] = 1.2 * (1 - difflib.SequenceMatcher(None, x, y, autojunk=False).ratio())
        return seen[x, y]

    cost = [[j * gap for j in range(m + 1)]]
    step = [['i'] * (m + 1)]
    for i in range(1, n + 1):
        cost.append([i * gap] + [0] * m)
        step.append(['d'] * (m + 1))
        for j in range(1, m + 1):
            cost[i][j], step[i][j] = min((cost[i - 1][j - 1] + differ(a[i - 1], b[j - 1]), 'm'),
                                         (cost[i - 1][j] + gap, 'd'), (cost[i][j - 1] + gap, 'i'))
    i, j, path = n, m, []
    while i or j:
        kind = step[i][j] if i and j else ('d' if i else 'i')
        i, j = i - (kind != 'i'), j - (kind != 'd')
        path.append((kind, i, j))
    path.reverse()

    best, k = (0, 0), 0
    while k < len(path):
        if path[k][0] != 'd':
            k += 1
            continue
        start = k
        while k < len(path) and path[k][0] == 'd':
            k += 1
        around = [b[p[2]] for p in path[max(0, start - 2):start] + path[k:k + 2] if p[0] != 'd']
        need = NUMBER_RUN if any(w.isdigit() or sum(c.isdigit() for c in w) > 1 for w in around) else MIN_RUN
        if k == len(path) and need == MIN_RUN and not _run_together(a, path[start][1], b):
            need = 1
        if k - start >= need and k - start > best[1] - best[0]:
            best = (path[start][1], path[start][1] + k - start)
    if best == (0, 0):
        return ''
    return ' '.join((original if len(original) == n else a)[best[0]:best[1]])


def _run_together(a, start, b):
    """The last words of the script are heard as one: "C.I.P." as "CIP"."""
    return any(difflib.SequenceMatcher(None, ''.join(a[i:]), b[-1], autojunk=False).ratio() > 0.75
               for i in range(max(0, start - 3), start + 1))


# ---------- results ----------

def _stamp(segment):
    s = os.stat(segment)
    return [int(s.st_mtime), s.st_size]


class Results:
    """What is known about the project's segments; a segment generated again counts as not checked."""

    def __init__(self, p):
        self.file = p.path('cache', 'verify.json')
        self.data = load_json(self.file) if os.path.isfile(self.file) else {}
        if any(r.get('rules') != RULES for r in self.data.values()):
            self._compare_again(p)

    def _compare_again(self, p):
        """Apply the current rules to transcripts stored by an older version; nothing is transcribed."""
        try:
            lines = [(seg, text) for md in p.episodes() for _, text, _, seg in p.plan(md)]
        except PodcastzError:
            return
        fresh = {}
        for seg, text in lines:
            r = self.get(seg)
            if r:
                fresh[self.key(seg)] = {**r, 'missing': missing_words(text, r['heard']), 'rules': RULES}
        self.data = fresh  # without the lines that are no longer in the scripts
        self.save()

    @staticmethod
    def key(segment):
        # the same line in two episodes is two recordings with the same file name
        return os.path.basename(os.path.dirname(segment)) + '/' + os.path.basename(segment)[:-4]

    def get(self, segment):
        """{'missing': phrase or '', 'heard': transcript}, or None when the segment is not checked."""
        r = self.data.get(self.key(segment)) or self.data.get(os.path.basename(segment)[:-4])  # 0.1.11 had no episode
        return r if r and done(segment) and r.get('stamp') == _stamp(segment) else None

    def check(self, segment, text, language):
        heard = transcribe(segment, language)
        r = {'missing': missing_words(text, heard), 'heard': heard, 'stamp': _stamp(segment), 'rules': RULES}
        self.data[self.key(segment)] = r
        return r

    def save(self):
        os.makedirs(os.path.dirname(self.file), exist_ok=True)
        save_json(self.file, self.data)
