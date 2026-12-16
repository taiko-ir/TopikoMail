import argparse
import datetime
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from . import __version__, checks, ui, updater, domains, lifecycle, reputation

STATE = Path(os.environ.get('XDG_STATE_HOME', Path.home()/'.local/state'))/'topikomail'/'ip.json'

def save_state(data, path=STATE):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as f:
        name = f.name
        try:
            json.dump(data, f, indent=2)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            os.unlink(name)
            raise
    try:
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)

def verdict(rows):
    if any(s == 'FAIL' for _, s, _ in rows):
        return 'FAIL', 'Failed check; not eligible for selection'
    if any(s == 'UNKNOWN' and n not in reputation.SUPPLEMENTAL for n, s, _ in rows):
        return 'UNKNOWN','Candidate only; checks remain unresolved'
    if any(s == 'WARN' or (s == 'UNKNOWN' and n in reputation.SUPPLEMENTAL) for n, s, _ in rows):
        return 'WARN','Candidate may be saved; resolve warnings and pending reviews before direct delivery'
    return 'PASS','Passed reported checks; delivery is not guaranteed'

def scan(ip, local, zen, probe_inbound, manual_clear=False):
    rows = [('Public IPv4','PASS',ip)]
    ptr, forward = checks.ptr_check(ip)
    rows.extend([('PTR',*ptr), ('Forward-confirmed PTR',*forward), ('Network registration',*checks.rdap(ip))])
    lists = dict(checks.DNSBLS)
    if zen:
        lists['Spamhaus ZEN'] = checks.ZEN
    for name,(zone,codes) in lists.items():
        rows.append((name,*checks.dnsbl_check(ip,zone,codes)))
    rows.extend(reputation.automatic(ip))
    if not zen:
        rows.append(('Spamhaus ZEN','PASS','Manually reported clear by user (not independently verified)') if manual_clear else ('Spamhaus ZEN','UNKNOWN','Not queried; manual check or authorized opt-in required'))
    if ip in local:
        rows.append(('Outbound TCP 25',*checks.outbound(ip)))
        rows.append(('Inbound TCP 25',*(checks.inbound(ip) if probe_inbound else ('UNKNOWN','External probe not enabled'))))
    else:
        rows.extend([('Outbound TCP 25','UNKNOWN','Run on the actual server with this IPv4'),('Inbound TCP 25','UNKNOWN','Run on the actual server with this IPv4')])
    return rows

def main():
    p = argparse.ArgumentParser(description='TopikoMail - IP and domain verification', epilog='Launcher aliases: version, help. Run ./topikomail.sh install-cli to install the global command and Bash completion.')
    p.add_argument('--version',action='version',version=__version__)
    p.add_argument('command',nargs='?',choices=['check','status','domain','domain-status','updates','update','rollback','reset','uninstall'],default='check')
    p.add_argument('ips',nargs='*',help='Candidate IPv4 addresses or registered base domain')
    p.add_argument('--file',type=Path,help='One IPv4 per line (max 10 total)')
    p.add_argument('--spamhaus',action='store_true',help='Opt in only if permitted under Spamhaus fair-use policy')
    p.add_argument('--spamhaus-manual-clear', metavar='IP', help='Record your own manual clear result for this single IP only')
    p.add_argument('--inbound',action='store_true',help='Consent to external Check-Host TCP 25 probe of locally assigned IPs')
    p.add_argument('--select',help='Save this candidate after scanning; never saves a listed IP')
    p.add_argument('--state',type=Path,default=STATE,help='State file path')
    p.add_argument('--domain-manual', choices=['clear','listed'], help='Record your manual domain blocklist result')
    p.add_argument('--save-domain', action='store_true', help='Save the checked domain candidate')
    a = p.parse_intermixed_args()
    stage = 'STEP 02 / DOMAIN VERIFICATION' if a.command in ('domain','domain-status') else 'STEP 01 / IP VERIFICATION'
    if a.command in ('reset', 'uninstall'):
        ui.heading(f'TOPIKOMAIL  v{__version__}  |  MAINTENANCE')
        return lifecycle.command(a.command, a.state)
    ui.heading(f'TOPIKOMAIL  v{__version__}  |  {stage}')
    if a.command in ('updates','update','rollback'):
        return updater.command(a.command)
    if sys.stdin.isatty() and sys.stdout.isatty():
        if updater.startup():
            return 0
    if a.command == 'domain-status':
        return domains.show_saved(domains.domain_state_path(a.state), a.state)
    if a.command == 'domain':
        if not shutil.which('dig'):
            ui.guide('Install missing DNS tools.', 'sudo apt-get install -y dnsutils')
            return 2
        return domains.run(a, save_state, verdict, __version__)
    if a.command == 'status':
        try:
            data = json.loads(a.state.read_text())
            ui.info(f"Saved IP: {data['ip']} | {data['status']} | {data['checked_at']}")
            ui.info('Historical result only; re-run checks before installation.')
            for row in data['checks']:
                ui.result(*row)
            domains.show_saved(domains.domain_state_path(a.state), a.state, quiet=True)
            return 0
        except (OSError,ValueError,KeyError):
            ui.info('No readable saved IP. Run check first.')
            return 1
    missing = [c for c in ('dig','ip') if not shutil.which(c)]
    if missing:
        ui.guide('Install missing dependencies: '+', '.join(missing), 'sudo apt update && sudo apt install -y dnsutils iproute2')
        return 2
    raw = list(a.ips)
    if a.file:
        try:
            with a.file.open() as f:
                for line in f:
                    if line.strip() and not line.lstrip().startswith('#'):
                        raw.append(line.strip())
                    if len(raw)>10:
                        break
        except OSError as exc:
            ui.info(str(exc)); return 2
    local = checks.local_ips()
    if not raw:
        ui.info('Detecting public IPv4 via ipify.org ...')
        detected = checks.detect_ip()
        if detected:
            ui.info('Detected public IPv4: '+detected)
        if sys.stdin.isatty():
            typed = input('  IPv4 address(es), comma/space separated'+(' [Enter = '+detected+']' if detected else '')+': ').strip()
            raw = typed.replace(',',' ').split() if typed else ([detected] if detected else [])
        else:
            raw = [detected] if detected else []
    candidates = list(dict.fromkeys(checks.public_ipv4(i) for i in raw))
    if not candidates or None in candidates or len(raw)>10:
        ui.guide('Enter 1 to 10 valid, public IPv4 addresses.', './topikomail.sh check YOUR_PUBLIC_IP')
        return 2
    if a.spamhaus_manual_clear and (a.spamhaus or len(candidates)!=1 or a.spamhaus_manual_clear!=candidates[0]):
        ui.info('Manual Spamhaus confirmation requires exactly one matching IP and no --spamhaus flag.'); return 2
    ui.info('Only scan IPs you own or are authorized to evaluate. DNSBL/RDAP queries disclose candidate IPs to providers.')
    if a.spamhaus:
        ui.info('Spamhaus opt-in: https://www.spamhaus.org/blocklists/dnsbl-fair-use-policy/')
    else:
        ui.info('Spamhaus is optional due to non-commercial public mirror terms.')
    if not a.inbound and sys.stdin.isatty() and any(i in local for i in candidates):
        ui.info('External TCP test uses check-host.net; a temporary port 25 listener will be opened, without changing firewall rules.')
        a.inbound = input('  Allow external inbound test? [y/N]: ').strip().lower() in ('y','yes')
    results = {}
    interactive = sys.stdin.isatty()
    for i,ip in enumerate(candidates,1):
        manual = 'clear' if a.spamhaus_manual_clear == ip else None
        answers = {}
        review_needed = interactive
        while True:
            ui.heading(f'IP {i}/{len(candidates)}  |  {ip}')
            rows = scan(ip,local,a.spamhaus,a.inbound,manual == 'clear')
            ui.heading('AUTOMATIC CHECKS')
            for row in rows:
                if a.spamhaus or row[0] != 'Spamhaus ZEN':
                    ui.result(*row)
            if review_needed or not interactive or any(status in ('WARN', 'FAIL', 'UNKNOWN') for name, status, _ in rows if name in reputation.SUPPLEMENTAL):
                reputation.show_links(ip, rows, include_zen=not a.spamhaus)
            if review_needed:
                if not a.spamhaus and manual is None:
                    manual = ui.manual_spamhaus('ip', ip)
                answers = reputation.review(ip, answers)
                review_needed = False
            if not a.spamhaus:
                replacement = {'clear': ('PASS','Manually reported clear by user (not independently verified)'),
                               'listed': ('FAIL','Manually reported listed (not independently verified)'),
                               None: ('UNKNOWN','Not queried; manual check or authorized opt-in required')}[manual]
                rows = [(n,*replacement) if n == 'Spamhaus ZEN' else (n,s,d) for n,s,d in rows]
            extra = reputation.manual_rows(answers)
            rows.extend(extra)
            ui.heading('MANUAL RESULTS')
            if not a.spamhaus:
                for row in rows:
                    if row[0] == 'Spamhaus ZEN':
                        ui.result(*row)
            for row in extra:
                ui.result(*row)
            results[ip] = rows
            ui.heading('OVERALL RESULT')
            st, detail = verdict(rows)
            ui.result('Overall',st,detail)
            if not a.spamhaus and manual is None:
                ui.guide('Spamhaus review is incomplete: https://check.spamhaus.org/query/ip/'+ip)
                if not interactive:
                    ui.info('Use --spamhaus-manual-clear only after verifying the IP is not listed.')
            if any(s == 'FAIL' for n,s,d in rows):
                ui.guide('A listed IP cannot be selected. Review the listing with its provider or use another IP.')
            if ip not in local:
                ui.guide('Port checks must run on the server that owns this IP.')
            else:
                if any(n=='Outbound TCP 25' and s!='PASS' for n,s,d in rows):
                    ui.guide('Check outbound TCP 25 with your VPS provider and firewall. No firewall changes are made by this program.')
                if any(n=='Inbound TCP 25' and s!='PASS' for n,s,d in rows):
                    ui.guide('Check provider/firewall access and run with root privileges for inbound TCP 25.', 'sudo ./topikomail.sh check '+ip+' --inbound')
            if any(n in ('PTR','Forward-confirmed PTR') and s in ('WARN','UNKNOWN') for n,s,d in rows):
                ui.guide('PTR is not required for candidate selection. Set and verify reverse DNS in the VPS provider panel after choosing the mail hostname.')
            elif any(n=='PTR' and s=='PASS' for n,s,d in rows):
                ui.info('PTR exists. Verify it matches the final mail hostname during DNS setup.')
            if not interactive or st == 'PASS':
                break
            action = ui.choose('Next action', {'1':'I completed the action(s) - recheck automatic sources', '2':'Check later - continue with unresolved findings', '3':'Review or correct manual answers', '0':'Cancel without saving'}, default='1')
            if action == '0':
                ui.info('Cancelled; previous state unchanged.')
                return 130
            if action == '2':
                ui.info('Unresolved findings deferred; this is not approval for installation.')
                break
            if action == '3':
                if not a.spamhaus:
                    manual = None
                review_needed = True
            if not a.inbound and ip in local:
                ui.info('External TCP test uses check-host.net and a temporary port 25 listener.')
                a.inbound = input('  Allow external inbound test? [y/N]: ').strip().lower() in ('y','yes')
            local = checks.local_ips()
    ui.heading('RESULTS / SELECT IP')
    for i,(ip,rows) in enumerate(results.items(),1):
        ui.result(f'{i}. {ip}',*verdict(rows))
    selection = a.select
    if not selection and sys.stdin.isatty():
        val = input('  Save candidate number [Enter = skip]: ').strip()
        if val:
            if not val.isdigit() or not 1<=int(val)<=len(candidates):
                ui.info('Invalid selection; nothing saved.'); return 2
            selection = candidates[int(val)-1]
    if selection:
        if selection not in results or verdict(results[selection])[0]=='FAIL':
            ui.info('Invalid or listed IP; previous state unchanged.'); return 2
        status, _ = verdict(results[selection])
        save_state({'version':__version__,'ip':selection,'status':status,'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'checks':results[selection]},a.state)
        ui.result('Saved candidate','PASS',selection+' -> '+str(a.state))
        ui.info('Saved selection is not authorization to install.')
        ui.guide('Continue to domain verification after the IP checks are acceptable.', './topikomail.sh domain')
    return 0 if all(verdict(r)[0]=='PASS' for r in results.values()) else 1

if __name__ == '__main__':
    try:
        sys.exit(main())
    except (KeyboardInterrupt,EOFError):
        print('\nCancelled.'); sys.exit(130)
