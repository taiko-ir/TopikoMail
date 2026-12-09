# TopikoMail

**v0.1.2 — Step 1: IPv4 verification (development preview)**

A Linux CLI for evaluating candidate mail-server IPs before deployment. No mail server or DNS changes are made. Ubuntu 24.04 / Debian, Python 3.8+, dig, iproute2. No mandatory API key.

```bash
./topikomail.sh check
./topikomail.sh check YOUR_IP_1 YOUR_IP_2
sudo ./topikomail.sh check --inbound
./topikomail.sh status
```

On first run the launcher detects missing Python/dig/ip tools and offers to install only missing packages using APT (explicit interactive confirmation; root or sudo). No automatic upgrade or mail service installation. For unattended use, preinstall `python3 dnsutils iproute2`.

Replace example addresses with your own authorized public IPv4 addresses. Use `--file ips.txt` for up to 10 addresses; `--select IP` saves a non-listed candidate noninteractively. Use `--state /absolute/path/ip.json` to share a consistent state file when switching between sudo and normal execution; default is `$XDG_STATE_HOME/topikomail/ip.json` or `~/.local/state/topikomail/ip.json` for the executing account. Keep it outside the repository. Exit 0 means all enabled/reportable checks passed; 1 means incomplete/warnings/listing; 2 means invalid input/setup; 130 means cancelled.

## Checks and limitations

- Public IPv4 validation; automatic detection via ipify; local IPs via iproute2. IPv6 and NAT port verification not supported in this preview.
- DNSBL: PSBL and SpamCop via configured DNS resolver. Positive and negative control queries are required before trusting a negative result. Spamhaus ZEN is optional (`--spamhaus`) only if usage complies with its [fair-use policy](https://www.spamhaus.org/blocklists/dnsbl-fair-use-policy/); otherwise use its [manual checker](https://check.spamhaus.org/). Default outcome is incomplete until this source is checked. After verifying the IP manually, run `./topikomail.sh check YOUR_IP --spamhaus-manual-clear YOUR_IP` (add `--inbound` with appropriate privileges if needed). Manual confirmation is explicitly labeled as user-reported, not independently verified.
- PTR and forward-confirmed reverse DNS are non-blocking for candidate selection; a missing or mismatched PTR remains a warning, and final direct SMTP delivery must require a matching mail hostname (future stage). RDAP registration via rdap.org (not an exact ASN lookup).
- Outbound TCP 25 to known MX hosts using the specified local source IPv4. A failed connection is inconclusive, not proof of provider blocking. No email is sent.
- Optional inbound TCP 25 via [Check-Host](https://check-host.net/about/api), with consent (`--inbound` or prompt) and a temporary listener bound only to a locally assigned IPv4. Requires root or bind privilege, port available, and firewall allowing access. No firewall changes, no SMTP commands, no mail relay. Results may be public at the provider. Failure/timeout is UNKNOWN. Listener closes when the test ends.
- Candidate IPs are sent to DNSBL/RDAP providers; automatic public IP discovery sends a request to ipify. Third-party outages and terms may change.
- A PASS is not a guarantee of inbox placement. Saved results are historical; recheck before deployment. Listed IPs cannot be saved. Unknown/warning IPs may be saved only as candidates, not approved for deployment.
- No installation, Cloudflare integration, domain checker, or mail TLS yet. Unit tests are mocked; live services must be validated on the actual VPS before release.

## Development

```bash
python3 -m unittest discover -s tests -v
bash -n topikomail.sh
```

[Persian guide](README.fa.md)

## Updates and rollback (v0.1.2)

The interactive `check` and `status` commands check the configured GitHub `origin` for newer `vMAJOR.MINOR.PATCH` tags. If a newer tag is found, eligible clean release checkouts prompt for confirmation before downloading it. No API key is required. Private repositories require existing working Git authentication. The check reads tag metadata only; it does not download project code. Published version tags (including development releases) are considered, not GitHub Release status. Use tags only for tested versions you intend to distribute.

```bash
./topikomail.sh updates
./topikomail.sh update
./topikomail.sh rollback
```

The updater needs a Git checkout (not a standalone ZIP), Git, and a clean working tree at the current version tag. Git is offered through APT if missing when an update command is requested. After explicit confirmation, it fetches the exact tag from your trusted origin, verifies the advertised object and version, requires descendant history, and switches to a detached release checkout. Restart the CLI after updating. It does not advance a development branch. Keep a separate development checkout; review releases before tagging and protect your GitHub account and tags. Tags are not cryptographically signature-verified by this updater.

Rollback restores the previous installed commit locally after confirmation; it requires a clean release checkout and is one-step only. The saved IP state outside the repository is retained. It does not roll back OS packages or future mail data/configuration; a future installer will require separate backup/migration logic. If the restored release predates the updater, use Git directly to select another tag. A failed remote check is UNKNOWN, not proof that you are up to date. No GitHub network check is run for noninteractive scans, --help, or --version.

To install the first updater version from a clone after publishing its tag: `git fetch --tags origin && git checkout --detach v0.1.2`. A private repository must already be accessible to Git; avoid storing broad GitHub credentials on production servers.
