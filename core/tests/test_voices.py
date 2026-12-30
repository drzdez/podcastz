"""Choosing another model and voices for a podcast: price before saving, single episodes, pronunciation, the way back."""
import io
import json
import os
import urllib.error

import pytest

from podcastz import PodcastzError, cli, tts
from podcastz.audio import ENCODING
from podcastz.cli import main
from podcastz.project import Project, create

SCRIPT = '# Episode {n} – DNS\n\nMODERATOR: What is a TTL?\nGUEST: A TTL is 5 min, see § 3.\n'


@pytest.fixture
def project(tmp_path):
    p = create(str(tmp_path / 'how-dns-works'), language_code='en', model='gpt-4o-mini-tts')
    for n in ('01', '02'):
        with open(p.path('text', f'{n}-dns.md'), 'w', encoding='utf-8') as f:
            f.write(SCRIPT.format(n=n))
    return p


def run(capsys, *args):
    code = main(['--json', *args])
    return code, json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def config(p):
    with open(p.path('podcast.json'), encoding='utf-8') as f:
        return json.load(f)


def test_price_of_another_model_before_saving(project, capsys):
    before = config(project)
    _, r = run(capsys, 'configure', project.dir, '--model', 'eleven_v4', '--voice', 'MODERATOR=m1', '--dry-run')
    assert config(project) == before
    assert r['model'] == 'eleven_v4' and r['lines'] == r['lines_to_generate'] == 4 and r['without_voice'] == ['GUEST']
    assert r['to_generate'] == r['chars'] > 0 and r['usd_max'] >= r['usd']


def test_switching_back_finds_the_same_recordings(project, capsys):
    run(capsys, 'configure', project.dir, '--episode-voice', '02:GUEST=ash')
    before = config(project)
    plan = [s for md in project.episodes() for *_, s in Project(project.dir).plan(md)]
    run(capsys, 'configure', project.dir, '--model', 'eleven_v4', '--voice', 'MODERATOR=m1', '--voice', 'GUEST=g1',
        '--episode-voice', '02:GUEST=g2')
    p = Project(project.dir)
    assert p.voice('01', 'GUEST') == 'g1' and p.voice('02', 'GUEST') == 'g2'
    assert not {s for md in p.episodes() for *_, s in p.plan(md)} & set(plan)
    _, info = run(capsys, 'info', project.dir)
    assert info['episode_voices']['02-dns'] == {'MODERATOR': 'm1', 'GUEST': 'g2'}
    assert info['voice_sets']['openai']['episodes'] == {'02': {'GUEST': 'ash'}}

    run(capsys, 'configure', project.dir, '--model', 'gpt-4o-mini-tts')
    back = config(project)
    assert back.pop('voice_sets')['elevenlabs']['voices'] == {'MODERATOR': 'm1', 'GUEST': 'g1'}
    assert back == before
    assert [s for md in project.episodes() for *_, s in Project(project.dir).plan(md)] == plan


def test_episode_voice_can_be_removed(project, capsys):
    run(capsys, 'configure', project.dir, '--episode-voice', '02:GUEST=ash')
    run(capsys, 'configure', project.dir, '--episode-voice', '02:GUEST=')
    assert config(project)['episodes'] == {}
    assert run(capsys, 'configure', project.dir, '--episode-voice', 'GUEST=ash')[0] == 2


def test_pronunciation_only_for_models_without_instructions(project, capsys):
    keys = [s for *_, s in project.plan('01-dns.md')]
    table = json.dumps({'TTL': 'time to live', 'min': 'minutes', '§': 'section'})
    run(capsys, 'configure', project.dir, '--pronunciation', table)
    assert [s for *_, s in Project(project.dir).plan('01-dns.md')] == keys  # OpenAI reads its instructions
    run(capsys, 'configure', project.dir, '--model', 'eleven_v4', '--voice', 'MODERATOR=m1', '--voice', 'GUEST=g1')
    p = Project(project.dir)
    assert p.plan('01-dns.md')[1][1] == 'A time to live is 5 minutes, see section 3.'
    assert p.lines('01-dns.md')[1][1] == 'A TTL is 5 min, see § 3.'  # shown and stored as written
    assert run(capsys, 'configure', project.dir, '--pronunciation', '[1]')[0] == 2


def test_sample_with_a_model_that_is_not_saved(project, monkeypatch, capsys):
    sent = []

    def http(url, data=None, headers=None, **kw):
        sent.append((url, json.loads(data)))
        return b'\0' * 2000
    monkeypatch.setattr(tts, 'http', http)
    monkeypatch.setattr(tts, 'api_key', lambda prov: 'x')
    monkeypatch.setattr(cli, 'mix', lambda p, segs, out: out)
    monkeypatch.setattr(cli, 'duration', lambda f: 60)
    before = config(project)
    _, r = run(capsys, 'sample', project.dir, '-e', '02', '--model', 'eleven_v4', '--voice', 'MODERATOR=m1',
               '--voice', 'GUEST=g1', '--yes')
    assert config(project) == before
    assert r['file'].endswith('sample-02-eleven_v4.mp3') and r['voices'] == {'MODERATOR': 'm1', 'GUEST': 'g1'}
    assert len(sent) == 2 and '/text-to-speech/m1?' in sent[0][0]
    assert sent[1][1]['model_id'] == 'eleven_v4' and sent[1][1]['language_code'] == 'en'
    assert sent[1][1]['previous_text'] == 'What is a TTL?'


def test_audio_of_the_other_model_is_not_current(project, monkeypatch, capsys):
    def record(p):
        for *_, seg in p.plan('01-dns.md'):
            os.makedirs(os.path.dirname(seg), exist_ok=True)
            with open(seg, 'wb') as f:
                f.write(b'\0' * 2000)
            os.utime(seg, (1, 1))

    def assemble(p):
        with open(p.path('audio', '01-dns.mp3'), 'wb') as f:
            f.write(b'\0')
        with open(p.path('audio', '01-dns.json'), 'w', encoding='utf-8') as f:
            json.dump({'duration': 5, 'production': {'encoding': ENCODING, 'segments_sha256': cli.segments_sha(p.plan('01-dns.md'))}}, f)

    def status():
        return run(capsys, 'estimate', project.dir)[1]['episodes'][0]['status']
    record(project)
    assemble(project)
    assert status() == 'current'
    run(capsys, 'configure', project.dir, '--model', 'eleven_v4', '--voice', 'MODERATOR=m1', '--voice', 'GUEST=g1')
    assert status() == 'regenerate'
    p = Project(project.dir)
    record(p)
    assemble(p)
    assert status() == 'current'
    run(capsys, 'configure', project.dir, '--model', 'gpt-4o-mini-tts')
    assert status() == 'mix'  # everything is recorded, the MP3 still has the other voices


@pytest.mark.parametrize('code, body, says', [
    (401, '{"error": {"code": "expired_secret_key"}}', 'rejected the key'),
    (401, '{"detail": {"status": "quota_exceeded"}}', 'credit'),
])
def test_build_stops_when_the_key_or_credit_is_the_problem(project, monkeypatch, capsys, code, body, says):
    calls = []

    def urlopen(req, timeout):
        calls.append(req)
        raise urllib.error.HTTPError(req.full_url, code, 'no', {}, io.BytesIO(body.encode()))
    monkeypatch.setattr(tts.urllib.request, 'urlopen', urlopen)
    monkeypatch.setattr(tts, 'api_key', lambda prov: 'x')
    assert main(['--json', 'build', project.dir, '--yes']) == 1
    errors = [json.loads(l) for l in capsys.readouterr().out.splitlines() if '"error"' in l]
    assert len(calls) == 1 and len(errors) == 1 and says in errors[0]['message']


def test_unknown_speaker(project):
    with pytest.raises(PodcastzError):
        cli.voices.choose(project.cfg, 'en', voices=['NOBODY=x'])
