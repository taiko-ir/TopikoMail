import ipaddress
import json
import re
import socket
import subprocess
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from . import __version__

DNSBLS = {'PSBL': ('psbl.surriel.com', {'127.0.0.2'}), 'SpamCop': ('bl.spamcop.net', {'127.0.0.2'})}
ZEN = ('zen.spamhaus.org', {'127.0.0.'+str(i) for i in (2,3,4,5,6,7,9,10,11)})
MX_TARGETS = ('gmail-smtp-in.l.google.com', 'mta5.am0.yahoodns.net', 'outlook-com.olc.protection.outlook.com')

def public_ipv4(text):
    try:
        ip = ipaddress.IPv4Address(text.strip())
        if ip.is_global and not ip.is_multicast and not ip.is_reserved:
            return str(ip)
    except (ValueError, AttributeError):
        pass
    return None

def http(url, timeout=7):
    # No proxy: public-IP detection must reflect the host's own egress.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, headers={'Accept':'application/json', 'User-Agent':'TopikoMail/'+__version__})
    with opener.open(req, timeout=timeout) as response:
        return response.read(1024*1024)

def detect_ip():
    try:
        return public_ipv4(json.loads(http('https://api.ipify.org?format=json'))['ip'])
    except Exception:
        return None

def local_ips():
    try:
        data = json.loads(subprocess.check_output(['ip','-j','-4','addr','show'], timeout=5))
        return {a['local'] for i in data for a in i.get('addr_info',[]) if 'local' in a}
    except (OSError, ValueError, subprocess.SubprocessError):
        return set()

def dig(name, kind='A'):
    try:
        args = ['dig', '+time=2', '+tries=1', '+noall', '+comments', '+answer', name.rstrip('.')+'.', kind]
        proc = subprocess.run(args, capture_output=True, text=True, timeout=5)
        status = re.search(r'\bstatus: ([A-Z]+)', proc.stdout)
        if proc.returncode or not status:
            return 'ERROR', []
        values = []
        for line in proc.stdout.splitlines():
            fields = line.split()
            if not line.startswith(';') and len(fields) >= 5 and fields[3] == kind:
                values.append(fields[4].rstrip('.'))
        return status.group(1), values
    except (OSError, subprocess.SubprocessError):
        return 'ERROR', []

def dnsbl_query(ip, zone):
    return dig('.'.join(reversed(ip.split('.'))) + '.' + zone)

def classify_dnsbl(response, codes):
    status, answers = response
    if status == 'NOERROR' and answers and set(answers) <= codes:
        return 'LISTED'
    if status == 'NXDOMAIN' and not answers:
        return 'CLEAR'
    return 'UNKNOWN'

def dnsbl_check(ip, zone, codes, positive_codes=None):
    # Test the resolver/list with both RFC 5782 control addresses.
    pos = classify_dnsbl(dnsbl_query('127.0.0.2', zone), positive_codes if positive_codes is not None else codes)
    neg = classify_dnsbl(dnsbl_query('127.0.0.1', zone), codes)
    if pos != 'LISTED' or neg != 'CLEAR':
        return 'UNKNOWN', 'DNSBL controls failed; resolver or access restricted'
    response = dnsbl_query(ip, zone)
    verdict = classify_dnsbl(response, codes)
    if verdict == 'LISTED':
        return 'FAIL', 'Listed: ' + ', '.join(response[1])
    if verdict == 'CLEAR':
        return 'PASS', 'Not listed in this source'
    return 'UNKNOWN', 'Uncertain DNS response: ' + response[0] + ' ' + ', '.join(response[1])

def ptr_check(ip):
    status, names = dig(ipaddress.ip_address(ip).reverse_pointer, 'PTR')
    if status == 'NXDOMAIN' or (status == 'NOERROR' and not names):
        return ('WARN','No PTR yet; configure after choosing hostname'), ('WARN','Requires PTR')
    if status != 'NOERROR' or not names:
        return ('UNKNOWN','PTR lookup failed'), ('UNKNOWN','PTR lookup failed')
    responses = [dig(name) for name in names]
    match = any(st == 'NOERROR' and ip in vals for st, vals in responses)
    uncertain = any(st not in ('NOERROR','NXDOMAIN') for st, _ in responses)
    return ('PASS', ', '.join(names)), ('PASS','Forward DNS matches IP') if match else ('UNKNOWN','DNS lookup failed') if uncertain else ('WARN','PTR hostname does not resolve back to IP')

def rdap(ip):
    try:
        data = json.loads(http('https://rdap.org/ip/'+ip))
        if not (data.get('startAddress') and data.get('endAddress')):
            return 'UNKNOWN','No network registration returned'
        if not (ipaddress.ip_address(data['startAddress']) <= ipaddress.ip_address(ip) <= ipaddress.ip_address(data['endAddress'])):
            return 'UNKNOWN','Returned network does not contain IP'
        return 'INFO', ' | '.join(str(data.get(k) or '-') for k in ('name','handle','country'))
    except Exception:
        return 'UNKNOWN','RDAP unavailable or rate limited'

def outbound(ip):
    def probe(host):
        try:
            status, addrs = dig(host)
            if status != 'NOERROR' or not addrs:
                return False
            for dest in addrs[:2]:
                try:
                    with socket.create_connection((dest,25),timeout=4,source_address=(ip,0)):
                        return True
                except OSError:
                    continue
        except OSError:
            pass
        return False
    with ThreadPoolExecutor(max_workers=3) as pool:
        outcomes = list(pool.map(probe, MX_TARGETS))
    count = sum(outcomes)
    if count:
        return 'PASS',f'TCP connected to {count}/{len(MX_TARGETS)} test MX hosts'
    return 'UNKNOWN','No TCP connection; possible port 25 restriction or network/DNS failure'

def inbound(ip):
    # Only for a locally assigned public IP. No mail accepted, no firewall changes.
    if ip not in local_ips():
        return 'UNKNOWN','External probe allowed only for a locally assigned public IPv4'
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind((ip,25))
            listener.listen(16)
            # Keep the socket open only during this one external TCP check.
            params = urllib.parse.urlencode({'host':ip+':25','max_nodes':3})
            started = json.loads(http('https://check-host.net/check-tcp?'+params))
            rid = started.get('request_id','')
            nodes = started.get('nodes',{})
            if not re.fullmatch(r'[A-Za-z0-9_-]+',rid) or not nodes:
                return 'UNKNOWN','External checker did not start'
            for _ in range(5):
                time.sleep(2)
                data = json.loads(http('https://check-host.net/check-result/'+rid))
                rows = [r for node in nodes for r in (data.get(node) or []) if isinstance(r,dict)]
                if any(isinstance(r.get('time'),(int,float)) and r.get('address') == ip and not r.get('error') for r in rows):
                    return 'PASS','External TCP probe reached port 25'
                if all(data.get(node) is not None for node in nodes) and rows:
                    return 'UNKNOWN','External nodes could not confirm access; check firewall/provider'
            return 'UNKNOWN','External probe timed out'
    except PermissionError:
        return 'UNKNOWN','Root or bind capability required for port 25'
    except OSError as exc:
        return 'UNKNOWN',f'Listener/probe unavailable ({exc.strerror or type(exc).__name__})'
    except Exception:
        return 'UNKNOWN','External probe unavailable or invalid response'
