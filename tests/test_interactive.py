import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from topikomail import domains, ui
from topikomail import __main__ as cli


class InteractiveTests(unittest.TestCase):
    def test_explicit_manual_choices_and_invalid_input(self):
        with patch('builtins.input', side_effect=['l', 'wrong', '1']), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ui.manual_spamhaus('domain', 'example.com'), 'clear')
            self.assertIn('NOT LISTED / No issues found', out.getvalue())
            self.assertIn('Invalid selection', out.getvalue())
        for answer, expected in [('2', 'listed'), ('', None), ('3', None)]:
            with patch('builtins.input', return_value=answer), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(ui.manual_spamhaus('ip', '8.8.8.8'), expected)

    def test_domain_recheck_keeps_manual_result(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'ip.json'
            cli.save_state({'ip':'8.8.8.8','status':'PASS'}, path)
            args = SimpleNamespace(state=path, ips=['example.com'], spamhaus=False, domain_manual=None, save_domain=False)
            first = [('Spamhaus DBL','PASS','Manual'),('Mail A record','WARN','Missing')]
            second = [('Spamhaus DBL','PASS','Manual'),('Mail A record','PASS','Matches')]
            with patch.object(domains.sys.stdin,'isatty',return_value=True), patch.object(ui,'manual_spamhaus',return_value='clear') as manual, patch.object(domains,'scan',side_effect=[first,second]) as scan, patch('builtins.input',side_effect=['','y']), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(domains.run(args,cli.save_state,cli.verdict,'0.2.1'),0)
                self.assertEqual(manual.call_count,1)
                self.assertEqual(scan.call_count,2)
                self.assertEqual(scan.call_args.args[2],'clear')
            self.assertEqual(json.loads(domains.domain_state_path(path).read_text())['status'],'PASS')

    def test_domain_defer_cancel_and_correct_listing(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'ip.json'
            cli.save_state({'ip':'8.8.8.8','status':'PASS'}, path)
            args = SimpleNamespace(state=path,ips=['example.com'],spamhaus=False,domain_manual='clear',save_domain=False)
            warning = [('Mail A record','WARN','Missing')]
            for answers, code in [(['0'],130),(['2','y'],1)]:
                with patch.object(domains.sys.stdin,'isatty',return_value=True), patch.object(domains,'scan',return_value=warning), patch('builtins.input',side_effect=answers), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(domains.run(args,cli.save_state,cli.verdict,'0.2.1'),code)
                if code == 130:
                    self.assertFalse(domains.domain_state_path(path).exists())
            self.assertEqual(json.loads(domains.domain_state_path(path).read_text())['status'],'WARN')
            args.domain_manual='listed'
            with patch.object(domains.sys.stdin,'isatty',return_value=True), patch.object(domains,'scan',side_effect=[[('Spamhaus DBL','FAIL','Listed')],[('Spamhaus DBL','PASS','Clear')]]), patch.object(ui,'manual_spamhaus',return_value='clear'), patch('builtins.input',side_effect=['3','y']), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(domains.run(args,cli.save_state,cli.verdict,'0.2.1'),0)

    def test_ip_retry_and_save(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'ip.json'
            first=[('Spamhaus ZEN','PASS','Manual'),('Inbound TCP 25','UNKNOWN','Timeout')]
            second=[('Spamhaus ZEN','PASS','Manual'),('Inbound TCP 25','PASS','Reached')]
            with patch.object(cli.reputation,'review',return_value={}), patch.object(cli.reputation,'manual_rows',return_value=[]), patch.object(cli.sys,'argv',['topikomail','check','8.8.8.8','--inbound','--state',str(path)]), patch.object(cli.sys.stdin,'isatty',return_value=True), patch.object(cli.sys.stdout,'isatty',return_value=False), patch.object(cli.shutil,'which',return_value='/usr/bin/tool'), patch.object(cli.checks,'local_ips',return_value=['8.8.8.8']), patch.object(ui,'manual_spamhaus',return_value='clear') as manual, patch.object(cli,'scan',side_effect=[first,second]), patch('builtins.input',side_effect=['1','1']), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(),0)
                self.assertEqual(manual.call_count,1)
            self.assertEqual(json.loads(path.read_text())['status'],'PASS')

    def test_ip_manual_listing_cannot_be_saved(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'ip.json'
            with patch.object(cli.reputation,'review',return_value={}), patch.object(cli.reputation,'manual_rows',return_value=[]), patch.object(cli.sys,'argv',['topikomail','check','8.8.8.8','--inbound','--state',str(path)]), patch.object(cli.sys.stdin,'isatty',return_value=True), patch.object(cli.sys.stdout,'isatty',return_value=False), patch.object(cli.shutil,'which',return_value='/usr/bin/tool'), patch.object(cli.checks,'local_ips',return_value=['8.8.8.8']), patch.object(ui,'manual_spamhaus',return_value='listed'), patch.object(cli,'scan',return_value=[('Spamhaus ZEN','UNKNOWN','Pending')]), patch('builtins.input',side_effect=['2','1']), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(),2)
            self.assertFalse(path.exists())

    def test_bash_completion(self):
        root=Path(__file__).resolve().parents[1]
        for words,cword,expected in [('topiko-mail dom',1,{'domain','domain-status'}), ('topiko-mail vers',1,{'version'}), ('topiko-mail ""',1,{'domain','status','version','update','rollback'}), ('topiko-mail domain --domain-m',2,{'--domain-manual'})]:
            output=subprocess.check_output(['bash','-c',f'source cli/completion.bash; COMP_WORDS=({words}); COMP_CWORD={cword}; _topiko_mail_complete_impl; printf "%s\\n" "${{COMPREPLY[@]}}"'],cwd=root,text=True)
            self.assertTrue(expected.issubset(set(output.splitlines())))
