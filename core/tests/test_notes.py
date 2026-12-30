import io
import json
import os

import pytest

from podcastz import PodcastzError, notes, sources
from podcastz import workspace as wsmod
from podcastz.cli import main
from podcastz.project import create

RFC = '# Domain names\n\nIntro.\n\n## Zones\n\nA zone is a part.\n\n```\n# not a heading\n```\n\n### Transfers\n\nCopy.\n\n## Records\n\nA, MX.\n'


@pytest.fixture
def p(tmp_path):
    ws = wsmod.init(str(tmp_path / 'my-podcasts'))
    p = create(ws.path('how-dns-works'), language_code='en')
    ws.enable_plugin(p.slug)
    with open(p.path('sources', 'rfc.md'), 'w', encoding='utf-8') as f:
        f.write(RFC)
    return p


def read(p, *parts):
    return open(p.path(*parts), encoding='utf-8').read()


def test_notes_and_their_index(p, capsys):
    assert main(['--json', 'note', 'index', p.dir]) == 0  # nothing yet: no empty file
    assert not (os.path.exists(p.path('notes')))
    assert main(['--json', 'note', 'add', p.dir, '--title', 'Žádné příklady z bank', '--kind', 'preference', '--text', 'The user works there.\nMore.']) == 0
    assert os.path.exists(p.path('notes', 'zadne-priklady-z-bank.md'))
    main(['note', 'add', p.dir, '--title', 'Two episodes', '--text', 'Agreed: names first.'])
    index = read(p, 'notes', 'index.md')
    assert '- [Žádné příklady z bank](zadne-priklady-z-bank.md) – The user works there.' in index
    assert index.index('Decisions') < index.index('Preferences')
    with pytest.raises(PodcastzError):
        notes.add(p, 'Two episodes', 'again')
    with open(p.path('notes', 'free-form.md'), 'w', encoding='utf-8') as f:  # written by hand, no header
        f.write('Just a sentence.\n')
    main(['note', 'index', p.dir])
    assert '[free-form](free-form.md) – Just a sentence.' in read(p, 'notes', 'index.md')


def test_source_index_points_to_lines(p, capsys):
    assert main(['source', 'add', p.dir, '--title', 'RFC', '--origin', 'https://example.org/rfc', '--file', 'rfc.md']) == 0
    index = read(p, 'sources', 'index.md')
    assert 'Summary: missing' in index and '- Zones (5–12)' in index and '- Transfers (13–16)' in index and 'not a heading' not in index
    assert RFC.splitlines()[4] == '## Zones'
    main(['source', 'set', p.dir, 's001', '--summary', 'What zones\nand records are.', '--topics', 'zones, records', '--status', 'approved'])
    index = read(p, 'sources', 'index.md')
    assert 's001 RFC (approved)' in index and 'Summary: What zones and records are.' in index and 'Topics: zones, records' in index
    capsys.readouterr()
    main(['--json', 'source', 'index', p.dir])
    assert json.loads(capsys.readouterr().out)['to_summarise'] == []
    with open(p.path('sources', 'rfc.md'), 'wb') as f:  # other line ends (git on another computer): the same text
        f.write(RFC.replace('\n', '\r\n').encode())
    assert notes.index_sources(p)['to_summarise'] == []
    with open(p.path('sources', 'rfc.md'), 'a', encoding='utf-8') as f:
        f.write('## New\n')
    assert notes.index_sources(p)['to_summarise'] == ['s001']
    assert 'OUTDATED' in read(p, 'sources', 'index.md') and '- New (' in read(p, 'sources', 'index.md')
    assert 'index.md' not in [f['name'] for f in sources.files(p)]
    main(['source', 'set', p.dir, 's001', '--status', 'rejected'])
    assert 'Rejected, not to be used' in read(p, 'sources', 'index.md') and 'Zones' not in read(p, 'sources', 'index.md')


def test_new_session_gets_the_notes_and_memory_is_off(p, monkeypatch, capsys):
    settings = json.loads(read(p, '.claude', 'settings.json'))
    assert settings['autoMemoryEnabled'] is False
    sources.add(p, 'RFC', 'https://example.org/rfc', file='rfc.md')
    notes.add(p, 'Two episodes', 'Agreed: names first.')
    capsys.readouterr()

    def start(source):
        monkeypatch.setattr('sys.stdin', io.StringIO(json.dumps({'session_id': 'a', 'cwd': p.dir, 'source': source})))
        assert main(['hook', 'session-start']) == 0
        return capsys.readouterr().out

    seen = start('startup')
    assert 'Agreed: names first.' in seen and 'sources/index.md' in seen and 's001' in seen
    assert 'Agreed' not in start('resume')
