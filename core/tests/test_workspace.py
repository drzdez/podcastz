import io
import json
import os

import pytest

from podcastz import PodcastzError, secrets_store, sources
from podcastz import workspace as wsmod
from podcastz.audio import ENCODING
from podcastz.cli import main
from podcastz.project import Project, create


@pytest.fixture
def ws(tmp_path):
    return wsmod.init(str(tmp_path / 'my-podcasts'), marketplace='drzdez/podcastz')


def test_init_workspace(ws):
    assert os.path.exists(ws.path(wsmod.MARKER))
    settings = json.load(open(ws.path('.claude', 'settings.json'), encoding='utf-8'))
    assert settings['enabledPlugins']['podcastz@podcastz'] is True
    assert settings['extraKnownMarketplaces']['podcastz']['source'] == {'source': 'github', 'repo': 'drzdez/podcastz'}
    assert open(ws.rt('.gitignore'), encoding='utf-8').read().strip().endswith('*')
    # init again keeps foreign settings
    json.dump({'permissions': {'allow': ['Bash(ls)']}}, open(ws.path('.claude', 'settings.json'), 'w'))
    wsmod.init(ws.dir, marketplace=ws.dir)
    settings = json.load(open(ws.path('.claude', 'settings.json'), encoding='utf-8'))
    assert settings['permissions'] == {'allow': ['Bash(ls)']}
    assert settings['extraKnownMarketplaces']['podcastz']['source']['source'] == 'directory'


def test_projects_and_slug_resolution(ws, monkeypatch):
    create(ws.path('how-dns-works'), language_code='en')
    assert ws.projects() == ['how-dns-works']
    monkeypatch.chdir(ws.dir)
    assert Project('how-dns-works').dir == ws.path('how-dns-works')
    assert ws.project_of(ws.path('how-dns-works', 'sources')) == 'how-dns-works'
    assert ws.project_of(ws.dir) is None


def test_hooks_report_session_and_requests(ws, monkeypatch, capsys):
    r = ws.add_request('Find a source on DNSSEC', project='how-dns-works')
    for event, state in (('session-start', 'idle'), ('prompt', 'busy'), ('stop', 'idle')):
        monkeypatch.setattr('sys.stdin', io.StringIO(json.dumps({'session_id': 'abc', 'cwd': ws.dir})))
        assert main(['hook', event]) == 0
        assert ws.session()['state'] == state
    printed = capsys.readouterr().out
    assert r['id'] in printed and 'DNSSEC' in printed
    ws.finish_request(r['id'], 'added s001')
    assert ws.requests() == []
    events = [json.loads(l) for l in open(ws.rt('events.jsonl'), encoding='utf-8')]
    assert events[-1]['kind'] == 'session'


def test_each_podcast_has_its_own_session(ws, monkeypatch, capsys):
    monkeypatch.chdir(ws.dir)
    for slug in ('how-dns-works', 'quiet-hour'):
        assert main(['--json', 'new', slug]) == 0
        own = json.load(open(ws.path(slug, '.claude', 'settings.json'), encoding='utf-8'))
        assert own['enabledPlugins']['podcastz@podcastz'] is True
        assert own['extraKnownMarketplaces']['podcastz']['source']['repo'] == 'drzdez/podcastz'
    dns = ws.add_request('Find a source on DNSSEC', project='how-dns-works')
    hour = ws.add_request('Shorter, please', project='quiet-hour')
    general = ws.add_request('A new podcast on tides')
    capsys.readouterr()

    def hook(event, sid, cwd):
        monkeypatch.setattr('sys.stdin', io.StringIO(json.dumps({'session_id': sid, 'cwd': cwd, 'transcript_path': __file__})))
        assert main(['hook', event]) == 0
        return capsys.readouterr().out

    seen = hook('session-start', 'a', ws.path('how-dns-works'))
    assert dns['id'] in seen and hour['id'] not in seen and general['id'] not in seen
    seen = hook('session-start', 'w', ws.dir)  # a session over all: not what a podcast's own session handles
    assert dns['id'] not in seen and hour['id'] in seen and general['id'] in seen
    hook('prompt', 'a', ws.path('quiet-hour'))  # it changed its folder and still belongs to its podcast
    assert ws.session('how-dns-works')['state'] == 'busy' and ws.session('how-dns-works')['resumable']
    assert ws.session('quiet-hour') is None and ws.session()['state'] == 'idle'
    hook('session-start', 'b', ws.path('how-dns-works', 'sources'))
    hook('session-end', 'a', ws.path('how-dns-works'))  # the older one ended, the newer goes on
    assert ws.session('how-dns-works')['session_id'] == 'b' and ws.session('how-dns-works')['state'] == 'idle'
    main(['--json', 'workspace', 'status'])
    st = {p['slug']: p['session'] for p in json.loads(capsys.readouterr().out)['projects']}
    assert st['how-dns-works']['state'] == 'idle' and st['quiet-hour'] is None


def test_plugin_enabled_for_an_older_podcast(ws, monkeypatch, capsys):
    p = create(ws.path('how-dns-works'))
    os.makedirs(p.path('.claude'))
    json.dump({'permissions': {'allow': ['Bash(ls)']}}, open(p.path('.claude', 'settings.json'), 'w'))
    monkeypatch.chdir(ws.dir)
    assert main(['--json', 'workspace', 'session', p.dir]) == 0
    assert json.loads(capsys.readouterr().out)['changed'] is True
    own = json.load(open(p.path('.claude', 'settings.json'), encoding='utf-8'))
    assert own['permissions'] == {'allow': ['Bash(ls)']} and own['enabledPlugins']['podcastz@podcastz'] is True
    own['enabledPlugins']['podcastz@podcastz'] = False  # the user's choice stays
    json.dump(own, open(p.path('.claude', 'settings.json'), 'w'))
    main(['--json', 'workspace', 'session', p.dir])
    assert json.loads(capsys.readouterr().out)['changed'] is False
    assert main(['--json', 'workspace', 'session', ws.dir]) == 2


def test_hook_outside_workspace_is_silent(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr('sys.stdin', io.StringIO(json.dumps({'cwd': str(tmp_path)})))
    assert main(['hook', 'prompt']) == 0
    assert capsys.readouterr().out == ''


def test_sources_index(ws):
    p = create(ws.path('how-dns-works'), language_code='en', model='gpt-4o-mini-tts')
    with open(p.path('sources', 'rfc1034.md'), 'w', encoding='utf-8') as f:
        f.write('# RFC 1034\n')
    s = sources.add(p, 'RFC 1034', 'https://www.rfc-editor.org/rfc/rfc1034', file='rfc1034.md', kind='standard')
    assert s['id'] == 's001' and s['status'] == 'proposed'
    with pytest.raises(PodcastzError):
        sources.add(p, 'again', 'https://www.rfc-editor.org/rfc/rfc1034', file='rfc1034.md')
    with pytest.raises(PodcastzError):
        sources.add(p, 'missing file', 'x', file='nope.md')
    sources.set_status(p, 's001', 'approved', 'primary source')
    assert [x['id'] for x in sources.items(p, 'approved')] == ['s001']


def test_source_files_and_reading(ws, capsys):
    p = create(ws.path('how-dns-works'), language_code='en', model='gpt-4o-mini-tts')
    os.makedirs(p.path('sources', 'originals'))
    with open(p.path('sources', 'rfc1034.md'), 'w', encoding='utf-8') as f:
        f.write('# RFC 1034\n\nDomain names.\n')
    with open(p.path('sources', 'originals', 'rfc1034.pdf'), 'wb') as f:
        f.write(b'%PDF-1.4')
    with open(p.path('sources', 'notes.txt'), 'w', encoding='utf-8') as f:
        f.write('loose notes')
    sources.add(p, 'RFC 1034', 'https://www.rfc-editor.org/rfc/rfc1034', file='rfc1034.md',
                original='originals/rfc1034.pdf')
    files = {f['name']: f for f in sources.files(p)}
    assert set(files) == {'rfc1034.md', 'originals/rfc1034.pdf', 'notes.txt'}
    assert files['originals/rfc1034.pdf']['source'] == 's001' and not files['originals/rfc1034.pdf']['text']
    assert files['notes.txt']['source'] is None and files['notes.txt']['text']

    main(['--json', 'source', 'read', p.dir, 's001'])
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])['text'].startswith('# RFC 1034')
    main(['--json', 'source', 'read', p.dir, 'notes.txt'])
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])['text'] == 'loose notes'
    for bad in ('originals/rfc1034.pdf', '../podcast.json', 'nope.md'):
        with pytest.raises(PodcastzError):
            sources.read_text(p, bad)
    main(['--json', 'source', 'list', p.dir])
    listed = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert listed['sources'][0]['original'] == 'originals/rfc1034.pdf' and len(listed['files']) == 3


def test_key_lookup_order(monkeypatch, fake_vault):
    # (1) PODCASTZ_<P>_API_KEY override, (2) stored key, (3) generic provider variable
    assert secrets_store.lookup('openai') == (None, None)
    monkeypatch.setenv('OPENAI_API_KEY', 'env-key')
    assert secrets_store.lookup('openai') == ('env-key', 'OPENAI_API_KEY')
    secrets_store.set_key('openai', '  stored-key \n')
    assert secrets_store.lookup('openai') == ('stored-key', 'store')  # a stale generic variable never wins
    monkeypatch.setenv('PODCASTZ_OPENAI_API_KEY', 'pz-key')
    assert secrets_store.lookup('openai') == ('pz-key', 'PODCASTZ_OPENAI_API_KEY')
    monkeypatch.delenv('PODCASTZ_OPENAI_API_KEY')
    assert secrets_store.delete_key('openai')
    assert secrets_store.source('openai') == 'OPENAI_API_KEY'
    with pytest.raises(PodcastzError):
        secrets_store.lookup('nope')


def test_key_values_never_printed(monkeypatch, capsys, fake_vault):
    key = 'sk-proj-' + 'A1b2C3d4' * 6  # looks like a real key
    secrets_store.set_key('openai', key)
    monkeypatch.setattr(secrets_store, 'verify', lambda p: (False, 'HTTP 401 (key from store)'))
    for args in (['key', 'status'], ['key', 'test', 'openai'], ['key', 'delete', 'openai']):
        main(['--json', *args])
        main(args)
    out = capsys.readouterr()
    assert key not in out.out + out.err
    assert 'sk-proj-' not in out.out + out.err


def test_key_set_reads_stdin_and_status_hides_value(monkeypatch, capsys, fake_vault):
    monkeypatch.setattr('sys.stdin', io.StringIO('secret-123\n'))
    assert main(['--json', 'key', 'set', 'elevenlabs']) == 0
    assert fake_vault.data[('podcastz', 'elevenlabs')] == 'secret-123'
    capsys.readouterr()
    assert main(['--json', 'key', 'status']) == 0
    printed = capsys.readouterr().out
    assert 'secret-123' not in printed
    status = json.loads(printed)
    assert {k['provider']: k['source'] for k in status['keys']}['elevenlabs'] == 'store'


def test_episodes_view_with_and_without_timings(ws, capsys):
    p = create(ws.path('how-dns-works'), language_code='en', model='gpt-4o-mini-tts')
    with open(p.path('text', '01-dns.md'), 'w', encoding='utf-8') as f:
        f.write('# Episode 01 – DNS\n\n## Names\nMODERATOR: Hello there.\n<!-- note -->\nGUEST: Hi.\n'
                '## Records\nMODERATOR: A record maps a name.\n')
    assert main(['--json', 'episodes', p.dir]) == 0
    ep = json.loads(capsys.readouterr().out)['episodes'][0]
    assert ep['title'] == 'Episode 01 – DNS' and ep['audio'] is None
    assert [c['first_line'] for c in ep['chapters']] == [1, 3]
    assert [l['speaker'] for l in ep['lines']] == ['MODERATOR', 'GUEST', 'MODERATOR']

    os.makedirs(p.path('audio'), exist_ok=True)
    open(p.path('audio', '01-dns.mp3'), 'wb').close()
    manifest = {'duration': 6.0, 'lines': [{'speaker': 'MODERATOR', 'start': 0.0, 'end': 2.0},
                                           {'speaker': 'GUEST', 'start': 2.0, 'end': 3.0},
                                           {'speaker': 'MODERATOR', 'start': 3.0, 'end': 6.0}]}
    with open(p.path('audio', '01-dns.json'), 'w', encoding='utf-8') as f:
        json.dump(manifest, f)
    main(['--json', 'episodes', p.dir, '-e', '01'])
    ep = json.loads(capsys.readouterr().out)['episodes'][0]
    assert ep['audio']['timed'] and ep['audio']['duration'] == 6.0
    assert [c['start'] for c in ep['chapters']] == [0.0, 3.0]
    assert ep['lines'][1]['start'] == 2.0

    manifest['lines'].pop()  # the script changed after the build: no timings, audio still playable
    with open(p.path('audio', '01-dns.json'), 'w', encoding='utf-8') as f:
        json.dump(manifest, f)
    main(['--json', 'episodes', p.dir])
    ep = json.loads(capsys.readouterr().out)['episodes'][0]
    assert ep['audio'] and not ep['audio']['timed'] and 'start' not in ep['lines'][0]


def test_new_with_speakers_info_and_workspace_gitignore(ws, monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(ws.dir)
    assert main(['--json', 'new', 'quiet-hour', '--title', 'Quiet hour', '--language', 'en',
                 '--speakers', 'host, expert']) == 0
    capsys.readouterr()
    gi = open(os.path.join(ws.dir, '.gitignore'), encoding='utf-8').read()
    assert '*/audio/**/*.mp3' in gi and '*/cache/' in gi
    main(['--json', 'info', 'quiet-hour'])
    info = json.loads(capsys.readouterr().out)
    assert info['title'] == 'Quiet hour' and info['owner'] == 'own' and info['dir'].endswith('quiet-hour')
    outside = create(str(tmp_path / 'elsewhere' / 'side-project'))
    main(['--json', 'info', outside.dir])
    assert json.loads(capsys.readouterr().out)['slug'] == 'side-project'
    main(['--json', 'workspace', 'status'])
    st = json.loads(capsys.readouterr().out)
    assert st['projects_dir'] == ws.projects_dir and st['projects'][0]['dir'].endswith('quiet-hour')
    assert json.load(open(os.path.join(ws.dir, 'quiet-hour', 'podcast.json'), encoding='utf-8'))['speakers'] == ['HOST', 'EXPERT']


def test_info_names_the_repository_a_podcast_belongs_to(tmp_path, capsys):
    repo = tmp_path / 'learning-app'
    (repo / '.git').mkdir(parents=True)
    (repo / 'README.md').write_text('# Learning app\n\n[![ci](x)](y)\n\nAn app that teaches [DNS](https://x) '
                                    'with *short* lessons.\nSecond line.\n\nMore text.\n', encoding='utf-8')
    p = create(str(repo / 'podcast' / 'dns-basics'))
    main(['--json', 'info', p.dir])
    r = json.loads(capsys.readouterr().out)['repo']
    assert r['name'] == 'learning-app'
    assert r['about'] == 'An app that teaches DNS with short lessons. Second line.'


def test_models_and_configure(tmp_path, capsys):
    p = create(str(tmp_path / 'voices-test'), language_code='cs', model='gpt-4o-mini-tts')
    main(['--json', 'models', p.dir])
    m = json.loads(capsys.readouterr().out)
    ids = {x['id']: x for x in m['models']}
    assert m['language'] == 'cs' and ids['eleven_v4']['default'] and ids['gpt-4o-mini-tts']['ends'] == '2027-01-06' and ids['gpt-4o-mini-tts']['usd_per_hour'] > 0
    assert 'marin' in m['providers']['openai']['voices'] and m['providers']['elevenlabs']['voices'] is None

    assert main(['--json', 'configure', p.dir, '--voice', 'guest=coral']) == 0
    cfg = json.load(open(p.path('podcast.json'), encoding='utf-8'))
    assert cfg['voices']['GUEST'] == 'coral' and cfg['tts']['model'] == 'gpt-4o-mini-tts'
    main(['--json', 'configure', p.dir, '--model', 'tts-1-hd'])       # same provider: settings kept
    cfg = json.load(open(p.path('podcast.json'), encoding='utf-8'))
    assert cfg['tts']['model'] == 'tts-1-hd' and cfg['voices']['GUEST'] == 'coral' and 'instructions' in cfg['tts']
    main(['--json', 'configure', p.dir, '--model', 'eleven_multilingual_v2', '--voice', 'MODERATOR=abc123'])
    cfg = json.load(open(p.path('podcast.json'), encoding='utf-8'))
    assert cfg['tts']['provider'] == 'elevenlabs' and 'voice_settings' in cfg['tts']
    assert cfg['voices'] == {'MODERATOR': 'abc123', 'GUEST': None}
    capsys.readouterr()
    assert main(['--json', 'configure', p.dir, '--voice', 'NOBODY=x']) == 2


def test_prompt_for_another_project(capsys):
    assert main(['--json', 'handoff', '--prompt', '--title', ' How DNS  works ']) == 0
    text = json.loads(capsys.readouterr().out)['text']
    assert text.startswith('Make a podcast "How DNS works" with podcastz')
    assert 'plugin/skills/prepare/SKILL.md' in text and 'podcastz open' in text and '{' not in text
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    for path in ('plugin/skills/prepare/SKILL.md', 'core/src/podcastz/templates/handoff.md', 'docs/getting-started.md'):
        assert path in text and os.path.isfile(os.path.join(root, *path.split('/')))  # the links lead somewhere


def test_one_podcast_is_not_a_workspace(tmp_path):
    p = create(str(tmp_path / 'how-dns-works'))
    assert main(['workspace', 'init', p.dir]) == 2
    assert not os.path.exists(p.path('podcastz.workspace.json'))


def test_handoff_and_open(tmp_path, monkeypatch, capsys):
    assert main(['handoff']) == 0
    text = capsys.readouterr().out
    assert 'podcastz new' in text and 'podcastz open' in text and 'SPEAKER: text' in text
    p = create(str(tmp_path / 'client-repo' / 'podcast' / 'dns-basics'))
    started = {}

    class FakePopen:
        def __init__(self, cmd, env=None, **kw):
            started['cmd'], started['env'] = cmd, env

    monkeypatch.setattr('subprocess.Popen', FakePopen)
    monkeypatch.setenv('PODCASTZ_APP', str(tmp_path / 'podcastz-app.exe'))
    monkeypatch.setenv('PODCASTZ_SPAWNED_BY_APP', '1')
    monkeypatch.chdir(p.dir)
    assert main(['--json', 'open']) == 0
    assert started['cmd'][-1] == p.dir and 'PODCASTZ_SPAWNED_BY_APP' not in started['env']
    monkeypatch.delenv('PODCASTZ_APP')
    monkeypatch.setattr('podcastz.cli.find_app', lambda: None)
    capsys.readouterr()
    assert main(['--json', 'open', p.dir]) == 2


def test_json_build_dry_run(ws, monkeypatch, capsys):
    p = create(ws.path('how-dns-works'), language_code='en', model='gpt-4o-mini-tts')
    with open(p.path('text', '01-dns.md'), 'w', encoding='utf-8') as f:
        f.write('# Episode 01 – DNS\n\nMODERATOR: Hello there.\nGUEST: Hi.\n')
    assert main(['--json', 'build', p.dir, '--dry-run']) == 0
    plan = json.loads(capsys.readouterr().out.splitlines()[0])
    assert plan['event'] == 'plan' and plan['to_generate'] == len('Hello there.') + len('Hi.')
    monkeypatch.chdir(ws.dir)
    assert main(['--json', 'workspace', 'status']) == 0
    st = json.loads(capsys.readouterr().out)
    assert st['projects'][0]['slug'] == 'how-dns-works'


def test_estimate_says_what_each_episode_needs(ws, monkeypatch, capsys):
    p = create(ws.path('how-dns-works'), language_code='en', model='gpt-4o-mini-tts')
    for name, body in (('01-dns.md', 'MODERATOR: Hello there.\nGUEST: Hi.\n'), ('02-zones.md', 'MODERATOR: Zones.\n')):
        with open(p.path('text', name), 'w', encoding='utf-8') as f:
            f.write(f'# {name}\n\n{body}')
    p = Project(p.dir)
    # episode 01: every line cached and an MP3 newer than the script -> current
    for _, _, _, seg in p.plan('01-dns.md'):
        os.makedirs(os.path.dirname(seg), exist_ok=True)
        with open(seg, 'wb') as f:
            f.write(b'\0' * 2000)
    with open(p.path('audio', '01-dns.mp3'), 'wb') as f:
        f.write(b'\0' * 10)
    with open(p.path('audio', '01-dns.json'), 'w', encoding='utf-8') as f:
        json.dump({'duration': 90, 'production': {'encoding': ENCODING}}, f)
    # no ffprobe needed: the duration comes from the manifest, a missing tool does not fail the estimate
    monkeypatch.setattr('podcastz.audio.shutil.which', lambda name: None)
    assert main(['--json', 'estimate', p.dir]) == 0
    rows = {r['episode']: r for r in json.loads(capsys.readouterr().out.strip().splitlines()[-1])['episodes']}
    assert rows['01-dns']['status'] == 'current' and rows['01-dns']['audio_min'] == 1.5
    assert rows['02-zones']['status'] == 'none' and rows['02-zones']['lines_to_generate'] == 1
    # a changed line in 01 -> regenerate that line only
    with open(p.path('text', '01-dns.md'), 'a', encoding='utf-8') as f:
        f.write('GUEST: Bye.\n')
    assert main(['--json', 'estimate', p.dir]) == 0
    rows = {r['episode']: r for r in json.loads(capsys.readouterr().out.strip().splitlines()[-1])['episodes']}
    assert rows['01-dns']['status'] == 'regenerate' and rows['01-dns']['lines_to_generate'] == 1


def test_source_origin_inside_the_client_repository(tmp_path, capsys):
    repo = tmp_path / 'client-app'
    (repo / '.git').mkdir(parents=True)
    (repo / 'docs').mkdir()
    (repo / 'docs' / 'practical-exam.md').write_text('# Practical exam\n', encoding='utf-8')
    (tmp_path / 'outside.md').write_text('secret', encoding='utf-8')
    p = create(str(repo / 'podcast' / 'exam-prep'), language_code='en')
    sources.add(p, 'Practical exam', 'docs/practical-exam.md', kind='user-file')
    sources.add(p, 'Docs folder', 'docs', kind='user-file')
    sources.add(p, 'Outside', str(tmp_path / 'outside.md'), kind='user-file')
    sources.add(p, 'Web', 'https://example.org/x', kind='web')
    main(['--json', 'source', 'list', p.dir])
    listed = {s['id']: s for s in json.loads(capsys.readouterr().out.strip().splitlines()[-1])['sources']}
    assert listed['s001']['origin_path'] == str(repo / 'docs' / 'practical-exam.md') and listed['s001']['origin_text']
    assert listed['s002']['origin_dir'] is True
    assert 'origin_path' not in listed['s003'] and 'origin_path' not in listed['s004']
    main(['--json', 'source', 'read', p.dir, 's001'])
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])['text'] == '# Practical exam\n'
    with pytest.raises(PodcastzError):
        sources.read_origin(p, sources.items(p)[2])
