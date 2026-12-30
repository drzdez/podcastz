import json
import os
import shutil
import subprocess

import pytest

from podcastz import PodcastzError, storage
from podcastz import workspace as wsmod
from podcastz.cli import main
from podcastz.project import Project, create

pytestmark = pytest.mark.skipif(not shutil.which('git'), reason='git is not installed')


def git(cwd, *args):
    return subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True, text=True, encoding='utf-8').stdout.strip()


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch, tmp_path):
    """No settings, identity or hooks of the computer's user."""
    cfg = tmp_path / 'gitconfig'
    cfg.write_text('[user]\n\tname = Test\n\temail = test@example.com\n[init]\n\tdefaultBranch = main\n', encoding='utf-8')
    monkeypatch.setenv('GIT_CONFIG_GLOBAL', str(cfg))
    monkeypatch.setenv('GIT_CONFIG_NOSYSTEM', '1')
    monkeypatch.setenv('GIT_CEILING_DIRECTORIES', str(tmp_path))
    for name in ('OneDrive', 'OneDriveConsumer', 'OneDriveCommercial'):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def repo(tmp_path):
    """A workspace in a repository with a remote: two podcasts, nothing committed yet."""
    git(tmp_path, 'init', '-q', '--bare', 'remote.git')
    ws = wsmod.init(str(tmp_path / 'casts'))
    git(ws.dir, 'init', '-q')
    git(ws.dir, 'remote', 'add', 'origin', str(tmp_path / 'remote.git'))
    for slug in ('how-dns-works', 'how-tls-works'):
        create(ws.path(slug), language_code='en', title=slug.replace('-', ' '))
    return ws


def write(p, name, text):
    os.makedirs(os.path.dirname(os.path.join(p.dir, name)), exist_ok=True)
    with open(os.path.join(p.dir, name), 'w', encoding='utf-8') as f:
        f.write(text)


def test_push_saves_only_this_podcast(repo, tmp_path):
    p = Project(repo.path('how-dns-works'))
    write(p, 'sources/překlad jmen.md', 'text')
    write(p, 'audio/01-intro.mp3', 'sound')
    write(p, 'cache/tts/x.mp3', 'sound')
    st = storage.status(p)
    names = [f['path'] for f in st['files']]
    assert st['kind'] == 'git' and st['branch'] == 'main' and not st['to_push'] and st['next_version'] == 'v1'
    assert 'how-dns-works/sources/překlad jmen.md' in names and 'podcastz.workspace.json' in names
    assert not [n for n in names if n.endswith('.mp3') or 'how-tls-works' in n]
    git(repo.dir, 'add', 'how-tls-works/BRIEF.md')  # staged by the user, not part of this podcast
    r = storage.push(p, 'DNS sources')
    assert r['commit'] and r['pushed']
    sent = git(tmp_path / 'remote.git', '-c', 'core.quotepath=false', 'ls-tree', '-r', '--name-only', 'main').splitlines()
    assert sorted(sent) == sorted(names)
    assert git(repo.dir, 'diff', '--cached', '--name-only') == 'how-tls-works/BRIEF.md'
    st = storage.status(p)
    assert st['files'] == [] and st['ahead'] == 0 and not st['to_push']
    assert storage.push(p) == {'commit': None, 'files': 0, 'pushed': False, 'remote': 'origin'}
    os.remove(os.path.join(p.dir, 'sources', 'překlad jmen.md'))
    assert [f['change'] for f in storage.status(p)['files']] == ['deleted']
    assert storage.push(p)['pushed']


def test_versions_are_tags_of_one_podcast(repo, tmp_path):
    dns, tls = Project(repo.path('how-dns-works')), Project(repo.path('how-tls-works'))
    assert storage.version(dns)['tag'] == 'how-dns-works/v1'
    write(dns, 'text/01-intro.md', '# Episode 01\n')
    r = storage.version(dns, message='Clearer introduction')
    assert r['version'] == 'v2' and r['commit'] and r['pushed']
    assert storage.version(tls)['version'] == 'v1'
    assert git(tmp_path / 'remote.git', 'tag').splitlines() == ['how-dns-works/v1', 'how-dns-works/v2', 'how-tls-works/v1']
    st = storage.status(dns)
    assert {v['name']: v['message'] for v in st['versions']} == {'v1': 'how dns works v1', 'v2': 'Clearer introduction'}
    assert st['next_version'] == 'v3'
    with pytest.raises(PodcastzError, match='exists already'):
        storage.version(dns, 'v2')
    for bad in ('two words', '-d', 'a..b'):
        with pytest.raises(PodcastzError, match='version name'):
            storage.version(dns, bad)


def test_newer_changes_in_the_remote_are_never_overwritten(repo, tmp_path):
    p = Project(repo.path('how-dns-works'))
    storage.push(p)
    git(tmp_path, 'clone', '-q', 'remote.git', 'other')
    (tmp_path / 'other' / 'note.txt').write_text('x')
    git(tmp_path / 'other', 'add', '.')
    git(tmp_path / 'other', 'commit', '-q', '-m', 'from another computer')
    git(tmp_path / 'other', 'push', '-q')
    head = git(tmp_path / 'remote.git', 'rev-parse', 'main')
    write(p, 'text/01-intro.md', '# Episode 01\n')
    with pytest.raises(PodcastzError, match='newer changes'):
        storage.version(p)
    assert git(tmp_path / 'remote.git', 'rev-parse', 'main') == head
    st = storage.status(p)
    assert st['versions'] == [] and st['ahead'] == 1 and st['files'] == []  # saved here, the version can be repeated
    git(repo.dir, 'pull', '-q', '--no-rebase', '--no-edit')
    assert storage.version(p)['version'] == 'v1'


def test_repository_without_remote_and_podcast_as_its_own_repository(tmp_path):
    d = str(tmp_path / 'one')
    create(d, language_code='en')
    git(d, 'init', '-q')
    p = Project(d)
    r = storage.version(p)
    assert r['tag'] == 'v1' and not r['pushed'] and storage.status(p)['remote'] is None


def test_credentials_in_the_remote_address_are_not_shown(repo):
    git(repo.dir, 'remote', 'set-url', 'origin', 'https://user:secret@example.invalid/x.git')
    assert storage.status(Project(repo.path('how-dns-works')))['remote_url'] == 'https://example.invalid/x.git'


def test_folder_outside_git(tmp_path, capsys):
    for parent, service in (('OneDrive - Example', 'OneDrive'), ('Dropbox', 'Dropbox'), ('plain', None)):
        d = str(tmp_path / parent / 'cast')
        create(d, language_code='en')
        assert storage.status(Project(d)) == {'kind': 'synced' if service else 'local', 'service': service}
        assert main(['--json', 'storage', 'push', d]) == 2
        assert 'not in a git repository' in json.loads(capsys.readouterr().out)['message']


def test_large_files_and_ignored_folder_are_refused(repo, monkeypatch):
    p = Project(repo.path('how-dns-works'))
    write(p, 'sources/big.txt', 'x' * 200000)
    monkeypatch.setattr(storage, 'MAX_FILE', 100000)
    with pytest.raises(PodcastzError, match='big.txt'):
        storage.push(p)
    with open(repo.path('.gitignore'), 'a', encoding='utf-8') as f:
        f.write('how-dns-works/\n')
    with pytest.raises(PodcastzError, match='ignored by git'):
        storage.push(p)


def test_place_and_connecting_a_repository(tmp_path):
    ws = wsmod.init(str(tmp_path / 'casts'))
    assert storage.place_status(str(tmp_path / 'casts' / 'not' / 'yet'))['kind'] == 'local'
    st = storage.connect(ws.dir)
    assert st['kind'] == 'git' and st['branch'] == 'main' and st['remote'] is None
    for bad in ('ext::sh -c x', '--upload-pack=x', 'https://me:pw@example.com/x.git', 'casts'):
        with pytest.raises(PodcastzError):
            storage.connect(ws.dir, bad)
    assert storage.connect(ws.dir, 'https://example.com/me/casts.git')['remote_url'] == 'https://example.com/me/casts.git'
    with pytest.raises(PodcastzError, match='already'):
        storage.connect(ws.dir, 'https://example.com/me/other.git')
