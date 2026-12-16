import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from topikomail import lifecycle


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.state = self.base / 'topikomail' / 'ip.json'
        self.state.parent.mkdir()
        self.domain = self.state.with_name('domain.json')
        self.state.write_text('{}')
        self.domain.write_text('{}')
        self.other = self.state.with_name('unrelated.txt')
        self.other.write_text('keep')
        output = contextlib.redirect_stdout(io.StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)

    def test_reset_cancel(self):
        with patch.object(lifecycle, 'confirm', return_value=False):
            self.assertEqual(lifecycle.reset(self.state), 0)
        self.assertTrue(self.state.exists() and self.domain.exists())

    def test_reset_clears_only_known_state(self):
        with patch.object(lifecycle, 'confirm', return_value=True):
            self.assertEqual(lifecycle.reset(self.state), 0)
            self.assertEqual(lifecycle.reset(self.state), 0)
        self.assertFalse(self.state.exists() or self.domain.exists())
        self.assertEqual(self.other.read_text(), 'keep')

    def test_reset_rejects_symlink_before_deletion(self):
        self.domain.unlink()
        self.domain.symlink_to(self.other)
        self.assertEqual(lifecycle.command('reset', self.state), 2)
        self.assertTrue(self.state.exists())
        self.assertEqual(self.other.read_text(), 'keep')

    def test_reset_requires_interactive_consent(self):
        with patch.object(lifecycle.sys.stdin, 'isatty', return_value=False):
            self.assertEqual(lifecycle.command('reset', self.state), 2)
        self.assertTrue(self.state.exists() and self.domain.exists())

    def test_uninstall_modes(self):
        for choice, confirmation, removed, deleted in [('0', True, False, False), ('2', False, False, False), ('1', True, True, False), ('2', True, True, True)]:
            with self.subTest(choice=choice, confirmation=confirmation):
                root = self.base / ('checkout-' + choice + str(confirmation))
                root.mkdir()
                launcher = root.with_suffix('.launcher')
                launcher.write_text('managed')
                completion = root.with_suffix('.completion')
                completion.write_text('managed')
                with patch.object(lifecycle, 'ROOT', root), patch.object(lifecycle, 'validate_installation', return_value=[launcher, completion]), patch.object(lifecycle.sys.stdin, 'isatty', return_value=True), patch.object(lifecycle.ui, 'choose', return_value=choice), patch.object(lifecycle, 'confirm', return_value=confirmation), patch.object(lifecycle.os, 'chdir'):
                    self.assertEqual(lifecycle.uninstall(self.state), 0)
                self.assertEqual(root.exists(), not removed)
                self.assertEqual(launcher.exists(), not removed)
                self.assertEqual(completion.exists(), not removed)
                self.assertEqual(self.state.exists(), not deleted)
                self.assertEqual(self.domain.exists(), not deleted)
                self.assertTrue(self.other.exists())

    def test_uninstall_refuses_nonstandard_path(self):
        with patch.object(lifecycle.os, 'geteuid', return_value=0):
            with self.assertRaises(lifecycle.LifecycleError):
                lifecycle.validate_installation(self.base)

    def test_uninstall_refuses_unmanaged_file(self):
        path = self.base / 'launcher'
        path.write_text('not managed')
        with patch.object(lifecycle, 'LAUNCHER', path), patch.object(lifecycle, 'COMPLETION', self.base / 'missing'):
            with self.assertRaises(lifecycle.LifecycleError):
                lifecycle.managed_files(self.base)
        self.assertTrue(path.exists())
