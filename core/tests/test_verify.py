import os
import shutil
import subprocess

import pytest

from podcastz import cli, tts, verify
from podcastz.project import create
from podcastz.verify import Results, missing_words

OLD, NEW = b'old' * 1000, b'new' * 1000  # smaller files count as unfinished
SCRIPT = """# Episode 01 – How DNS works

MODERATOR: Who answers the question? That is what we want to know.
GUEST: A resolver. It asks the other servers for you.
MODERATOR: Thank you.
"""


@pytest.fixture
def project(tmp_path, monkeypatch):
    p = create(str(tmp_path / 'how-dns-works'), language_code='en')
    with open(p.path('text', '01-dns.md'), 'w', encoding='utf-8') as f:
        f.write(SCRIPT)
    for *_, seg in p.plan('01-dns.md'):
        os.makedirs(os.path.dirname(seg), exist_ok=True)
        with open(seg, 'wb') as f:
            f.write(OLD)
    monkeypatch.setattr(verify, 'supported', lambda: True)
    monkeypatch.setattr(verify, 'model_ready', lambda: True)
    monkeypatch.setattr(cli, 'mix_episode', lambda p, md: None)
    return p


@pytest.mark.parametrize('text, heard, missing', [
    ('Who answers? That is what we want to know.', 'Who answers?', 'That is what we want to know'),
    ('So listen to me. It is a server.', 'It is a server.', 'So listen to me'),
    ('Who answers the question?', 'Who answers a question', ''),
    ('A resolver asks.', 'The resolve asks', ''),
    ('It was in eighteen hundred and ninety five.', 'It was in 1895.', ''),
    ('It is an em one hundred thirty four gun.', 'It is an M134 gun.', ''),
    ('Příliš žluťoučký kůň. Úpěl ďábelské ódy.', 'Příliš žluťoučký kůň.', 'Úpěl ďábelské ódy'),
    ('Thank you.', '', 'Thank you.'),
])
def test_missing_words(text, heard, missing):
    assert missing_words(text, heard) == missing


def test_same_line_in_two_episodes_is_two_recordings(project, monkeypatch):
    monkeypatch.setattr(verify, 'transcribe', lambda seg, lang: 'Thank you.')
    results, segments = Results(project), []
    for n, episode in enumerate(('01-dns', '02-http'), 1):
        seg = project.path('cache', 'tts', episode, 'same.mp3')
        os.makedirs(os.path.dirname(seg), exist_ok=True)
        with open(seg, 'wb') as f:
            f.write(b'x' * 1000 * (n + 1))
        results.check(seg, 'Thank you.', 'en')
        segments.append(seg)
    assert all(results.get(seg) for seg in segments)


def test_verify_marks_faulty_lines_once(project, monkeypatch, capsys):
    calls = []

    def transcribe(seg, lang):
        calls.append(seg)
        return {0: 'Who answers the question?', 1: 'A resolver. It asks the other servers for you.'}.get(len(calls) - 1, 'Thank you.')
    monkeypatch.setattr(verify, 'transcribe', transcribe)
    assert cli.main(['verify', project.dir]) == 0
    assert '3 lines checked, 1 with missing words' in capsys.readouterr().out
    lines = cli.episode_view(project, '01-dns.md')['lines']
    assert [l.get('missing') for l in lines] == ['That is what we want to know', None, None]
    cli.main(['verify', project.dir])  # known results are kept
    assert len(calls) == 3


def test_redo_replaces_only_the_faulty_line(project, monkeypatch):
    segs = [s for *_, s in project.plan('01-dns.md')]
    monkeypatch.setattr(verify, 'transcribe', lambda seg, lang: 'Who answers the question?' if seg == segs[0] and
                        open(seg, 'rb').read() == OLD else dict(zip(segs, [t for _, t, *_ in project.plan('01-dns.md')]))[seg])
    cli.main(['verify', project.dir])
    norm = project.path('cache', 'norm', '01-dns')
    os.makedirs(norm)
    for s in segs:
        open(os.path.join(norm, os.path.basename(s)[:-4] + '-abc123.wav'), 'wb').close()
    sent = []

    def fake(p, who, voice, text, prev, nxt):
        sent.append(text)
        return NEW
    monkeypatch.setitem(tts.SYNTH, 'openai', fake)
    assert cli.main(['redo', project.dir, '--faulty', '--yes']) == 0
    assert sent == ['Who answers the question? That is what we want to know.']
    assert [open(s, 'rb').read() for s in segs] == [NEW, OLD, OLD]
    assert len(os.listdir(norm)) == 2  # the normalized copy of the old recording is gone
    assert Results(project).get(segs[0])['missing'] == ''  # checked again on its own
    assert cli.main(['redo', project.dir, '-e', '01', '--line', '9', '--yes']) == 2
    assert cli.main(['redo', project.dir, '--yes']) == 2


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='ffmpeg not on PATH')
def test_variable_bitrate_audio_needs_assembling(project, monkeypatch):
    from podcastz.audio import mix_episode
    from podcastz.project import load_json, save_json
    for *_, seg in project.plan('01-dns.md'):
        subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'sine', '-t', '1', seg], check=True)
    out = mix_episode(project, '01-dns.md')
    assert cli.audio_status(project, '01-dns.md', 0) == 'current'
    man = load_json(out[:-4] + '.json')
    del man['production']['encoding']
    save_json(out[:-4] + '.json', man)
    assert cli.audio_status(project, '01-dns.md', 0) == 'mix'


def test_build_complete_does_everything_once(project, monkeypatch):
    with open(project.path('text', '02-cache.md'), 'w', encoding='utf-8') as f:
        f.write('# Episode 02 – Caching\n\nMODERATOR: Why is it fast?\nGUEST: It remembers the answers.\n')
    first, other, last = project.plan('01-dns.md')
    texts = {seg: t for md in project.episodes() for _, t, _, seg in project.plan(md)}
    sent, checked, mixed = [], [], []

    def transcribe(seg, lang):
        checked.append(seg)
        return 'Who answers the question?' if seg == first[3] and open(seg, 'rb').read() == OLD else (
            'A resolver.' if seg == other[3] else texts[seg])
    monkeypatch.setattr(verify, 'transcribe', transcribe)
    results = Results(project)
    results.check(first[3], first[1], 'en')
    results.save()
    checked.clear()

    def mix(p, md):
        mixed.append(md)
        os.makedirs(p.path('audio'), exist_ok=True)
        return p.path('audio', md[:-3] + '.mp3')
    monkeypatch.setattr(cli, 'mix_episode', mix)
    monkeypatch.setattr(cli, 'duration', lambda f: 1.0)
    monkeypatch.setitem(tts.SYNTH, 'openai', lambda p, who, voice, text, prev, nxt: sent.append(text) or NEW)
    assert cli.main(['build', project.dir, '--complete', '--yes']) == 0
    # paid: the line known as faulty and the two missing ones; the fault found on the way is only reported
    assert sent == [first[1], 'Why is it fast?', 'It remembers the answers.']
    assert len(checked) == 5 and mixed == ['01-dns.md', '02-cache.md']
    results = Results(project)
    assert results.get(first[3])['missing'] == '' and results.get(other[3])['missing']
