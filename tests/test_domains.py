import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from topikomail import domains, checks
from topikomail.__main__ import save_state, verdict


class DomainTests(unittest.TestCase):
    def test_domain_validation(self):
        self.assertEqual(domains.normalize_domain(' Example.COM. '), 'example.com')
        self.assertEqual(domains.normalize_domain('example.co.uk'), 'example.co.uk')
        for invalid in ('https://example.com', '8.8.8.8', 'a', 'foo..com', '-foo.com', 'a.com/path', '@example.com'):
            self.assertIsNone(domains.normalize_domain(invalid))

    def test_dns_parser(self):
        for kind, rdata, expected in [('MX', '10 mail.example.com.', '10 mail.example.com.'),
            ('TXT', '"v=spf1 ip4:8.8.8.8 " "-all"', 'v=spf1 ip4:8.8.8.8 -all')]:
            output = f';; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 1\nexample.com. 300 IN {kind} {rdata}\n'
            with patch.object(domains.subprocess, 'run', return_value=SimpleNamespace(stdout=output, returncode=0)):
                self.assertEqual(domains.dns_records('example.com',kind), ('NOERROR',[expected]))

    def test_dbl_controls_and_errors(self):
        controls = [('NOERROR',['127.0.1.2']), ('NXDOMAIN',[])]
        for result, status in [(('NOERROR',['127.0.1.104']),'FAIL'), (('NXDOMAIN',[]),'PASS'), (('NOERROR',['127.255.255.254']),'UNKNOWN')]:
            with patch.object(checks,'dig',side_effect=controls+[result]):
                self.assertEqual(domains.dbl_check('example.net')[0],status)
        with patch.object(checks,'dig',return_value=('NXDOMAIN',[])):
            self.assertEqual(domains.dbl_check('example.net')[0],'UNKNOWN')

    def test_registration(self):
        data = {'objectClassName':'domain','ldhName':'EXAMPLE.COM','status':['client hold'], 'events':[{'eventAction':'registration','eventDate':'2020-01-01T00:00:00Z'}]}
        with patch.object(checks,'http',return_value=json.dumps(data).encode()):
            rows = domains.domain_registration('example.com')
            self.assertEqual(rows[0][1],'PASS')
            self.assertEqual(rows[1][1],'WARN')
            self.assertIn('2020-01-01',rows[2][2])
            self.assertEqual(domains.domain_registration('other.com')[0][1],'UNKNOWN')
        with patch.object(checks,'http',side_effect=OSError):
            self.assertEqual(domains.domain_registration('example.com')[0][1],'UNKNOWN')

    def test_fresh_domain_and_ip_match(self):
        def dns(name,kind):
            answers = {('example.com','NS'):['a.ns.cloudflare.com.'],('example.com','SOA'):['a.ns.cloudflare.com. hostmaster.example.com. 1 2 3 4 5'],('example.com','A'):['1.1.1.1']}
            return 'NOERROR',answers.get((name,kind),[])
        with patch.object(domains,'dns_records',side_effect=dns), patch.object(domains,'domain_registration',return_value=[('Domain registration','PASS','Registered')]):
            rows = {n:(s,d) for n,s,d in domains.scan('example.com','8.8.8.8','clear')}
            self.assertEqual(rows['Mail A record'][0],'WARN')
            self.assertEqual(rows['Root A record'][0],'INFO')
            self.assertEqual(rows['MX records'][0],'INFO')
            self.assertEqual(rows['SPF record'][0],'INFO')
            self.assertEqual(rows['DMARC record'][0],'INFO')
            self.assertEqual(rows['DKIM'][0],'INFO')
            self.assertIn('Cloudflare',rows['DNS provider'][1])
        def configured(name,kind):
            return ('NOERROR',['8.8.8.8']) if (name,kind)==('mail.example.com','A') else dns(name,kind)
        with patch.object(domains,'dns_records',side_effect=configured), patch.object(domains,'domain_registration',return_value=[('Domain registration','PASS','Registered')]):
            self.assertEqual(verdict(domains.scan('example.com','8.8.8.8','clear'))[0],'PASS')
            self.assertEqual(verdict(domains.scan('example.com','8.8.8.8','listed'))[0],'FAIL')
            self.assertEqual(verdict(domains.scan('example.com','8.8.8.8'))[0],'UNKNOWN')

    def test_policy_errors(self):
        self.assertEqual(domains.policy_result(('SERVFAIL',[]),'v=spf1')[0],'UNKNOWN')
        self.assertEqual(domains.policy_result(('NOERROR',['v=spf1 -all','v=spf1 ~all']),'v=spf1')[0],'WARN')
        self.assertEqual(domains.policy_result(('NOERROR',['unrelated']),'v=spf1')[0],'INFO')

    @patch.object(domains.sys.stdin, 'isatty', return_value=False)
    def test_save_and_block_listed_domain(self, _isatty):
        with tempfile.TemporaryDirectory() as d:
            ip_path=Path(d)/'ip.json'
            args=SimpleNamespace(state=ip_path,ips=['example.com'],spamhaus=False,domain_manual='clear',save_domain=True)
            self.assertEqual(domains.run(args,save_state,verdict,'0.2.0'),2)
            save_state({'ip':'8.8.8.8','status':'PASS'},ip_path)
            with patch.object(domains,'scan',return_value=[('Spamhaus DBL','PASS','Clear'),('Mail A record','PASS','Matches')]):
                self.assertEqual(domains.run(args,save_state,verdict,'0.2.0'),0)
            path=domains.domain_state_path(ip_path)
            data=json.loads(path.read_text())
            self.assertEqual(data['ip'],'8.8.8.8')
            self.assertEqual(data['mail_host'],'mail.example.com')
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            self.assertEqual(domains.show_saved(path,ip_path),0)
            with patch.object(domains,'scan',return_value=[('Spamhaus DBL','FAIL','Listed')]):
                self.assertEqual(domains.run(args,save_state,verdict,'0.2.0'),1)
            self.assertEqual(json.loads(path.read_text()),data)
            self.assertEqual(json.loads(ip_path.read_text())['ip'],'8.8.8.8')
