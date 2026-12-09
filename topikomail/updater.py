"""Opt-in Git tag updates for clean, versioned GitHub checkouts."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from . import __version__, ui

ROOT = Path(__file__).resolve().parent.parent
TAG = re.compile(r'^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$')
OID = re.compile(r'^[0-9a-f]{40,64}$')
GITHUB = re.compile(r'^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/?$')
ROLLBACK = 'refs/topikomail/rollback'
CANDIDATE = 'refs/topikomail/candidate'


class UpdateError(Exception):
    pass


def version_key(tag):
    match = TAG.fullmatch(tag)
    return tuple(map(int, match.groups())) if match else None


def newest_tag(output, current):
    current_key = version_key('v' + current)
    if current_key is None:
        raise UpdateError('Unsupported local version format.')
    found = []
    for line in output.splitlines():
        parts = line.split()
        if len(parts) != 2 or not OID.fullmatch(parts[0]) or not parts[1].startswith('refs/tags/'):
            continue
        tag = parts[1][len('refs/tags/'):]
        key = version_key(tag)
        if key is not None and key > current_key:
            found.append((key, tag, parts[0]))
    return max(found)[1:] if found else None


def git(*args, timeout=12, optional=False):
    env = os.environ.copy()
    env.update(GIT_TERMINAL_PROMPT='0', GCM_INTERACTIVE='never')
    env.setdefault('GIT_SSH_COMMAND', 'ssh -o BatchMode=yes -o ConnectTimeout=5')
    try:
        proc = subprocess.run(['git', *args], cwd=ROOT, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UpdateError('Git unavailable or timed out: ' + str(exc)) from exc
    if proc.returncode:
        if optional:
            return None
        # Do not expose credentials or URLs from Git diagnostics.
        raise UpdateError('Git command failed: ' + args[0] + '. Check repository access and connectivity.')
    return proc.stdout.strip()


def repository(require_remote=True):
    if not shutil.which('git'):
        raise UpdateError('Git is not installed. Run the updater to install the dependency.')
    top = git('rev-parse', '--show-toplevel', optional=True)
    if not top or Path(top).resolve() != ROOT.resolve():
        raise UpdateError('Automatic updates require a Git checkout of TopikoMail.')
    if require_remote:
        remote = git('remote', 'get-url', 'origin', optional=True)
        if not remote or not GITHUB.fullmatch(remote):
            raise UpdateError('Configure origin as a trusted GitHub repository (HTTPS or SSH).')
    return True


def available():
    repository()
    return newest_tag(git('ls-remote', '--tags', '--refs', 'origin'), __version__)


def notify():
    try:
        target = available()
        if target:
            ui.result('Software update', 'INFO', target[0] + ' available (current v' + __version__ + ')')
            ui.guide('Review and install the new version after confirmation.', './topikomail.sh update')
            return target
        else:
            ui.result('Software update', 'PASS', 'No newer version tag found')
    except UpdateError as exc:
        ui.result('Software update', 'UNKNOWN', str(exc))


def clean_head():
    if git('status', '--porcelain', '--untracked-files=normal'):
        raise UpdateError('Local changes or untracked files exist. Commit or move them before updating.')
    head = git('rev-parse', 'HEAD')
    tag_commit = git('rev-parse', '--verify', 'refs/tags/v' + __version__ + '^{commit}', optional=True)
    if head != tag_commit:
        raise UpdateError('The current checkout is not the tagged local version. Use a release checkout, not a development branch.')
    return head


def confirm(prompt):
    if not sys.stdin.isatty():
        raise UpdateError('Interactive confirmation is required.')
    return input('  ' + prompt + ' [y/N]: ').strip().lower() in ('y', 'yes')


def set_rollback(old):
    if old:
        git('update-ref', ROLLBACK, old)
    else:
        git('update-ref', '-d', ROLLBACK)


def apply_update(target=None, startup=False):
    target = target or available()
    if not target:
        ui.result('Software update', 'PASS', 'No newer version tag found')
        return 0
    head = clean_head()
    tag, advertised = target
    ui.info('Current version: v' + __version__ + ' | Available: ' + tag)
    ui.guide('This downloads code from your GitHub origin and switches to the versioned checkout. Saved IP state is not modified. Development branches are not advanced.')
    if not confirm('Download and install ' + tag + '?'):
        ui.info('Update cancelled. No code downloaded or changed.')
        return 0
    # Fetch into a private reference first; do not overwrite existing release tags.
    try:
        git('fetch', '--no-tags', 'origin', '+refs/tags/' + tag + ':' + CANDIDATE, timeout=120)
        if git('rev-parse', CANDIDATE) != advertised:
            raise UpdateError('Remote tag changed after discovery. Retry the update.')
        commit = git('rev-parse', CANDIDATE + '^{commit}')
        declared = git('show', commit + ':topikomail/__init__.py')
        if not re.fullmatch(r"__version__\s*=\s*['\"]" + re.escape(tag[1:]) + r"['\"]\s*", declared):
            raise UpdateError('Downloaded version does not match the advertised tag.')
        if git('merge-base', '--is-ancestor', head, commit, optional=True) is None:
            raise UpdateError('New version is not a descendant of the current release.')
        if clean_head() != head:
            raise UpdateError('Local checkout changed during update.')
        existing = git('rev-parse', '--verify', 'refs/tags/' + tag, optional=True)
        if existing and existing != advertised:
            raise UpdateError('Local tag differs from the remote tag. No tag overwritten.')
        if not existing:
            git('update-ref', 'refs/tags/' + tag, advertised, '0' * len(advertised))
        previous = git('rev-parse', '--verify', ROLLBACK, optional=True)
        set_rollback(head)
        try:
            git('checkout', '--no-overwrite-ignore', '--detach', commit, timeout=60)
        except UpdateError:
            set_rollback(previous)
            raise
    finally:
        git('update-ref', '-d', CANDIDATE, optional=True)
    ui.result('Update installed', 'PASS', tag)
    ui.guide('Restart TopikoMail to load the new version.', './topikomail.sh --version')
    ui.info('Use ./topikomail.sh rollback to restore the previous release.')
    return 10 if startup else 0


def rollback():
    repository(require_remote=False)
    head = clean_head()
    previous = git('rev-parse', '--verify', ROLLBACK + '^{commit}', optional=True)
    if not previous or previous == head:
        ui.info('No previous release is available for automatic rollback.')
        return 1
    version = git('show', previous + ':topikomail/__init__.py')
    ui.guide('Restore the previous release code from local Git history. Saved IP state is not rolled back. Previous version: ' + version)
    if not confirm('Restore previous release?'):
        ui.info('Rollback cancelled.')
        return 0
    if clean_head() != head:
        raise UpdateError('Local checkout changed during rollback.')
    git('checkout', '--no-overwrite-ignore', '--detach', previous, timeout=60)
    set_rollback(None)
    ui.result('Rollback', 'PASS', 'Previous release restored. Restart TopikoMail.')
    return 0


def startup():
    target = notify()
    if target:
        try:
            return apply_update(target, startup=True) == 10
        except UpdateError as exc:
            ui.result('Software update', 'WARN', str(exc))
    return False


def command(name):
    try:
        if name == 'updates':
            notify()
            return 0
        return apply_update() if name == 'update' else rollback()
    except UpdateError as exc:
        ui.result('Software update', 'FAIL', str(exc))
        return 1
