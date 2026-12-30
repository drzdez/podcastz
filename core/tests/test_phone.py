import json
import os
import zipfile

import pytest

from podcastz import PodcastzError, phone, recordings
from podcastz import workspace as wsmod
from podcastz.cli import main, save_for_phone
from podcastz.project import Project, create


def podcast(folder, audio=b'one'):
    create(str(folder), language_code='en', title='How DNS works')
    p = Project(str(folder))
    with open(p.path('text', '01-names.md'), 'w', encoding='utf-8') as f:
        f.write('# Episode 01 – Names\n\n## Start\nMODERATOR: Hello.\n')
    record(p, audio)
    return p


def record(p, audio):
    with open(p.path('audio', '01-names.mp3'), 'wb') as f:
        f.write(audio)


@pytest.fixture
def own(tmp_path):
    return podcast(wsmod.init(str(tmp_path / 'casts')).path('how-dns-works'))


@pytest.fixture
def folder(tmp_path):
    d = tmp_path / 'phone'
    d.mkdir()
    return d


def audio_in(folder, name='how-dns-works'):
    with zipfile.ZipFile(folder / f'{name}.podcast.zip') as z:
        return z.read('01-names.mp3')


def test_own_podcast_is_kept_current(own, folder, capsys):
    save_for_phone(own)  # nothing is set: nothing happens
    phone.set_folder(str(folder))
    assert phone.status(own)['saved'] is None
    save_for_phone(own)
    assert audio_in(folder) == b'one' and phone.status(own)['saved'] == 'current'
    before = (folder / 'how-dns-works.podcast.zip').read_bytes()
    assert phone.save(own)['changed'] is False  # the phone would download it again for nothing
    assert (folder / 'how-dns-works.podcast.zip').read_bytes() == before
    record(own, b'two')
    os.utime(own.path('audio', '01-names.mp3'), (4e9, 4e9))
    assert phone.status(own)['saved'] == 'older'
    save_for_phone(own)
    assert audio_in(folder) == b'two'
    assert os.listdir(folder) == ['how-dns-works.podcast.zip'] and not os.path.exists(own.path('cache', 'how-dns-works.podcast.zip'))


def test_other_projects_only_when_switched_on_and_off_takes_it_out(tmp_path, folder):
    p = podcast(tmp_path / 'elsewhere' / 'guide')
    phone.set_folder(str(folder))
    save_for_phone(p)
    assert os.listdir(folder) == []
    phone.switch(p, True)
    save_for_phone(p)
    assert os.listdir(folder) == ['guide.podcast.zip']
    assert phone.switch(p, False) is True and os.listdir(folder) == []


def test_two_podcasts_of_one_name_do_not_replace_each_other(own, tmp_path, folder):
    other = podcast(tmp_path / 'elsewhere' / 'how-dns-works', b'other')
    phone.set_folder(str(folder))
    phone.save(own)
    with pytest.raises(PodcastzError, match='another podcast'):
        phone.save(other)
    assert phone.switch(other, False) is False and audio_in(folder) == b'one'


def test_folders_that_must_not_be_shared_are_refused(own, tmp_path, folder):
    copy = tmp_path / 'copy'
    copy.mkdir()
    recordings.set_config('folder', str(copy))
    for bad in (copy, tmp_path, own.dir, tmp_path / 'casts', tmp_path / 'none'):
        with pytest.raises(PodcastzError):
            phone.set_folder(str(bad))
    assert phone.config()['path'] is None


def test_problem_never_spoils_the_finished_audio(own, folder, capsys):
    phone.set_folder(str(folder))
    folder.rmdir()
    save_for_phone(own)
    assert 'not saved for the phone' in capsys.readouterr().out


def test_commands(own, tmp_path, folder, capsys):
    foreign = podcast(tmp_path / 'elsewhere' / 'guide')

    def run(*args):
        assert main(['--json', 'phone', *args]) == 0
        return [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert run('config')[-1]['path'] is None
    assert run('config', '--folder', str(folder))[-1]['available'] is True
    assert [(x['slug'], x['on']) for x in run('status', own.dir, foreign.dir)[-1]['podcasts']] == [('how-dns-works', True), ('guide', False)]
    assert run('save', own.dir, foreign.dir)[0]['event'] == 'phone'
    assert os.listdir(folder) == ['how-dns-works.podcast.zip']
    run('on', foreign.dir)
    assert sorted(os.listdir(folder)) == ['guide.podcast.zip', 'how-dns-works.podcast.zip']
    run('off', own.dir)
    assert os.listdir(folder) == ['guide.podcast.zip']
    assert run('config', '--none')[-1]['path'] is None
