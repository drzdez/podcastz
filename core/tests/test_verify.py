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
    p = create(str(tmp_path / 'how-dns-works'), language_code='en', model='gpt-4o-mini-tts')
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
    ('The guest is a gunsmith again. Good morning.', 'The guest is a gunsmith again.', 'Good morning'),
    ('They are called cartridges.', 'They are called.', 'cartridges'),
    ('It is tested by C.I.P.', 'It is tested by CIP.', ''),
    ('It is like a grain of sand.', 'It is like a grain ofsand.', ''),
    ('It is a very good server.', 'It is a server.', ''),
])
def test_missing_words(text, heard, missing):
    assert missing_words(text, heard) == missing


def test_stored_transcripts_follow_new_rules(project, monkeypatch):
    seg = project.plan('01-dns.md')[1][3]
    monkeypatch.setattr(verify, 'transcribe', lambda s, lang: 'A resolver. It asks the other servers for.')
    results = Results(project)
    results.check(seg, project.plan('01-dns.md')[1][1], 'en')
    results.data[Results.key(seg)].update(missing='')
    del results.data[Results.key(seg)]['rules']
    results.save()
    monkeypatch.setattr(verify, 'transcribe', None)  # nothing is transcribed again
    assert Results(project).get(seg)['missing'] == 'you'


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
            'A resolver.' if seg == other[3] and not joined else texts[seg])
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
    joined = []

    def join(p, parts, out):
        joined.append(len(parts))
        with open(out, 'wb') as f:
            f.write(b'joined' * 1000)
    monkeypatch.setattr(tts, 'join', join)
    monkeypatch.setitem(tts.SYNTH, 'openai', lambda p, who, voice, text, prev, nxt: sent.append(text) or NEW)
    assert cli.main(['build', project.dir, '--complete', '--repair', '--yes']) == 0
    # the fault found on the way: recorded again, then only the missing words
    assert sent == [first[1], other[1], 'It asks the other servers for you.', 'Why is it fast?', 'It remembers the answers.']
    assert joined == [2] and len(checked) == 7 and mixed == ['01-dns.md', '02-cache.md']
    results = Results(project)
    assert results.get(first[3])['missing'] == '' and results.get(other[3])['missing'] == ''


def test_build_complete_ends_when_the_voice_never_says_it(project, monkeypatch):
    plan, sent = project.plan('01-dns.md'), []
    monkeypatch.setattr(verify, 'transcribe', lambda seg, lang: 'Who answers the question?' if seg == plan[0][3] else
                        {s: t for _, t, _, s in plan}[seg])
    monkeypatch.setattr(cli, 'mix_episode', lambda p, md: p.path('audio', 'x.mp3'))
    monkeypatch.setattr(tts, 'join', lambda p, parts, out: shutil.copy(parts[0], out))
    monkeypatch.setitem(tts.SYNTH, 'openai', lambda p, who, voice, text, prev, nxt: sent.append(text) or NEW)
    cli.main(['verify', project.dir])
    line, end = plan[0][1], 'That is what we want to know.'
    assert cli.main(['build', project.dir, '--complete', '--yes']) == 0
    assert sent == [line]  # without --repair one attempt
    sent.clear()
    assert cli.main(['build', project.dir, '--complete', '--repair', '--yes']) == 0
    assert sent == [line, line, end]  # and then it stays reported as faulty
    assert Results(project).get(plan[0][3])['missing']


def test_repair_keeps_the_price_limit(project, monkeypatch):
    plan, sent = project.plan('01-dns.md'), []
    monkeypatch.setattr(verify, 'transcribe', lambda seg, lang: 'Who answers the question?')
    monkeypatch.setitem(tts.SYNTH, 'openai', lambda p, who, voice, text, prev, nxt: sent.append(text) or NEW)
    assert cli.repair(project, '01-dns.md', plan, [0], len(plan[0][1]) - 1) == 0 and not sent
    assert cli.repair(project, '01-dns.md', plan, [0], len(plan[0][1])) == len(plan[0][1]) and len(sent) == 1


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='ffmpeg not on PATH')
def test_missing_words_are_joined_to_the_recording(project, tmp_path, monkeypatch):
    from podcastz.audio import duration
    beep = tmp_path / 'beep.mp3'
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', 'sine', '-t', '1', str(beep)], check=True)
    plan, sent = project.plan('01-dns.md'), []
    seg = plan[0][3]
    shutil.copy(beep, seg)
    monkeypatch.setitem(tts.SYNTH, 'openai', lambda p, who, voice, text, prev, nxt: sent.append(text) or beep.read_bytes())
    assert tts.add_missing(project, plan, 0, 'That is what we want to know') == len(sent[0])
    assert sent == ['That is what we want to know.'] and 2.1 < duration(seg) < 2.5
    sent.clear()
    tts.add_missing(project, plan, 0, 'That is what')  # in the middle: everything is recorded anew
    assert sent == ['Who answers the question?', 'That is what', 'we want to know.'] and 3.3 < duration(seg) < 3.9
    assert tts.add_missing(project, plan, 0, 'not in the script') == 0
    assert not [f for f in os.listdir(os.path.dirname(seg)) if 'joined' in f]
