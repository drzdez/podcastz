"""The folder for the phone app: after each generation the package of the podcast (package.py) is saved there.

The folder is usually synchronised and shared by a link, which the app on the phone reads. So only finished packages
go in, and by themselves only the user's own podcasts; a podcast of another project has to be switched on. The folder
and the switches are a setting of the user on this computer (phone.json), not of the podcast.
"""
import json
import os
import shutil
import zipfile

from . import PodcastzError, look, package, recordings
from .project import load_json, save_json
from .storage import synced_service
from .workspace import find


def config_file():
    return os.path.join(os.path.dirname(recordings.config_file()), 'phone.json')


def config():
    """{'path': folder or None, 'podcasts': {podcast folder: switched on}, 'files': {file name: podcast folder},
    'looks': {file name: fingerprint of the look saved in it}}"""
    f = config_file()
    return {'path': None, 'podcasts': {}, 'files': {}, 'looks': {}, **(load_json(f) if os.path.exists(f) else {})}


def _save(cfg):
    os.makedirs(os.path.dirname(config_file()), exist_ok=True)
    save_json(config_file(), cfg)


def _key(path):
    return os.path.normcase(os.path.realpath(path))


def _inside(path, folder):
    return (_key(path) + os.sep).startswith(_key(folder) + os.sep)


def set_folder(folder):
    """None switches it off; the files already saved stay."""
    cfg = config()
    if folder is not None:
        folder = os.path.abspath(os.path.expanduser(folder.strip() or '.'))
        if not os.path.isdir(folder):
            raise PodcastzError(f'The folder does not exist: {folder}')
        if find(folder) or os.path.exists(os.path.join(folder, 'podcast.json')):
            raise PodcastzError('This folder is inside the folder with your podcasts; choose another one for the phone')
        copy = recordings.config()
        if copy['kind'] == 'folder' and (_inside(folder, copy['path']) or _inside(copy['path'], folder)):
            raise PodcastzError('This folder holds the copy of recordings, which is not to be shared; choose another one for the phone')
    if folder is None or not cfg['path'] or _key(folder) != _key(cfg['path']):
        cfg['files'] = {}
    cfg['path'] = folder
    _save(cfg)


def described():
    path = config()['path']
    return {'path': path, 'service': synced_service(path) if path else None, 'available': bool(path) and os.path.isdir(path)}


def is_on(p, cfg=None):
    return (cfg or config())['podcasts'].get(_key(p.dir), recordings.own(p))


def _name(p):
    return p.slug + package.SUFFIX


def _audio(p):
    d = p.path('audio')
    return [os.path.join(d, md[:-3] + '.mp3') for md in p.episodes(None) if os.path.isfile(os.path.join(d, md[:-3] + '.mp3'))]


def status(p):
    """saved: 'current', 'older', None = not there."""
    cfg = config()
    audio, saved = _audio(p), None
    file = os.path.join(cfg['path'], _name(p)) if cfg['path'] else None
    if file and os.path.isfile(file) and cfg['files'].get(_name(p), _key(p.dir)) == _key(p.dir):
        # the package is made after the audio, so anything newer than it is not inside
        newest = max((os.path.getmtime(f) for mp3 in audio for f in (mp3, mp3[:-4] + '.json') if os.path.isfile(f)), default=0)
        saved = 'current' if os.path.getmtime(file) >= newest and cfg['looks'].get(_name(p)) == look.fingerprint(p) else 'older'
    return {'dir': p.dir, 'slug': p.slug, 'title': p.cfg.get('title') or p.slug, 'own': recordings.own(p), 'on': is_on(p, cfg),
            'episodes': len(audio), 'saved': saved}


def switch(p, on):
    """Off also takes the package out of the folder, so that the link does not offer it any more."""
    cfg = config()
    cfg['podcasts'][_key(p.dir)] = on
    removed = False
    if not on and cfg['path'] and cfg['files'].get(_name(p)) == _key(p.dir):
        file = os.path.join(cfg['path'], _name(p))
        if os.path.exists(file):
            os.remove(file)
            removed = True
        del cfg['files'][_name(p)]
    _save(cfg)
    return removed


def _content(file):
    """What matters in a package: everything but the time it was made."""
    with zipfile.ZipFile(file) as z:
        about = json.loads(z.read('podcast.json'))
        about.pop('created', None)
        return about, sorted((i.filename, i.file_size, i.CRC) for i in z.infolist() if i.filename != 'podcast.json')


def save(p):
    """Save the package when it differs from the one in the folder; returns {file, bytes, changed, episodes, missing}."""
    cfg = config()
    if not cfg['path']:
        raise PodcastzError('No folder for the phone is set')
    if not os.path.isdir(cfg['path']):
        raise PodcastzError(f'The folder for the phone is not available: {cfg["path"]}')
    name, key = _name(p), _key(p.dir)
    target = os.path.join(cfg['path'], name)
    if cfg['files'].get(name, key) != key:
        raise PodcastzError(f'{name} in the folder for the phone belongs to another podcast of the same name: {cfg["files"][name]}')
    made = package.pack(p, p.path('cache', name))
    try:
        try:
            same = os.path.exists(target) and _content(target) == _content(made['file'])
        except (OSError, ValueError, KeyError, zipfile.BadZipFile):
            same = False
        if same:
            os.utime(target)
        else:
            part = target + '.part'
            try:
                shutil.copyfile(made['file'], part)
                os.replace(part, target)
            finally:
                if os.path.exists(part):
                    os.remove(part)
    finally:
        os.remove(made['file'])
    cfg['files'][name] = key
    cfg['looks'][name] = look.fingerprint(p)
    _save(cfg)
    return {**made, 'file': target, 'changed': not same}
