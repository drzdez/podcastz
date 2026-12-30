"""Where a podcast is kept: a git repository (save, push, versions as tags), a synchronised folder, or this computer only.

Only the podcast's own folder (and the workspace's marker and .gitignore) is ever committed; other changes in the
repository stay as they are. Nothing is pulled, merged, rewritten or pushed by force.
"""
import os
import re
import subprocess

from . import PodcastzError
from .workspace import MARKER

GIT_TIMEOUT = 300  # a push may wait for the user to sign in
MAX_FILE = 100 * 1024 * 1024  # GitHub refuses larger files, and a commit with one cannot be pushed
SYNCED = [('OneDrive', r'onedrive( - .+)?'), ('Dropbox', r'dropbox( \(.+\))?'), ('Google Drive', r'google ?drive|my drive|můj disk'),
          ('iCloud Drive', r'iclouddrive|com~apple~clouddocs'), ('Nextcloud', r'nextcloud')]


def _clean(text):
    """No credentials from a remote address in anything shown."""
    return re.sub(r'(\w+://)[^/\s@]+@', r'\1', text)


def _run(cwd, *args):
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0', LC_ALL='C')
    if args[0] != 'check-ignore':  # it does not support literal paths and would fail
        env['GIT_LITERAL_PATHSPECS'] = '1'
    try:
        return subprocess.run(['git', '-c', 'core.quotepath=false', *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=GIT_TIMEOUT)
    except FileNotFoundError:
        raise PodcastzError('git is not installed or not on PATH')
    except subprocess.TimeoutExpired:
        raise PodcastzError(f'git {args[0]} did not finish in {GIT_TIMEOUT // 60} minutes')


def _git(cwd, *args):
    r = _run(cwd, *args)
    if r.returncode:
        text = _clean((r.stderr.strip() or r.stdout.strip()))
        raise PodcastzError(f'git {args[0]} failed: {text[-800:]}')
    return r.stdout


def synced_service(path):
    """The synchronisation service whose folder the path is in, or None."""
    path = os.path.abspath(path)
    for name in ('OneDrive', 'OneDriveConsumer', 'OneDriveCommercial'):
        root = os.environ.get(name)
        if root and os.path.normcase(path + os.sep).startswith(os.path.normcase(os.path.abspath(root) + os.sep)):
            return 'OneDrive'
    for part in re.split(r'[\\/]', path):
        for service, rx in SYNCED:
            if re.fullmatch(rx, part, re.I):
                return service
    return None


def _root(path):
    r = _run(path, 'rev-parse', '--show-toplevel')
    if r.returncode == 0:
        return os.path.abspath(r.stdout.strip())
    if 'not a git repository' in r.stderr:
        return None
    raise PodcastzError(f'git cannot read the repository: {_clean(r.stderr.strip())[-600:]}')


def _paths(p):
    """What belongs to the podcast: its folder and, in a workspace, the workspace's marker and .gitignore."""
    parent = os.path.dirname(p.dir)
    extra = [os.path.join(parent, MARKER), os.path.join(parent, '.gitignore')] if os.path.exists(os.path.join(parent, MARKER)) else []
    return [p.dir] + [f for f in extra if os.path.exists(f)]


def _changes(root, path):
    raw = _git(root, 'status', '--porcelain=v1', '-z', '--no-renames', '--untracked-files=all', '--', path)
    kinds = {'?': 'new', 'A': 'new', 'D': 'deleted'}
    return [{'path': e[3:], 'change': kinds.get(e[0].strip() or e[1], 'changed')} for e in raw.split('\0') if e]


def _prefix(p, root):
    """Versions of one podcast in a repository with more of them are tags <podcast>/v1; in its own repository v1."""
    return '' if os.path.normcase(os.path.realpath(p.dir)) == os.path.normcase(os.path.realpath(root)) else p.slug + '/'


def _remote(root, branch):
    """(remote, branch there, has an upstream) the current branch is pushed to."""
    name = _run(root, 'config', f'branch.{branch}.remote').stdout.strip()
    merge = _run(root, 'config', f'branch.{branch}.merge').stdout.strip()
    if name and name != '.' and merge:
        return name, merge, True
    names = _git(root, 'remote').split()
    name = 'origin' if 'origin' in names else names[0] if len(names) == 1 else None
    return name, f'refs/heads/{branch}', False


def status(p):
    service = synced_service(p.dir)
    root = _root(p.dir)
    if not root:
        return {'kind': 'synced' if service else 'local', 'service': service}
    branch = _run(root, 'symbolic-ref', '--short', '-q', 'HEAD').stdout.strip() or None
    commits = _run(root, 'rev-parse', '-q', '--verify', 'HEAD').returncode == 0
    remote, _, upstream = _remote(root, branch) if branch else (None, None, False)
    ahead = None
    if commits and upstream:
        r = _run(root, 'rev-list', '--count', '@{upstream}..HEAD')
        ahead = int(r.stdout) if r.returncode == 0 else None
    prefix = _prefix(p, root)
    raw = _git(root, 'for-each-ref', '--sort=-creatordate', '--format=%(refname:strip=2)%09%(creatordate:iso-strict)%09%(contents:subject)',
               f'refs/tags/{prefix}' if prefix else 'refs/tags')
    versions = [dict(zip(('name', 'date', 'message'), [f[0][len(prefix):], *f[1:]])) for f in (l.split('\t', 2) for l in raw.splitlines())]
    numbers = [int(m.group(1)) for v in versions if (m := re.match(r'v(\d+)', v['name']))]
    return {'kind': 'git', 'service': service, 'root': root, 'branch': branch, 'remote': remote,
            'remote_url': _clean(_run(root, 'remote', 'get-url', remote).stdout.strip()) if remote else None,
            'ignored': _run(root, 'check-ignore', '-q', '--', p.dir).returncode == 0,
            'files': [f for path in _paths(p) for f in _changes(root, path)],
            # commits not sent yet, of the whole branch: a push sends them all; None = the branch was never sent
            'ahead': ahead, 'to_push': bool(remote and commits and ahead != 0),
            'versions': versions, 'next_version': f'v{max(numbers, default=0) + 1}'}


def _commit(p, st, message):
    if not st['files']:
        return None
    big = [f['path'] for f in st['files'] if f['change'] != 'deleted' and os.path.getsize(os.path.join(st['root'], f['path'])) > MAX_FILE]
    if big:
        raise PodcastzError(f'Too large for a git host (over 100 MB): {", ".join(big)}. Move it out of the podcast folder or add it to .gitignore.')
    paths = [path for path in _paths(p) if _changes(st['root'], path)]
    _git(st['root'], 'add', '-A', '--', *paths)
    _git(st['root'], 'commit', '-q', '-m', message, '--', *paths)  # only these paths, whatever else is staged
    return _git(st['root'], 'rev-parse', '--short', 'HEAD').strip()


def _ready(p):
    st = status(p)
    if st['kind'] != 'git':
        raise PodcastzError(f'{p.dir} is not in a git repository')
    if not st['branch']:
        raise PodcastzError('The repository is not on a branch (detached HEAD); switch to a branch first')
    if st['ignored']:
        raise PodcastzError('The podcast folder is ignored by git (.gitignore), so it cannot be saved there')
    return st


def _push(st, *refs):
    remote, target, upstream = _remote(st['root'], st['branch'])
    r = _run(st['root'], 'push', '--atomic', *([] if upstream else ['--set-upstream']), remote, f'refs/heads/{st["branch"]}:{target}', *refs)
    if r.returncode:
        text = _clean(r.stderr.strip())
        if 'fetch first' in text or 'non-fast-forward' in text:
            raise PodcastzError('Saved on this computer, but not sent: the remote repository has newer changes. '
                                'Get them first (git pull), then push again.')
        raise PodcastzError(f'Saved on this computer, but not sent: {text[-800:]}')


def push(p, message=None):
    """Commit the podcast's changes and push the branch (without a remote: only commit)."""
    st = _ready(p)
    commit = _commit(p, st, message or f'{p.cfg.get("title") or p.slug}: update')
    pushed = bool(st['remote'] and (commit or st['to_push']))
    if pushed:
        _push(st)
    return {'commit': commit, 'files': len(st['files']), 'pushed': pushed, 'remote': st['remote']}


def version(p, name=None, message=None):
    """Save the podcast as a named version: commit its changes, tag them, push both."""
    st = _ready(p)
    name = name or st['next_version']
    tag = _prefix(p, st['root']) + name
    if _run(st['root'], 'check-ref-format', f'refs/tags/{tag}').returncode or name.startswith('-'):
        raise PodcastzError(f'"{name}" cannot be a version name; use for example v2 or v2-final')
    if any(v['name'] == name for v in st['versions']):
        raise PodcastzError(f'Version {name} exists already')
    text = message or f'{p.cfg.get("title") or p.slug} {name}'
    commit = _commit(p, st, text)
    _git(st['root'], 'tag', '-a', tag, '-m', text)
    if st['remote']:
        try:
            _push(st, f'refs/tags/{tag}')
        except PodcastzError:
            _run(st['root'], 'tag', '-d', tag)  # the one just made here, so that saving the version can be repeated
            raise
    return {'version': name, 'tag': tag, 'commit': commit, 'files': len(st['files']), 'pushed': bool(st['remote']), 'remote': st['remote']}


# ---------- the folder with all podcasts ----------

def place_status(path):
    """Whether a folder (it may not exist yet) is in git, in a synchronised folder, or only on this computer."""
    path = d = os.path.abspath(os.path.expanduser(path))
    while not os.path.isdir(d):
        if os.path.dirname(d) == d:
            raise PodcastzError(f'The folder is not available: {path}')
        d = os.path.dirname(d)
    root, service = _root(d), synced_service(path)
    st = {'path': path, 'kind': 'git' if root else 'synced' if service else 'local', 'service': service}
    if root:
        branch = _run(root, 'symbolic-ref', '--short', '-q', 'HEAD').stdout.strip() or None
        remote = _remote(root, branch)[0] if branch else None
        st.update(root=root, branch=branch, remote=remote,
                  remote_url=_clean(_run(root, 'remote', 'get-url', remote).stdout.strip()) if remote else None)
    return st


def connect(path, remote=None):
    """Make the folder a git repository (when it is not in one) and set its remote (when it has none)."""
    remote = (remote or '').strip()
    if remote:
        if not re.match(r'(https://|ssh://|[\w.-]+@[\w.-]+:)\S+$', remote):
            raise PodcastzError('Write the address of the repository, for example https://github.com/name/podcasts.git')
        if re.match(r'https://[^/]*@', remote):
            raise PodcastzError('Leave the name and password out of the address; git asks for them itself')
    st = place_status(path)
    if not os.path.isdir(st['path']):
        raise PodcastzError(f'The folder does not exist: {st["path"]}')
    if st['kind'] != 'git':
        _git(st['path'], 'init', '-q')
        if not _run(st['path'], 'config', 'init.defaultBranch').stdout.strip():
            _git(st['path'], 'symbolic-ref', 'HEAD', 'refs/heads/main')
    elif remote and st['remote']:
        raise PodcastzError(f'The repository has a remote already: {st["remote_url"]}')
    if remote:
        _git(st.get('root') or st['path'], 'remote', 'add', 'origin', remote)
    return place_status(path)
