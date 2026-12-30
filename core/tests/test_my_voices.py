import json
import shutil
import subprocess

import pytest

from podcastz import PodcastzError, my_voices
from podcastz.cli import main
from podcastz.pricing import PRICING


def no_network(*a, **k):
    raise PodcastzError('no network')


@pytest.fixture(autouse=True)
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv('PODCASTZ_CONFIG_DIR', str(tmp_path / 'settings'))
    monkeypatch.setattr(my_voices, 'http', no_network)


def run(capsys, *args):
    assert main(['--json', *args]) == 0
    return json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def test_rated_voices_come_first_with_the_note(capsys):
    assert run(capsys, 'rate-voice', 'openai', 'verse', '--stars', '2')['mine'] == {'stars': 2}
    run(capsys, 'rate-voice', 'openai', 'sage', '--stars', '3', '--note', ' calm,\n a bit slow ')
    assert run(capsys, 'rate-voice', 'openai', 'sage', '--gender', 'neutral')['mine'] == {'stars': 3, 'note': 'calm, a bit slow', 'gender': 'neutral'}
    found = run(capsys, 'voices')['voices']
    assert [v['id'] for v in found[:3]] == ['sage', 'verse', 'alloy']
    assert found[0]['gender'] == 'neutral' and found[1]['gender'] == 'male' and found[2]['stars'] == 0
    assert run(capsys, 'models')['my_voices']['openai']['verse'] == {'stars': 2}


def test_zero_and_empty_text_remove_and_nonsense_is_refused():
    my_voices.save('elevenlabs', 'abc', 1, '-x', 'male')
    assert my_voices.save('elevenlabs', 'abc', stars=0, note='') == {'gender': 'male'}
    my_voices.save('elevenlabs', 'abc', gender='')
    assert my_voices.load()['elevenlabs'] == {}
    for bad in ({'stars': 4}, {'stars': -1}, {'gender': 'x'}):
        with pytest.raises(PodcastzError):
            my_voices.save('openai', 'sage', **bad)


def test_every_fixed_voice_says_how_it_sounds():
    p = PRICING['providers']['openai']
    assert set(p['voice_info']) == set(p['voices']) and all(v['gender'] in my_voices.GENDERS for v in p['voice_info'].values())


def test_an_example_in_the_podcasts_language_is_recorded_once(tmp_path, capsys, monkeypatch):
    import os

    from podcastz import tts
    from podcastz.project import Project, create
    d = str(tmp_path / 'how-dns-works')
    create(d, language_code='en', model='gpt-4o-mini-tts')
    p = Project(d)
    line = 'A name server knows only its own part of the names, so it asks another one.'
    with open(p.path('text', '01-dns.md'), 'w', encoding='utf-8') as f:
        f.write(f'# Episode 01 – DNS\n\nMODERATOR: Hello.\nGUEST: {line}\n')
    who, _, guest, seg = p.plan('01-dns.md')[1]
    sent = []
    monkeypatch.setitem(tts.SYNTH, 'openai', lambda p, s, voice, text, *_: sent.append((voice, text)) or b'\0' * 2000)

    assert run(capsys, 'models', d)['examples'] == {'openai': [], 'elevenlabs': []}
    assert run(capsys, 'voice-example', d, 'sage')['audio'] is None and not sent
    assert main(['--json', 'voice-example', d, 'sage', '--record']) != 0  # asks for the consent first
    capsys.readouterr()
    assert not sent
    first = run(capsys, 'voice-example', d, 'sage', '--record', '--yes')
    assert first['recorded'] and first['audio'].startswith('data:audio/mpeg;base64,') and 0 < first['usd'] < 0.01
    assert not run(capsys, 'voice-example', d, 'sage', '--record', '--yes')['recorded'] and sent == [('sage', line)]
    # a line of the podcast recorded with the voice is free
    os.makedirs(os.path.dirname(seg), exist_ok=True)
    with open(seg, 'wb') as f:
        f.write(b'\1' * 2000)
    assert run(capsys, 'models', d)['examples']['openai'] == sorted(['sage', guest])
    assert run(capsys, 'voice-example', d, guest, '--record', '--yes')['audio'] and len(sent) == 1
    assert run(capsys, 'voice-example', d, guest, '--model', 'tts-1')['audio']  # also while another model is tried
    # another provider has other voices
    assert run(capsys, 'voice-example', d, 'sage', '--model', 'eleven_v4')['audio'] is None


def test_woman_or_man_is_found_out_when_the_voices_are_listed(monkeypatch):
    asked, answer = [], {'u1': ('female', 190), 'u2': ('male', 100), 'u3': ('', 150)}
    monkeypatch.setattr(my_voices, 'http', lambda url, **k: asked.append(url) or url.encode())
    monkeypatch.setattr(my_voices.voice_pitch, 'sounds', lambda f: answer[open(f).read()])

    def found(prov, *voices):
        return [(v['gender'], v['gender_from']) for v in my_voices.described(prov, [dict(name=v['id'], languages=[], **v) for v in voices])]
    # the provider's own word is not measured; what it does not say is, for any provider
    assert found('elevenlabs', {'id': 'a', 'gender': 'Female', 'preview': 'u2'}, {'id': 'b', 'gender': '', 'preview': 'u1'},
                 {'id': 'c', 'gender': '', 'preview': 'u3'}, {'id': 'd'}) == [('female', 'provider'), ('female', 'measured'), ('', ''), ('', '')]
    assert sorted(asked) == ['u1', 'u3']
    # not clear from the pitch: the estimate; a changed voice is measured again, an unchanged one is not
    assert found('openai', {'id': 'nova', 'preview': 'u3'}) == [('female', 'estimate')]
    asked.clear()
    assert found('elevenlabs', {'id': 'b', 'preview': 'u2'}, {'id': 'c', 'preview': 'u3'}) == [('male', 'measured'), ('', '')] and asked == ['u2']
    # looked at again after a week; without network the last answer stays
    monkeypatch.setattr(my_voices, 'LOOK_AGAIN', -1)
    monkeypatch.setattr(my_voices, 'http', no_network)
    assert found('elevenlabs', {'id': 'b', 'preview': 'u2'}) == [('male', 'measured')]
    assert found('elevenlabs', {'id': 'b', 'preview': 'other'}) == [('', '')]
    my_voices.save('elevenlabs', 'b', gender='neutral')
    v = my_voices.described('elevenlabs', [{'id': 'b', 'name': 'b', 'gender': 'male'}])[0]
    assert (v['gender'], v['gender_from'], v['found_gender'], v['found_from']) == ('neutral', 'user', 'male', 'provider')


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='ffmpeg not on PATH')
@pytest.mark.parametrize('hz, gender', [(100, 'male'), (150, ''), (210, 'female'), (None, '')])
def test_pitch_is_measured(tmp_path, hz, gender):
    f = str(tmp_path / 'voice.wav')
    tone = f"aevalsrc='0.3*sin(2*PI*{hz}*t)+0.3*sin(4*PI*{hz}*t)+0.2*sin(6*PI*{hz}*t):d=4'" if hz else 'anullsrc=d=4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', tone, f], check=True)
    found, measured = my_voices.voice_pitch.sounds(f)
    assert found == gender and (measured is None if hz is None else abs(measured - hz) < 6)
