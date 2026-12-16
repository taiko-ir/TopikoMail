"""Additional IPv4 reputation sources and explicitly user-reported reviews."""
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
from . import checks, ui

# DroneBL uses 127.0.0.1 for its positive test, not a real threat class.
DRONE_CODES = {'127.0.0.' + str(n) for n in (3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 255)}
EXTENDED = (
    ('DroneBL', 'dnsbl.dronebl.org', DRONE_CODES, 'https://dronebl.org/lookup?ip={ip}'),
    ('UCEPROTECT Level 1', 'dnsbl-1.uceprotect.net', {'127.0.0.2'}, 'https://www.uceprotect.net/en/rblcheck.php'),
    ('UCEPROTECT Level 2', 'dnsbl-2.uceprotect.net', {'127.0.0.2'}, 'https://www.uceprotect.net/en/rblcheck.php'),
    ('UCEPROTECT Level 3', 'dnsbl-3.uceprotect.net', {'127.0.0.2'}, 'https://www.uceprotect.net/en/rblcheck.php'),
)
MANUAL = (
    ('Barracuda BRBL', 'https://www.barracudacentral.org/lookups', 'direct'),
    ('SpamRATS', 'https://www.spamrats.com/removal.php', 'direct'),
    ('Abusix', 'https://app.abusix.com/lookup', 'direct'),
    ('Cisco Talos', 'https://talosintelligence.com/reputation_center/', 'reputation'),
    ('Sender Score', 'https://senderscore.org/assess/get-your-score/', 'reputation'),
    ('MXToolbox', 'https://mxtoolbox.com/blacklists.aspx', 'aggregate'),
    ('MultiRBL', 'https://multirbl.valli.org/', 'aggregate'),
)
# An unavailable supplemental source leaves a warning, not a false PASS and
# not a permanent block on proceeding to the domain candidate stage.
SUPPLEMENTAL = {row[0] for row in EXTENDED + MANUAL}


def automatic(ip):
    def run(source):
        name, zone, codes, link = source
        if name == 'DroneBL':
            status, detail = checks.dnsbl_check(ip, zone, codes, positive_codes={'127.0.0.1'})
        else:
            status, detail = checks.dnsbl_check(ip, zone, codes)
        if name in ('UCEPROTECT Level 2', 'UCEPROTECT Level 3') and status == 'FAIL':
            status = 'WARN'
            detail = 'Network/ASN listed; not an individual IP verdict. ' + detail
        return name, status, detail
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(run, EXTENDED))


def manual_rows(answers):
    rows = []
    for name, _, kind in MANUAL:
        answer = answers.get(name)
        if answer == 'clear':
            status, detail = 'PASS', 'User-reported no listing or adverse finding; not independently verified'
        elif answer == 'issue':
            status = 'FAIL' if kind == 'direct' else 'WARN'
            detail = 'User-reported IP listing; not independently verified' if kind == 'direct' else 'User-reported adverse finding; inspect underlying source'
        else:
            status, detail = 'UNKNOWN', 'Manual review pending / no reliable result'
        rows.append((name, status, detail))
    return rows


def show_links(ip, rows, include_zen=True):
    ui.heading('MANUAL VERIFICATION / LOOKUP WEBSITES')
    ui.guide('Enter the exact IP at each website. Review any listing and follow the provider instructions before continuing.', details=('IP address: ' + ip, 'Never report clear for an error, unavailable result, or unknown reputation.'))
    if include_zen:
        ui.info('Spamhaus ZEN (IP blocklists): https://check.spamhaus.org/query/ip/' + ip)
    for name, url, kind in MANUAL:
        ui.info(f'{name} ({kind}): {url}')
    statuses = {name: status for name, status, _ in rows}
    for name, _, _, url in EXTENDED:
        if statuses.get(name) in ('FAIL', 'WARN', 'UNKNOWN'):
            ui.info(f'{name} (automatic finding / manual review): {url.format(ip=quote(ip))}')
    for name, url in [('PSBL','https://psbl.org/'), ('SpamCop','https://www.spamcop.net/bl.shtml?' + ip)]:
        if statuses.get(name) in ('FAIL','UNKNOWN'):
            ui.info(f'{name} (automatic finding / manual review): {url}')


def review(ip, answers):
    """Record each site separately. No scraping and no inferred clear results."""
    answers = dict(answers)
    while True:
        ui.heading('MANUAL VERIFICATION / RECORD RESULTS')
        options = {}
        for i, (name, _, _) in enumerate(MANUAL, 1):
            options[str(i)] = f'{name:<17} ({answers.get(name) or "pending"})'
        options['8'] = 'Finish review / leave remaining checks pending'
        options['0'] = 'Cancel the IP check without saving'
        selected = ui.choose('Select the website you checked', options, default='8')
        if selected == '0':
            raise KeyboardInterrupt
        if selected == '8':
            return answers
        name, url, kind = MANUAL[int(selected)-1]
        ui.guide('Review the actual result for ' + ip + ' at ' + name + ':', details=(url,))
        if kind == 'direct':
            labels = ('NOT LISTED / No listing shown for this IP', 'LISTED / This IP is listed')
        elif kind == 'reputation':
            labels = ('No adverse reputation finding (data available)', 'Poor reputation / adverse finding')
        else:
            labels = ('No adverse listings shown by this tool', 'One or more listings / adverse findings shown')
        value = ui.choose('Select the result you actually observed', {'1': labels[0], '2': labels[1], '3': 'Unknown / no data / check later', '0': 'Back without changing this answer'}, default='3')
        if value != '0':
            answers[name] = {'1': 'clear', '2': 'issue', '3': None}[value]
