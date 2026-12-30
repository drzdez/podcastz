"""Whether a voice sounds like a woman or a man, measured from a recording when the provider does not say it.

The measure is the pitch of the voice (median of the fundamental frequency). Voices between the usual ranges stay
undecided: a wrong answer is worse than none.
"""
import array
import subprocess

from .audio import _tool

RATE = 8000
SECONDS = 20
FRAME, STEP = 400, 800  # 50 ms every 100 ms
LOWEST, HIGHEST = 70, 350  # Hz
MAN_BELOW, WOMAN_ABOVE = 135, 165  # Hz
FEWEST = 15  # voiced frames


def pitch(path):
    """Median pitch in Hz, or None when there is too little speech."""
    r = subprocess.run([_tool('ffmpeg'), '-v', 'error', '-i', path, '-t', str(SECONDS), '-af', 'lowpass=900',
                        '-ac', '1', '-ar', str(RATE), '-f', 's16le', '-'], capture_output=True)
    a = array.array('h', r.stdout[:len(r.stdout) // 2 * 2])
    shortest, longest = RATE // HIGHEST, RATE // LOWEST
    found = []
    for i in range(0, len(a) - FRAME - longest, STEP):
        w = a[i:i + FRAME + longest:2]  # every other sample is enough under 900 Hz
        n = FRAME // 2
        base = sum(x * x for x in w[:n])
        if base < n * 300 ** 2:  # silence
            continue
        score = {}
        for lag in range(shortest // 2, longest // 2 + 1):
            b = w[lag:lag + n]
            score[lag] = sum(x * y for x, y in zip(w, b)) / ((base * (sum(y * y for y in b) or 1)) ** 0.5)
        best = max(score.values())
        if best < 0.6:  # not a vowel
            continue
        # the shortest of the nearly equal periods; its multiples fit as well
        lag = next(k for k in score if score[k] > 0.85 * best and score[k] >= score.get(k + 1, -1) and score[k] >= score.get(k - 1, -1))
        found.append(RATE / 2 / lag)
    found.sort()
    return found[len(found) // 2] if len(found) >= FEWEST else None


def sounds(path):
    """('female', 'male' or '' when it cannot be told, pitch in Hz or None)"""
    hz = pitch(path)
    return ('' if hz is None or MAN_BELOW <= hz <= WOMAN_ABOVE else 'male' if hz < MAN_BELOW else 'female'), hz and round(hz)
