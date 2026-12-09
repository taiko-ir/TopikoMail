import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import subprocess
from topikomail import updater


class UpdateTests(unittest.TestCase):
    def test_numeric_version_order(self):
        rows = '\n'.join('a'*40 + '\trefs/tags/' + t for t in ('v0.1.9','v0.1.10','v0.1.2','v9.0.0-beta'))
        self.assertEqual(updater.newest_tag(rows,'0.1.2'), ('v0.1.10','a'*40))
        self.assertIsNone(updater.newest_tag(rows,'0.1.10'))

    def test_invalid_ref(self):
        self.assertIsNone(updater.newest_tag('bad refs/tags/v2.0.0','0.1.2'))

    def test_actual_git_update_and_rollback(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            remote = base/'remote'; clone = base/'clone'; remote.mkdir()
            def run(cwd,*args):
                return subprocess.check_output(['git',*args],cwd=cwd,stderr=subprocess.DEVNULL,text=True).strip()
            run(remote,'init','-b','main'); run(remote,'config','user.name','Test'); run(remote,'config','user.email','test@example.invalid')
            (remote/'topikomail').mkdir()
            ver = remote/'topikomail'/'__init__.py'; ver.write_text("__version__ = '0.1.2'\n")
            run(remote,'add','.'); run(remote,'commit','-m','Initial'); run(remote,'tag','-a','v0.1.2','-m','Initial')
            run(base,'clone',str(remote),str(clone)); run(clone,'checkout','--detach','v0.1.2')
            ver.write_text("__version__ = '0.1.3'\n"); run(remote,'commit','-am','Update'); run(remote,'tag','-a','v0.1.3','-m','Update')
            old = run(clone,'rev-parse','HEAD')
            with patch.object(updater,'ROOT',clone), patch.object(updater,'__version__','0.1.2'), patch.object(updater,'repository',return_value=True), patch.object(updater,'confirm',return_value=False):
                self.assertEqual(updater.apply_update(),0)
                self.assertEqual(run(clone,'rev-parse','HEAD'),old)
            with patch.object(updater,'ROOT',clone), patch.object(updater,'__version__','0.1.2'), patch.object(updater,'repository',return_value=True), patch.object(updater,'confirm',return_value=True):
                (clone/'local.txt').write_text('local')
                with self.assertRaises(updater.UpdateError): updater.apply_update()
                (clone/'local.txt').unlink()
                self.assertEqual(updater.apply_update(),0)
                self.assertEqual(run(clone,'rev-parse','HEAD'),run(remote,'rev-parse','HEAD'))
                self.assertEqual(run(clone,'rev-parse',updater.ROLLBACK),old)
                with patch.object(updater,'__version__','0.1.3'):
                    self.assertEqual(updater.rollback(),0)
                self.assertEqual(run(clone,'rev-parse','HEAD'),old)

if __name__ == '__main__': unittest.main()
