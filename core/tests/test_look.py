import io
import json
import os
import zipfile

import pytest

from podcastz import PodcastzError, look, phone
from podcastz import workspace as wsmod
from podcastz.cli import main
from podcastz.project import Project, create

JPEG = b'\xff\xd8\xff' + b'0' * 50


@pytest.fixture
def p(tmp_path):
    path = wsmod.init(str(tmp_path / 'casts')).path('how-dns-works')
    create(path, title='How DNS works', language_code='en')
    p = Project(path)
    with open(p.path('text', '01-names.md'), 'w', encoding='utf-8') as f:
        f.write('# Episode 01 – Names\n\nMODERATOR: Hello.\n')
    with open(p.path('audio', '01-names.mp3'), 'wb') as f:
        f.write(b'one')
    return p


def test_every_theme_has_a_picture_and_an_icon():
    for tid, t in look.themes().items():
        assert look._type(look.builtin(tid)) == 'png' and 0 < len(t['icon']) <= look.MAX_ICON


@pytest.mark.parametrize('title, episodes, theme', [
    ('Hra go', (), 'strategy'), ('Pravidla karetní hry', (), 'card-game'), ('Pravidla deskové hry', (), 'board-game'),
    ('Letectví pro začátečníky', (), 'aviation'), ('Dějiny Říma', (), 'history'), ('Google and gothic', (), 'podcast'),
    ('Course', ('Zákon o zbraních', 'Střelnice', 'Zbraně doma', 'Kde se smí střílet', 'Bezpečné střelivo', 'Zbraně', 'Střelba', 'Střelci'), 'shooting'),
])
def test_suggestion(title, episodes, theme):
    assert look.suggest(title, '', episodes) == theme


def test_a_general_word_does_not_outweigh_the_kind_of_game():
    assert look.suggest('Karetní hra: pravidla hry', 'Jak začít hrát hru.') == 'card-game'
    assert look.suggest('Hra pro dva') == 'board-game'


def test_choosing_and_returning_to_the_suggestion(p):
    assert look.of(p) == {'description': '', 'icon': '🌐', 'cover': 'internet', 'chosen': [], 'version': 'internet'}
    seen = look.change(p, 'Who answers\nwhen you type a name.', '🦉', 'space')
    assert (seen['description'], seen['icon'], seen['cover']) == ('Who answers when you type a name.', '🦉', 'space')
    assert look.of(Project(p.dir))['chosen'] == ['description', 'icon', 'cover']
    seen = look.change(p, image=JPEG)
    assert seen['cover'] == 'own' and look.picture(p) == ('cover.jpg', JPEG)
    look.change(p, image=look.builtin('maps'))
    assert look.picture(p)[0] == 'cover.png' and not os.path.exists(p.path('cover.jpg'))
    assert look.change(p, '', '', '')['chosen'] == []
    for bad in ({'cover': '../x'}, {'image': b'text'}, {'icon': 'a b'}, {'description': 'x' * 301}):
        with pytest.raises(PodcastzError):
            look.change(p, **bad)


def test_a_lost_own_picture_falls_back(p):
    look.change(p, image=JPEG)
    os.remove(p.path('cover.jpg'))
    assert look.of(p)['cover'] == 'internet'


def test_command_and_the_phone(p, tmp_path, capsys, monkeypatch):
    folder = tmp_path / 'phone'
    folder.mkdir()
    phone.set_folder(str(folder))
    phone.save(p)

    def run(*args):
        assert main(['--json', 'look', *args]) == 0
        return json.loads(capsys.readouterr().out.splitlines()[-1])
    assert run('--themes', '--image')['themes'][0]['image'].startswith('data:image/png;base64,')
    look.change(p, description='Short.')
    assert phone.status(p)['saved'] == 'older'
    monkeypatch.setattr('sys.stdin', io.StringIO(look.data_uri('cover.jpg', JPEG)))
    assert run(p.dir, '--cover', '-', '--image')['image'] == look.data_uri('cover.jpg', JPEG)
    assert phone.status(Project(p.dir))['saved'] == 'current'
    with zipfile.ZipFile(folder / 'how-dns-works.podcast.zip') as z:
        about = json.loads(z.read('podcast.json'))
        assert z.read('cover.jpg') == JPEG
    assert (about['description'], about['icon'], about['cover']) == ('Short.', '🌐', 'cover.jpg')
