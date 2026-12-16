import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from topikomail import checks, reputation, ui
from topikomail import __main__ as cli


class ReputationTests(unittest.TestCase):
    def test_dronebl_control_is_not_a_candidate_listing(self):
        for response, expected in [(('NOERROR',['127.0.0.6']),'FAIL'),
                                   (('NOERROR',['127.0.0.1']),'UNKNOWN'),
                                   (('NXDOMAIN',[]),'PASS'),
                                   (('NOERROR',['127.255.255.254']),'UNKNOWN')]:
            with patch.object(checks,'dnsbl_query',side_effect=[('NOERROR',['127.0.0.1']),('NXDOMAIN',[]),response]):
                self.assertEqual(checks.dnsbl_check('8.8.8.8','dnsbl.dronebl.org',reputation.DRONE_CODES, positive_codes={'127.0.0.1'})[0],expected)

    def test_broad_network_listings_are_warnings(self):
        with patch.object(checks,'dnsbl_check',return_value=('FAIL','Listed: 127.0.0.2')):
            rows = {name:status for name,status,_ in reputation.automatic('8.8.8.8')}
        self.assertEqual(rows,{'DroneBL':'FAIL','UCEPROTECT Level 1':'FAIL','UCEPROTECT Level 2':'WARN','UCEPROTECT Level 3':'WARN'})

    def test_pending_supplemental_not_pass_or_core_failure(self):
        rows = reputation.manual_rows({})
        self.assertTrue(all(status == 'UNKNOWN' for _,status,_ in rows))
        self.assertEqual(cli.verdict(rows)[0],'WARN')
        self.assertEqual(cli.verdict(rows+[('Spamhaus ZEN','UNKNOWN','')])[0],'UNKNOWN')

    def test_manual_policy_and_provenance(self):
        rows = reputation.manual_rows({'Barracuda BRBL':'issue','SpamRATS':'clear','Cisco Talos':'issue','MXToolbox':'issue'})
        statuses = {name:status for name,status,_ in rows}
        self.assertEqual(statuses['Barracuda BRBL'],'FAIL')
        self.assertEqual(statuses['SpamRATS'],'PASS')
        self.assertEqual(statuses['Cisco Talos'],'WARN')
        self.assertEqual(statuses['MXToolbox'],'WARN')
        self.assertIn('User-reported',rows[1][2])
        self.assertEqual(cli.verdict(rows)[0],'FAIL')

    def test_manual_individual_review_and_correction(self):
        with patch('builtins.input',side_effect=['1','2','1','1','4','3','8']), contextlib.redirect_stdout(io.StringIO()):
            answers = reputation.review('8.8.8.8',{})
        self.assertEqual(answers,{'Barracuda BRBL':'clear','Cisco Talos':None})
        with patch('builtins.input',return_value='0'), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(KeyboardInterrupt):
                reputation.review('8.8.8.8',answers)

    def test_automatic_results_before_manual_and_persisted(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'ip.json'
            rows=[('PSBL','PASS','Clear'),('Spamhaus ZEN','UNKNOWN','Pending')]
            with patch.object(cli.sys,'argv',['topikomail','check','8.8.8.8','--inbound','--state',str(path)]), patch.object(cli.sys.stdin,'isatty',return_value=True), patch.object(cli.sys.stdout,'isatty',return_value=False), patch.object(cli.shutil,'which',return_value='/usr/bin/tool'), patch.object(cli.checks,'local_ips',return_value={'8.8.8.8'}), patch.object(cli,'scan',return_value=rows), patch.object(ui,'manual_spamhaus',return_value='clear'), patch('builtins.input',side_effect=['1','1','8','2','1']), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli.main(),1)
            display=out.getvalue()
            self.assertLess(display.index('AUTOMATIC CHECKS'),display.index('MANUAL VERIFICATION / LOOKUP WEBSITES'))
            data=json.loads(path.read_text())
            self.assertEqual(data['status'],'WARN')
            self.assertIn(['Barracuda BRBL','PASS','User-reported no listing or adverse finding; not independently verified'],data['checks'])

    def test_noninteractive_has_no_manual_input(self):
        rows=[('PSBL','PASS','Clear'),('Spamhaus ZEN','UNKNOWN','Pending')]
        with patch.object(cli.sys,'argv',['topikomail','check','8.8.8.8','--inbound']), patch.object(cli.sys.stdin,'isatty',return_value=False), patch.object(cli.shutil,'which',return_value='/usr/bin/tool'), patch.object(cli.checks,'local_ips',return_value={'8.8.8.8'}), patch.object(cli,'scan',return_value=rows), patch('builtins.input',side_effect=AssertionError('unexpected prompt')), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(),1)
