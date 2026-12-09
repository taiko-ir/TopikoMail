"""Read-only domain preflight checks; no DNS or mail configuration changes."""
import datetime as dt
import ipaddress
import json
import re
import shlex
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from . import checks, ui

DBL_ZONE = 'dbl.spamhaus.org'
DBL_CODES = {'127.0.1.' + str(n) for n in (2, 4, 5, 6, 102, 103, 104, 105, 106)}


def normalize_domain(value):
    try:
        name = value.strip().rstrip('.').encode('idna').decode('ascii').lower()
        labels = name.split('.')
        if len(name) > 253 or len(labels) < 2 or not all(
            re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in labels
        ) or labels[-1].isdigit():
            return None
        try:
            ipaddress.ip_address(name)
            return None
        except ValueError:
            return name
    except (UnicodeError, AttributeError):
        return None


def dns_records(name, kind):
    """Preserve complete MX and multi-string TXT records, unlike IPv4 dig()."""
    try:
        proc = subprocess.run(['dig', '+time=2', '+tries=1', '+noall', '+comments', '+answer',
                               name + '.', kind], capture_output=True, text=True, timeout=5)
        status = re.search(r'\bstatus: ([A-Z]+)', proc.stdout)
        if proc.returncode or not status:
            return 'ERROR', []
        values = []
        for line in proc.stdout.splitlines():
            fields = line.split(None, 4)
            if line.startswith(';') or len(fields) != 5 or fields[3] != kind:
                continue
            value = fields[4]
            if kind == 'TXT':
                value = ''.join(shlex.split(value))
            values.append(value)
        return status.group(1), sorted(set(values))
    except (OSError, ValueError, subprocess.SubprocessError):
        return 'ERROR', []


def domain_registration(domain):
    try:
        data = json.loads(checks.http('https://rdap.org/domain/' + domain))
        if data.get('objectClassName') != 'domain' or normalize_domain(data.get('ldhName', '')) != domain:
            return [('Domain registration', 'UNKNOWN', 'RDAP did not confirm the requested registered domain')]
        rows = [('Domain registration', 'PASS', 'Matching RDAP registration found')]
        statuses = [str(x) for x in data.get('status', [])]
        if statuses:
            hold = any(x.lower().replace(' ', '') in {'clienthold', 'serverhold', 'pendingdelete', 'redemptionperiod', 'inactive'} for x in statuses)
            rows.append(('Registry status', 'WARN' if hold else 'INFO', ', '.join(statuses)))
        for action, label in [('registration', 'Registered on'), ('expiration', 'Registry expiry')]:
            dates = []
            for event in data.get('events', []):
                if event.get('eventAction') == action:
                    try:
                        date = dt.datetime.fromisoformat(event['eventDate'].replace('Z', '+00:00'))
                        if date.tzinfo is not None:
                            dates.append(date)
                    except (ValueError, KeyError, TypeError):
                        continue
            if not dates:
                rows.append((label, 'INFO', 'Not provided by registry'))
                continue
            date = min(dates)
            days = (dt.datetime.now(dt.timezone.utc) - date).days
            if action == 'registration':
                rows.append((label, 'INFO', f'{date.date()} | Age: {days} days' if days >= 0 else str(date.date())))
            else:
                remaining = (date - dt.datetime.now(dt.timezone.utc)).total_seconds() / 86400
                rows.append((label, 'WARN' if remaining < 30 else 'INFO', f'{date.date()} | Registry date, verify renewal with registrar'))
        return rows
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        return [('Domain registration', 'UNKNOWN', 'RDAP unavailable, unsupported TLD, or no matching registration')]


def dbl_check(domain):
    def lookup(name):
        return checks.classify_dnsbl(checks.dig(name + '.' + DBL_ZONE), DBL_CODES)
    if lookup('dbltest.com') != 'LISTED' or lookup('example.com') != 'CLEAR':
        return 'UNKNOWN', 'DBL controls failed; resolver or access restricted'
    result = lookup(domain)
    if result == 'LISTED':
        return 'FAIL', 'Listed in Spamhaus DBL'
    if result == 'CLEAR':
        return 'PASS', 'Not listed in Spamhaus DBL'
    return 'UNKNOWN', 'Uncertain DBL response; check manually'


def record_result(response, missing, present='INFO'):
    status, values = response
    if status not in ('NOERROR', 'NXDOMAIN'):
        return 'UNKNOWN', 'DNS lookup failed: ' + status
    if status == 'NXDOMAIN' or not values:
        return 'WARN', missing
    return present, ', '.join(values)


def policy_result(response, prefix):
    status, values = response
    if status not in ('NOERROR', 'NXDOMAIN'):
        return 'UNKNOWN', 'DNS lookup failed: ' + status
    policies = [v for v in values if v.lower().startswith(prefix.lower())] if status == 'NOERROR' else []
    if not policies:
        return 'INFO', 'Not configured; can be created during mail setup'
    return ('WARN' if len(policies) > 1 else 'INFO',
            ('Multiple records; resolve before installation: ' if len(policies) > 1 else 'Existing policy (not fully validated): ') + ' | '.join(policies))


def scan(domain, ip, manual=None, use_dbl=False):
    host = 'mail.' + domain
    queries = [(domain, 'NS'), (domain, 'SOA'), (domain, 'A'), (domain, 'MX'),
               (domain, 'TXT'), ('_dmarc.' + domain, 'TXT'), (host, 'A'),
               (host, 'AAAA'), (host, 'CNAME')]
    with ThreadPoolExecutor(max_workers=5) as pool:
        rdap = pool.submit(domain_registration, domain)
        futures = {q: pool.submit(dns_records, *q) for q in queries}
        blacklist = pool.submit(dbl_check, domain) if use_dbl else None
        rows = list(rdap.result())
        records = {q: future.result() for q, future in futures.items()}
        if blacklist:
            rows.append(('Spamhaus DBL', *blacklist.result()))
        else:
            rows.append(('Spamhaus DBL', *({'clear': ('PASS', 'Manually reported clear (not independently verified)'),
                'listed': ('FAIL', 'Manually reported listed'), None: ('UNKNOWN', 'Manual review not completed')}[manual])))
    ns = records[(domain, 'NS')]
    rows.append(('Nameservers', *record_result(ns, 'No NS answer; verify delegation', 'PASS')))
    rows.append(('DNS provider', 'INFO', 'Cloudflare (based on NS names)' if ns[0] == 'NOERROR' and ns[1] and all(n.rstrip('.').lower().endswith('.ns.cloudflare.com') for n in ns[1]) else 'Other or unconfirmed'))
    soa = records[(domain, 'SOA')]
    rows.append(('DNS SOA', *record_result(soa, 'No SOA answer; verify delegation', 'PASS')))
    rows.append(('Root A record', *record_result(records[(domain, 'A')], 'No root A record; not required for mail')))
    # The website may use a different address; only the mail hostname is compared.
    if rows[-1][1] == 'WARN':
        rows[-1] = ('Root A record', 'INFO', rows[-1][2])
    status, addresses = records[(host, 'A')]
    if status not in ('NOERROR', 'NXDOMAIN'):
        rows.append(('Mail A record', 'UNKNOWN', 'DNS lookup failed: ' + status))
    elif status == 'NOERROR' and set(addresses) == {ip}:
        rows.append(('Mail A record', 'PASS', host + ' -> ' + ip))
    else:
        rows.append(('Mail A record', 'WARN', (', '.join(addresses) or 'Not configured') + '; expected ' + ip))
    for kind in ('AAAA', 'CNAME'):
        st, values = records[(host, kind)]
        rows.append(('Mail ' + kind + ' record', 'UNKNOWN' if st not in ('NOERROR', 'NXDOMAIN') else 'WARN' if values else 'INFO',
                     ('DNS lookup failed: ' + st) if st not in ('NOERROR', 'NXDOMAIN') else ('Review before mail setup: ' + ', '.join(values)) if values else 'Not configured'))
    st, mx = records[(domain, 'MX')]
    rows.append(('MX records', 'UNKNOWN' if st not in ('NOERROR', 'NXDOMAIN') else 'WARN' if mx else 'INFO',
                 ('DNS lookup failed: ' + st) if st not in ('NOERROR', 'NXDOMAIN') else ('Existing MX; review before migration: ' + ', '.join(mx)) if mx else 'Not configured; create after receiver is ready'))
    rows.append(('SPF record', *policy_result(records[(domain, 'TXT')], 'v=spf1')))
    rows.append(('DMARC record', *policy_result(records[('_dmarc.' + domain, 'TXT')], 'v=DMARC1')))
    rows.append(('DKIM', 'INFO', 'Deferred until key and selector are generated'))
    return rows


def domain_state_path(ip_path):
    return ip_path.with_name('domain.json' if ip_path.name == 'ip.json' else ip_path.name + '.domain.json')


def read_ip(path):
    try:
        data = json.loads(path.read_text())
        ip = checks.public_ipv4(data['ip'])
        if ip and data['status'] in ('PASS', 'WARN'):
            return ip, data['status']
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None, None


def show_saved(path, ip_path, quiet=False):
    try:
        data = json.loads(path.read_text())
        ip, _ = read_ip(ip_path)
        ui.heading('STEP 02 / SAVED DOMAIN')
        ui.info(f"Saved domain: {data['domain']} | {data['status']} | {data['checked_at']}")
        ui.info(f"Mail hostname: {data['mail_host']} | IP: {data['ip']}")
        if ip != data['ip']:
            ui.result('IP association', 'WARN', 'Selected IP changed or is not eligible; recheck domain')
        ui.info('Historical result only; re-run checks before installation.')
        for row in data['checks']:
            ui.result(*row)
        return 0
    except (OSError, ValueError, KeyError, TypeError):
        if not quiet:
            ui.info('No readable saved domain. Run domain first.')
        return 1


def run(args, save_state, verdict, version):
    ip, ip_status = read_ip(args.state)
    if not ip:
        ui.guide('Save an IP candidate with PASS or WARN first.', './topikomail.sh check --inbound')
        return 2
    if len(args.ips) > 1:
        ui.info('Enter one registered base domain only.'); return 2
    raw = args.ips[0] if args.ips else input('  Registered domain (e.g. company.com): ') if sys.stdin.isatty() else ''
    domain = normalize_domain(raw)
    if not domain or len('mail.' + domain) > 253:
        ui.guide('Enter the registered base domain, not a URL, IP or mail hostname.', './topikomail.sh domain company.com'); return 2
    if args.spamhaus and args.domain_manual:
        ui.info('Choose either authorized automatic DBL or manual review.'); return 2
    ui.info('Selected IPv4: ' + ip + ' | Historical IP status: ' + ip_status)
    ui.info('DNS and RDAP queries disclose the domain to external providers. No DNS records are changed.')
    manual = args.domain_manual
    interactive = sys.stdin.isatty()
    if not args.spamhaus and manual is None and interactive:
        manual = ui.manual_spamhaus('domain', domain)
    if args.spamhaus:
        ui.info('Authorized DBL opt-in: https://www.spamhaus.org/blocklists/dnsbl-fair-use-policy/')
    while True:
        ui.info('Checking domain registration and DNS records ...')
        rows = scan(domain, ip, manual, args.spamhaus)
        ui.heading('DOMAIN RESULTS | ' + domain)
        for row in rows:
            ui.result(*row)
        status, detail = verdict(rows)
        ui.result('Overall', status, detail)
        pending = [(n,s,d) for n,s,d in rows if s in ('WARN','UNKNOWN','FAIL')]
        if not args.spamhaus and manual is None:
            ui.guide('Spamhaus review is incomplete. You may review it now or defer it.')
        elif any(n == 'Spamhaus DBL' and s == 'FAIL' for n,s,d in pending):
            ui.guide('A listed domain cannot be selected. Review the listing with Spamhaus; correct a mistaken manual answer only after checking the actual result.')
        if any(n == 'Mail A record' for n,s,d in pending):
            ui.guide('In your DNS panel, create or correct the following record only after reviewing existing mail services:',
                     details=('Type: A | Name: mail | Content: ' + ip, 'Cloudflare proxy: DNS only'))
            ui.info('Keep the website root A record unchanged. Wait for DNS propagation before rechecking.')
        if any(n in ('Nameservers','DNS SOA') for n,s,d in pending):
            ui.guide('Verify the registrar nameservers and DNS zone delegation. Recheck after propagation.')
        if any(n in ('Domain registration','Registry status','Registry expiry') for n,s,d in pending):
            ui.guide('Verify the domain registration, registry status and renewal with the registrar; RDAP may also be unavailable.')
        if any(n in ('Mail AAAA record','Mail CNAME record') for n,s,d in pending):
            ui.guide('Review existing mail AAAA or CNAME records. Do not remove active records without a migration plan.')
        if any(n in ('MX records','SPF record','DMARC record') for n,s,d in pending):
            ui.guide('Review existing mail routing and policies. Defer migration changes until mail setup; do not overwrite working records.')
        if any(s == 'UNKNOWN' for n,s,d in pending):
            ui.info('An unavailable service or unresolved DNS answer is not a successful check.')
        ui.info('PTR, MX activation, SPF, DKIM, DMARC and final mail readiness are handled later.')
        if not interactive or not pending:
            break
        action = ui.review_action(allow_manual=not args.spamhaus)
        if action == '0':
            ui.info('Cancelled; previous state unchanged.')
            return 130
        if action == '2':
            ui.info('Unresolved findings deferred; this is not approval for installation.')
            break
        if not args.spamhaus and action == '3':
            manual = ui.manual_spamhaus('domain', domain)
        # Recheck in this session; keep an already confirmed manual result.
    if status == 'FAIL':
        ui.info('Listed domain cannot be selected; previous state unchanged.')
        return 1
    save = args.save_domain or (sys.stdin.isatty() and input('  Save domain candidate? [y/N]: ').strip().lower() in ('y', 'yes'))
    if save:
        save_state({'version': version, 'domain': domain, 'mail_host': 'mail.' + domain, 'ip': ip,
                    'status': status, 'checked_at': dt.datetime.now(dt.timezone.utc).isoformat(), 'checks': rows}, domain_state_path(args.state))
        ui.result('Saved domain candidate', 'PASS', domain)
        ui.info('Step 3 is not implemented. Saved selection is not authorization to install.')
    return 0 if status == 'PASS' else 1
