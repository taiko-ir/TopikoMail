"""Reset saved setup and remove a managed installation, with explicit consent."""
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

from . import domains, ui

INSTALL_ROOT = Path('/opt/topikomail')
LAUNCHER = Path('/usr/local/bin/topiko-mail')
COMPLETION = Path('/etc/bash_completion.d/topiko-mail')
MARKER = '# Managed by TopikoMail CLI installer'
ROOT = Path(__file__).resolve().parent.parent


class LifecycleError(Exception):
    pass


def state_paths(ip_path):
    return (ip_path.absolute(), domains.domain_state_path(ip_path).absolute())


def validate_state(paths):
    for path in paths:
        if path.resolve() != path:
            raise LifecycleError('Refusing a symlinked state path: ' + str(path))
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
            raise LifecycleError('Refusing an unmanaged state file: ' + str(path))


def remove_state(paths):
    validate_state(paths)
    for path in paths:
        path.unlink(missing_ok=True)
    # Only remove the empty dedicated directory, never other user data.
    parent = paths[0].parent
    if parent.name == 'topikomail':
        try:
            parent.rmdir()
        except OSError:
            pass


def confirm(prompt):
    if not sys.stdin.isatty():
        raise LifecycleError('Interactive confirmation is required.')
    return input('  ' + prompt + ' [y/N]: ').strip().lower() in ('y', 'yes')


def reset(ip_path):
    paths = state_paths(ip_path)
    validate_state(paths)
    ui.heading('RESET / SAVED SETUP DATA')
    ui.guide('Delete the saved IP, domain and their verification results. Program files and rollback history will be kept.', details=tuple(str(p) for p in paths))
    ui.info('External DNS, firewall and system packages will not be changed.')
    if not confirm('Clear saved setup data?'):
        ui.info('Reset cancelled. No changes made.')
        return 0
    remove_state(paths)
    ui.result('Reset', 'PASS', 'Saved setup cleared.')
    ui.guide('Start again from Step 1.', 'topiko-mail check')
    return 0


def managed_files(root):
    targets = []
    for path, binding in ((LAUNCHER, 'repo='), (COMPLETION, '_topiko_mail_checkout=')):
        if path.is_symlink():
            raise LifecycleError('Refusing to remove a symlink: ' + str(path))
        if not path.exists():
            continue
        info = path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            raise LifecycleError('Refusing an unmanaged file: ' + str(path))
        lines = path.read_text().splitlines()
        if MARKER not in lines or binding + str(root) not in lines:
            raise LifecycleError('File does not belong to this installation: ' + str(path))
        targets.append(path)
    return targets


def local_git(root, *args):
    result = subprocess.run(['git', *args], cwd=root, stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=15, check=True)
    return result.stdout.strip()


def validate_installation(root):
    if os.geteuid() != 0:
        raise LifecycleError('Run uninstall as root.')
    if root != INSTALL_ROOT or root.resolve() != root or root.is_symlink():
        raise LifecycleError('Full uninstall is supported only from the managed /opt/topikomail checkout.')
    for directory in (root, root.parent):
        info = directory.stat()
        if info.st_uid != 0 or info.st_mode & 0o022 or not stat.S_ISDIR(info.st_mode):
            raise LifecycleError('Unsafe installation path: ' + str(directory))
    if not (root / '.git').is_dir() or (root / '.git').is_symlink():
        raise LifecycleError('Expected a local Git checkout, not a ZIP or linked worktree.')
    if local_git(root, 'rev-parse', '--show-toplevel') != str(root):
        raise LifecycleError('Unexpected Git checkout root.')
    if local_git(root, 'status', '--porcelain', '--untracked-files=all'):
        raise LifecycleError('Local changes or untracked files exist. Move or back them up before uninstalling.')
    ignored = local_git(root, 'ls-files', '--others', '--ignored', '--exclude-standard')
    for name in ignored.splitlines():
        p = Path(name)
        if '__pycache__' not in p.parts or p.suffix != '.pyc':
            raise LifecycleError('Unexpected ignored file in checkout; move it before uninstalling: ' + name)
    for directory, subdirs, files in os.walk(root, followlinks=False):
        for name in subdirs + files:
            path = Path(directory) / name
            if not path.is_symlink() and os.path.ismount(path):
                raise LifecycleError('Mounted path in checkout: ' + str(path))
    return managed_files(root)


def uninstall(ip_path):
    if not sys.stdin.isatty():
        raise LifecycleError('Interactive confirmation is required.')
    root = ROOT
    targets = validate_installation(root)
    paths = state_paths(ip_path)
    # Settings must not live inside the directory that will be removed.
    if any(root in p.resolve().parents for p in paths):
        raise LifecycleError('State is inside the installation. Move it outside the checkout first.')
    ui.heading('UNINSTALL / PROGRAM REMOVAL')
    ui.guide('Remove the installed checkout and its local rollback history, plus managed CLI files.',
             details=tuple(str(p) for p in [root, *targets]))
    ui.info('System packages, other services, external DNS and unrelated data are kept.')
    ui.heading('SAVED SETTINGS')
    for path in paths:
        ui.info(str(path))
    choice = ui.choose('Select removal mode', {
        '1': 'Uninstall and keep saved settings',
        '2': 'Uninstall and delete saved settings',
        '0': 'Cancel without changes',
    }, default='0')
    if choice == '0':
        ui.info('Uninstall cancelled. No changes made.')
        return 0
    if choice == '2':
        validate_state(paths)
    if not confirm('Confirm uninstall and ' + ('delete settings?' if choice == '2' else 'keep settings?')):
        ui.info('Uninstall cancelled. No changes made.')
        return 0
    # Validate again after interactive input; do not remove files from another installation.
    if validate_installation(root) != targets:
        raise LifecycleError('Installation changed during confirmation. Retry.')
    if choice == '2':
        validate_state(paths)
    os.chdir('/')
    # Do not follow symlinks in the checkout; rmtree uses fd-safe traversal on Linux.
    shutil.rmtree(root)
    for path in targets:
        path.unlink()
    if choice == '2':
        remove_state(paths)
    ui.result('Uninstall', 'PASS', 'Program removed. Settings ' + ('deleted.' if choice == '2' else 'kept.'))
    ui.info('Run cd ~ before continuing if your shell was inside the removed directory.')
    ui.info('Open a new Bash session to clear previously loaded completion functions.')
    ui.info('Run hash -r in your current Bash shell to clear cached command paths.')
    return 0


def command(name, ip_path):
    try:
        return reset(ip_path) if name == 'reset' else uninstall(ip_path)
    except (LifecycleError, OSError, subprocess.SubprocessError, ValueError) as exc:
        ui.result(name.capitalize(), 'FAIL', str(exc))
        ui.info('Removal may be incomplete if a filesystem operation failed. Review the paths before retrying.')
        return 2
