import datetime
import hashlib
import io
import json
import os
import re
import threading
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from podcastz import PodcastzError, recordings, s3, secrets_store
from podcastz import workspace as wsmod
from podcastz.cli import copy_recordings, main
from podcastz.project import Project, create


def podcast(root, name='casts'):
    ws = wsmod.init(str(root / name))
    create(ws.path('how-dns-works'), language_code='en', title='How DNS works')
    p = Project(ws.path('how-dns-works'))
    put(p, 'text/01-names.md', '# Episode 01\n')
    return p


def put(p, rel, text):
    f = p.path(*rel.split('/'))
    os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f, 'w', encoding='utf-8', newline='') as fh:
        fh.write(text)


def get(p, rel):
    with open(p.path(*rel.split('/')), encoding='utf-8') as f:
        return f.read()


@pytest.fixture
def recorded(tmp_path):
    p = podcast(tmp_path)
    for rel in ('audio/01-names.mp3', 'cache/tts/01-names/aa.mp3', 'cache/tts/01-names/bb.mp3'):
        put(p, rel, 'sound of ' + rel)
    put(p, 'audio/samples/x.mp3', 'sample')
    put(p, 'cache/norm/01-names/aa.wav', 'free')
    return p


class FakeS3(BaseHTTPRequestHandler):
    """Checks the signature with the client's own function (which is checked against Amazon's examples below)."""
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def answer(self, code, body=b''):
        self.send_response(code)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_any(self):
        srv, body = self.server, self.rfile.read(int(self.headers.get('Content-Length') or 0))
        srv.seen.append((self.command, self.path))
        if srv.failures:
            return self.answer(srv.failures.pop())
        now = datetime.datetime.strptime(self.headers['x-amz-date'], '%Y%m%dT%H%M%SZ')
        sha = hashlib.sha256(body).hexdigest()
        want = s3.sign(self.command, f'http://{self.headers["host"]}{self.path}', {}, sha, 'test-id', 'test-secret', 'auto', now)
        if want['authorization'] != self.headers['authorization']:
            return self.answer(403, b'<Error><Code>SignatureDoesNotMatch</Code></Error>')
        u = urllib.parse.urlsplit(self.path)
        bucket, _, key = urllib.parse.unquote(u.path).lstrip('/').partition('/')
        if bucket != 'casts':
            return self.answer(404, b'<Error><Code>NoSuchBucket</Code></Error>')
        if self.command == 'PUT':
            srv.objects[key] = body
            return self.answer(200)
        if key:
            return self.answer(200, srv.objects[key]) if key in srv.objects else self.answer(404, b'<Error><Code>NoSuchKey</Code></Error>')
        q = dict(urllib.parse.parse_qsl(u.query))
        keys = sorted(k for k in srv.objects if k.startswith(q['prefix']) and k > q.get('continuation-token', ''))
        page, more = keys[:2], len(keys) > 2
        items = ''.join(f'<Contents><Key>{k}</Key><Size>{len(srv.objects[k])}</Size></Contents>' for k in page)
        token = f'<NextContinuationToken>{page[-1]}</NextContinuationToken>' if more else ''
        self.answer(200, f'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">{items}{token}</ListBucketResult>'.encode())

    do_GET = do_PUT = handle_any


@pytest.fixture
def server(monkeypatch):
    srv = ThreadingHTTPServer(('127.0.0.1', 0), FakeS3)
    srv.objects, srv.seen, srv.failures = {}, [], []
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(s3.time, 'sleep', lambda s: None)
    yield srv
    srv.shutdown()
    srv.server_close()


@pytest.fixture(params=['folder', 's3'])
def place(request, tmp_path):
    """The two kinds of places behave the same."""
    if request.param == 'folder':
        os.makedirs(tmp_path / 'OneDrive' / 'Casts')
        recordings.set_config('folder', folder=str(tmp_path / 'OneDrive' / 'Casts'), link='https://example.com/casts')
    else:
        srv = request.getfixturevalue('server')
        secrets_store.set_s3_keys('test-id', 'test-secret')
        recordings.set_config('s3', endpoint=f'http://127.0.0.1:{srv.server_port}', region='auto', bucket='casts', prefix='my casts')
    return recordings.place()


def test_signature_matches_the_examples_in_the_amazon_documentation():
    now = datetime.datetime(2013, 5, 24)
    key = 'AKIAIOSFODNN7EXAMPLE', 'wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY', 'us-east-1', now
    h = s3.sign('GET', 'https://examplebucket.s3.amazonaws.com/test.txt', {'Range': 'bytes=0-9'}, s3.EMPTY, *key)
    assert h['authorization'].endswith('Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41')
    h = s3.sign('GET', 'https://examplebucket.s3.amazonaws.com/?max-keys=2&prefix=J', {}, s3.EMPTY, *key)
    assert h['authorization'].endswith('Signature=34b48302e7b5fa45bde8084f4b7868a86f0a534bc59db6670ed5711ef69dc6f7')


def test_copy_and_restore_on_another_computer(recorded, place, tmp_path):
    p = recorded
    recordings.test()
    st = recordings.status(p)
    assert st['own'] and st['files'] == 3 and st['pending'] == 3 and st['missing'] == []
    seen = []
    r = recordings.backup(p, on_progress=lambda *a: seen.append(a))
    assert r['copied'] == 3 and r['conflicts'] == [] and seen[-1] == (3, 3)
    st = recordings.status(p)
    assert st['pending'] == 0 and st['at']
    assert recordings.backup(p)['copied'] == 0
    pointer = json.loads(get(p, 'recordings.json'))
    assert list(pointer['episodes']) == ['audio/01-names.mp3'] and pointer['segments']['files'] == 2
    assert 'test-id' not in json.dumps(pointer) and 'test-secret' not in json.dumps(pointer)
    # the other computer has the scripts and recordings.json from git, and no recordings
    q = podcast(tmp_path, 'second')
    put(q, 'recordings.json', get(p, 'recordings.json'))
    assert recordings.status(q)['missing'] == ['audio/01-names.mp3']
    assert recordings.restore(q)['copied'] == 3
    assert get(q, 'cache/tts/01-names/bb.mp3') == 'sound of cache/tts/01-names/bb.mp3'
    st = recordings.status(q)
    assert st['pending'] == 0 and st['missing'] == []
    # a new recording there; this computer has the old one and must not put it back
    put(q, 'audio/01-names.mp3', 'better')
    assert recordings.backup(q)['copied'] == 1
    put(p, 'cache/tts/01-names/cc.mp3', 'new here')
    r = recordings.backup(p)
    assert r['copied'] == 1 and r['conflicts'] == ['audio/01-names.mp3']
    assert recordings.restore(p)['conflicts'] == [] and get(p, 'audio/01-names.mp3') == 'better'
    # changed on both computers: nothing is lost without a decision
    put(p, 'audio/01-names.mp3', 'mine')
    put(q, 'audio/01-names.mp3', 'yours')
    recordings.backup(q)
    assert recordings.backup(p)['conflicts'] == recordings.restore(p)['conflicts'] == ['audio/01-names.mp3']
    assert get(p, 'audio/01-names.mp3') == 'mine'
    assert recordings.backup(p, prefer_local=True)['copied'] == 1
    assert recordings.restore(q)['conflicts'] == [] and get(q, 'audio/01-names.mp3') == 'mine'


def test_status_never_touches_the_record_of_a_running_copy(recorded, place):
    recordings.backup(recorded)
    f = recorded.path('cache', 'backup.json')
    before = os.stat(f).st_mtime_ns
    with ThreadPoolExecutor(8) as pool:  # result() raises what failed in a thread
        assert [f.result()['pending'] for f in [pool.submit(recordings.status, recorded) for _ in range(40)]] == [0] * 40
    assert os.stat(f).st_mtime_ns == before and recordings.status(recorded)['pending'] == 0
    assert not [x for x in os.listdir(recorded.path('cache')) if x.endswith('.tmp')]


def test_deleted_here_stays_in_the_copy_and_damage_is_found(recorded, place):
    recordings.backup(recorded)
    os.remove(recorded.path('audio', '01-names.mp3'))
    recordings.backup(recorded)
    assert recordings.status(recorded)['missing'] == ['audio/01-names.mp3']
    good = place.read('how-dns-works/audio/01-names.mp3')
    place.write('how-dns-works/audio/01-names.mp3', b'half')
    with pytest.raises(PodcastzError, match='damaged'):
        recordings.restore(recorded)
    assert not os.path.exists(recorded.path('audio', '01-names.mp3')) and not os.path.exists(recorded.path('audio', '01-names.mp3.part'))
    place.write('how-dns-works/audio/01-names.mp3', good)
    assert recordings.restore(recorded)['copied'] == 1


def test_files_outside_the_podcast_are_never_written(recorded, place):
    recordings.backup(recorded)
    m = json.loads(place.read('how-dns-works/manifest.json'))
    for bad in ('../evil.mp3', 'audio/../../evil.mp3', 'audio/x.exe', 'text/01-names.mp3', 'audio/C:/evil.mp3', 'audio\\evil.mp3'):
        m['files'][bad] = {'size': 1, 'sha256': 'x'}
    place.write('how-dns-works/manifest.json', json.dumps(m).encode())
    assert recordings.restore(recorded) == {'copied': 0, 'bytes': 0, 'conflicts': [], 'place': recordings.label(recordings.config())}


def test_another_podcast_of_the_same_name_gets_its_own_folder(recorded, place, tmp_path):
    recordings.backup(recorded)
    ws = wsmod.init(str(tmp_path / 'other'))
    create(ws.path('how-dns-works'), language_code='en', title='Something else')
    q = Project(ws.path('how-dns-works'))
    put(q, 'audio/01-names.mp3', 'different')
    assert recordings.backup(q)['conflicts'] == []
    assert place.read('how-dns-works/audio/01-names.mp3') == b'sound of audio/01-names.mp3'
    assert place.read('how-dns-works-2/audio/01-names.mp3') == b'different'
    assert recordings.backup(q)['copied'] == 0


def test_s3_errors_are_explained_and_keys_never_shown(server, recorded, capsys):
    url = f'http://127.0.0.1:{server.server_port}'
    recordings.set_config('s3', endpoint=url, region='auto', bucket='casts')
    with pytest.raises(PodcastzError, match='No keys'):
        recordings.test()
    secrets_store.set_s3_keys('test-id', 'wrong-value')
    with pytest.raises(PodcastzError, match='does not belong') as e:
        recordings.test()
    assert 'wrong-value' not in str(e.value)
    secrets_store.set_s3_keys('test-id', 'test-secret')
    server.failures = [503, 500]  # temporary failures are tried again
    recordings.test()
    server.failures = [500] * 3
    with pytest.raises(PodcastzError, match='HTTP 500'):
        recordings.test()
    server.failures = []
    assert main(['--json', 'recordings', 'config']) == 0
    text = capsys.readouterr().out
    assert json.loads(text)['keys'] == 'store' and 'test-secret' not in text and 'test-id' not in text
    recordings.set_config('s3', endpoint=url, region='auto', bucket='nothing')
    with pytest.raises(PodcastzError, match='bucket does not exist'):
        recordings.backup(recorded)


def test_settings_are_checked(tmp_path, recorded):
    for kw, text in (({'kind': 'folder', 'folder': str(tmp_path / 'nowhere')}, 'does not exist'),
                     ({'kind': 'folder', 'folder': recorded.dir}, 'inside the folder with your podcasts'),
                     ({'kind': 's3', 'endpoint': 'http://s3.example.com', 'bucket': 'casts'}, 'https'),
                     ({'kind': 's3', 'endpoint': 'https://s3.example.com/casts', 'bucket': 'casts'}, 'without the bucket'),
                     ({'kind': 's3', 'endpoint': 'https://id:secret@s3.example.com', 'bucket': 'casts'}, 'must look like'),
                     ({'kind': 's3', 'region': 'eu-west-1', 'bucket': ''}, 'name of the bucket'),
                     ({'kind': 'folder', 'folder': str(tmp_path), 'link': 'javascript:x'}, 'https')):
        with pytest.raises(PodcastzError, match=text):
            recordings.set_config(**kw)
    assert recordings.set_config('s3', region='eu-west-1', bucket='casts')['endpoint'] == 'https://s3.eu-west-1.amazonaws.com'


def test_keys_come_from_stdin(monkeypatch, capsys, fake_vault):
    monkeypatch.setattr('sys.stdin', io.StringIO('test-id\ntest-secret\n'))
    assert main(['--json', 'recordings', 'set-keys']) == 0
    assert secrets_store.s3_keys() == ('test-id', 'test-secret')
    assert 'test-' not in capsys.readouterr().out
    assert main(['--json', 'recordings', 'delete-keys']) == 0 and not fake_vault.data


def test_automatic_copy_only_for_own_podcasts_and_never_fatal(recorded, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr('podcastz.cli.JSON', False)  # an earlier test may have left it on
    os.makedirs(tmp_path / 'copy')
    copy_recordings(recorded)  # nothing is set: nothing happens
    assert capsys.readouterr().out == ''
    recordings.set_config('folder', folder=str(tmp_path / 'copy'))
    create(str(tmp_path / 'app' / 'podcast'), language_code='en')
    foreign = Project(str(tmp_path / 'app' / 'podcast'))
    put(foreign, 'audio/01-a.mp3', 'x')
    copy_recordings(foreign)
    assert os.listdir(tmp_path / 'copy') == []
    copy_recordings(recorded)
    assert re.search(r'3 recordings copied', capsys.readouterr().out)
    os.rename(tmp_path / 'copy', tmp_path / 'unplugged')
    copy_recordings(recorded)
    assert 'not available' in capsys.readouterr().out and not os.path.exists(tmp_path / 'copy')
