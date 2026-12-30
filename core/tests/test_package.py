import json
import os
import zipfile

import jsonschema
import pytest

from podcastz.cli import main
from podcastz.project import create

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def schema(name):
    with open(os.path.join(ROOT, 'schemas', name + '.schema.json'), encoding='utf-8') as f:
        return json.load(f)


@pytest.fixture
def p(tmp_path):
    p = create(str(tmp_path / 'how-dns-works'), title='How DNS works', language_code='en', model='gpt-4o-mini-tts')
    for name in ('01-names', '02-zones', '03-records'):
        with open(p.path('text', name + '.md'), 'w', encoding='utf-8') as f:
            f.write(f'# Episode – {name}\n\n## Start\nMODERATOR: Hello.\nGUEST: Hi.\n')
    for name in ('01-names', '02-zones'):
        with open(p.path('audio', name + '.mp3'), 'wb') as f:
            f.write(name.encode() * 100)
    with open(p.path('audio', '01-names.json'), 'w', encoding='utf-8') as f:  # an older one, without "schema"
        json.dump({'episode': '01-names', 'title': 'Names – ž', 'duration': 3.5, 'chapters': [{'title': 'Start', 'start': 0.0, 'first_line': 1}],
                   'lines': [{'index': 1, 'speaker': 'MODERATOR', 'start': 0.0, 'end': 2.0, 'text': 'Hello.'},
                             {'index': 2, 'speaker': 'GUEST', 'start': 2.0, 'end': 3.5, 'text': 'Hi.'}],
                   'production': {'voices': {'MODERATOR': 'private-voice-id'}}}, f)
    return p


def test_package_follows_the_schemas_and_keeps_private_things_out(p, tmp_path, capsys):
    out = str(tmp_path / 'phone' / 'dns.zip')
    assert main(['--json', 'pack', p.dir, '--out', out]) == 0
    r = json.loads(capsys.readouterr().out)
    assert r['episodes'] == ['01-names', '02-zones'] and r['missing'] == ['03-records'] and r['untimed'] == ['02-zones']
    with zipfile.ZipFile(out) as z:
        assert sorted(z.namelist()) == ['01-names.json', '01-names.mp3', '02-zones.mp3', 'cover.png', 'podcast.json']
        about, man = json.loads(z.read('podcast.json')), json.loads(z.read('01-names.json'))
        assert z.read('02-zones.mp3') == b'02-zones' * 100
        assert b'private-voice-id' not in b''.join(z.read(n) for n in z.namelist())
    jsonschema.validate(about, schema('podcast-package'))
    jsonschema.validate(man, schema('episode-manifest'))
    assert about['id'] == 'how-dns-works' and about['episodes'][0]['title'] == 'Names – ž'
    assert not os.path.exists(out + '.part')


def test_only_chosen_episodes_and_no_empty_package(p, capsys):
    assert main(['--json', 'pack', p.dir, '-e', '02']) == 0
    r = json.loads(capsys.readouterr().out)
    assert r['episodes'] == ['02-zones'] and r['file'] == p.path('delivery', 'how-dns-works.podcast.zip')
    assert main(['--json', 'pack', p.dir, '-e', '03']) == 2
