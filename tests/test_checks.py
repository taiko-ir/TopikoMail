import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from topikomail import checks
from topikomail.__main__ import verdict, save_state
import json

class Tests(unittest.TestCase):
    def test_public_ipv4(self):
        self.assertEqual(checks.public_ipv4('8.8.8.8'),'8.8.8.8')
        for ip in ['127.0.0.1','10.1.1.1','100.64.1.1','192.0.2.1','224.1.1.1','240.0.0.1','::1','bad']:
            self.assertIsNone(checks.public_ipv4(ip))
    def test_classification(self):
        c={'127.0.0.2'}
        for response,expected in [(('NOERROR',['127.0.0.2']),'LISTED'),(('NXDOMAIN',[]),'CLEAR'),(('SERVFAIL',[]),'UNKNOWN'),(('NOERROR',[]),'UNKNOWN'),(('NOERROR',['127.255.255.254']),'UNKNOWN')]:
            self.assertEqual(checks.classify_dnsbl(response,c),expected)
    def test_controls(self):
        with patch.object(checks,'dnsbl_query',return_value=('NXDOMAIN',[])):
            self.assertEqual(checks.dnsbl_check('8.8.8.8','example.com',{'127.0.0.2'})[0],'UNKNOWN')
        with patch.object(checks,'dnsbl_query',side_effect=[('NOERROR',['127.0.0.2']),('NXDOMAIN',[]),('NXDOMAIN',[])]):
            self.assertEqual(checks.dnsbl_check('8.8.8.8','example.com',{'127.0.0.2'})[0],'PASS')
    def test_ptr(self):
        with patch.object(checks,'dig',side_effect=[('NOERROR',['mail.example.com']),('NOERROR',['8.8.8.8'])]):
            self.assertEqual(checks.ptr_check('8.8.8.8')[1][0],'PASS')
    def test_verdict(self):
        self.assertEqual(verdict([('a','PASS',''),('b','UNKNOWN','')])[0],'UNKNOWN')
        self.assertEqual(verdict([('a','UNKNOWN',''),('b','FAIL','')])[0],'FAIL')
    def test_ptr_warning_nonblocking(self):
        with patch.object(checks,'dig',return_value=('NXDOMAIN',[])):
            ptr, forward = checks.ptr_check('8.8.8.8')
        self.assertEqual(ptr[0],'WARN')
        self.assertEqual(verdict([('PTR',*ptr),('Forward-confirmed PTR',*forward)])[0],'WARN')
    def test_save(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'state'/'ip.json'; save_state({'ip':'8.8.8.8'},p)
            self.assertEqual(json.loads(p.read_text())['ip'],'8.8.8.8')
            self.assertEqual(p.stat().st_mode & 0o777,0o600)

if __name__=='__main__': unittest.main()
