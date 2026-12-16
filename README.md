# TopikoMail

**v0.2.3 — Extended IPv4 reputation checks (development preview)**

A Linux CLI for evaluating candidate mail-server IPs and domains before deployment. No mail server or DNS changes are made. Ubuntu 24.04 / Debian, Python 3.8+, dig, iproute2. No mandatory API key.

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
- DNSBL: PSBL, SpamCop, DroneBL and UCEPROTECT Levels 1–3 via the configured DNS resolver. Positive and negative control queries are required before trusting a negative result. Spamhaus ZEN is optional (`--spamhaus`) only if usage complies with its [fair-use policy](https://www.spamhaus.org/blocklists/dnsbl-fair-use-policy/); otherwise use its [manual checker](https://check.spamhaus.org/). Default outcome is incomplete until this source is checked. Interactive checks offer the same numbered manual review as domain checks; no command restart is required. For noninteractive use, after verifying the IP manually, run `./topikomail.sh check YOUR_IP --spamhaus-manual-clear YOUR_IP` (add `--inbound` with appropriate privileges if needed). Manual confirmation is explicitly labeled as user-reported, not independently verified.
- PTR and forward-confirmed reverse DNS are non-blocking for candidate selection; a missing or mismatched PTR remains a warning, and final direct SMTP delivery must require a matching mail hostname (future stage). RDAP registration via rdap.org (not an exact ASN lookup).
- Outbound TCP 25 to known MX hosts using the specified local source IPv4. A failed connection is inconclusive, not proof of provider blocking. No email is sent.
- Optional inbound TCP 25 via [Check-Host](https://check-host.net/about/api), with consent (`--inbound` or prompt) and a temporary listener bound only to a locally assigned IPv4. Requires root or bind privilege, port available, and firewall allowing access. No firewall changes, no SMTP commands, no mail relay. Results may be public at the provider. Failure/timeout is UNKNOWN. Listener closes when the test ends.
- Candidate IPs are sent to DNSBL/RDAP providers; automatic public IP discovery sends a request to ipify. Third-party outages and terms may change.
- A PASS is not a guarantee of inbox placement. Saved results are historical; recheck before deployment. Listed IPs cannot be saved. Unknown/warning IPs may be saved only as candidates, not approved for deployment.
- No mail installation, DNS writes, Cloudflare API integration, or mail TLS yet. Unit tests are mocked; live services must be validated on the actual VPS before release.

## Step 2 — Domain verification

First save a public IPv4 candidate with PASS or WARN in Step 1. UNKNOWN IP candidates must be rechecked before proceeding. Use the same execution account and state path for both stages.

```bash
./topikomail.sh domain
./topikomail.sh domain-status
./topikomail.sh status
```

Enter your registered base domain (e.g. `company.com`), not a URL or mail subdomain. The planned mail hostname is `mail.company.com`. The domain command checks registration via RDAP, registration/expiry dates when returned, NS, SOA, root A, mail A/AAAA/CNAME, MX, SPF and DMARC. Cloudflare identification is inferred from nameserver names only. The root website A record does not need to match the mail IP. Existing MX and policies are reported for migration review; SPF/DMARC syntax and delegation are not comprehensively validated. DKIM is deferred until a selector and key are generated. RDAP dates are registry dates, not a guarantee of registrar renewal deadlines; unsupported TLDs, missing responses or DNS failures are UNKNOWN where applicable. DNS checks use the configured recursive resolver, not every authoritative server.

By default, the interactive command displays a link to the manual Spamhaus domain checker. Select `1` only after confirming NOT LISTED / No issues found, `2` if LISTED, `3` (or Enter) to defer, or `0` to cancel. The manual report is not independently verified. Authorized users may opt into DBL DNS queries using `--spamhaus`, subject to [Spamhaus terms](https://www.spamhaus.org/blocklists/dnsbl-fair-use-policy/). Positive and negative controls are used; access errors remain UNKNOWN. No API key or Cloudflare token is mandatory. The program does not scrape the Spamhaus website or claim to check all domain blocklists.

```bash
./topikomail.sh domain company.com
./topikomail.sh domain company.com --domain-manual clear --save-domain
./topikomail.sh domain company.com --spamhaus
```

The second command is for users who already manually verified that domain. Missing mail A is a warning; create `A | mail | SELECTED_IP` in the DNS panel (Cloudflare DNS only) if safe to do so, then recheck. Do not change the root A record or existing MX records automatically. Missing MX, SPF and DMARC are expected before setup. A listed domain cannot be saved. Other results may be saved as candidates only, in `domain.json` beside `ip.json` (custom IP paths use a separate suffix). `status` displays both saved results; changing the IP requires rechecking the domain association. All saved checks are historical. The program does not prove domain ownership or guarantee email delivery. No mail services, firewall or DNS records are changed in this release.

## Global command and Bash completion (v0.2.1)

Install once from a trusted root-owned release checkout on the server:

```bash
cd /opt/topikomail
./topikomail.sh install-cli
source /etc/bash_completion.d/topiko-mail
topiko-mail version
topiko-mail status
```

Confirm the setup prompt. It installs a managed launcher in `/usr/local/bin` and a Bash completion loader in `/etc/bash_completion.d`; unmanaged files are not overwritten. Use `sudo` if needed. The checkout must be root-owned and not group/world writable. The command works from any directory; it continues pointing at the same checkout after updates or rollback. The original launcher remains supported. `topiko-mail version` and `topiko-mail help` are aliases for `--version` and `--help`. Bash completion supports command names and relevant flags: type `topiko-mail ` then Tab twice to list commands, or `topiko-mail dom` then Tab to expand the common prefix (both `domain` and `domain-status` match). If `bash-completion` is missing, the installer offers to install it through APT with separate confirmation for automatic loading in future Bash sessions. The `source` command enables completion immediately in the current Bash session. Completion reads the current release's definitions and falls back to basic commands when rolling back before v0.2.1. No shell profile is modified.

## Interactive remediation

For unresolved IP or domain findings, review the colored action instructions, fix the problem externally, then choose `1` (or Enter) to recheck in the same session, `2` to defer, `3` to revisit the manual Spamhaus answer (when applicable), or `0` to cancel without saving. The current candidate is rescanned; a previously reported manual result is retained unless you choose to review it again. A deferred failure is never converted into PASS; listed candidates cannot be saved. Warnings and unknowns may be saved only as incomplete candidates. Existing MX/policies and missing future-stage records are not automatically changed; do not activate mail routing before the receiver is ready. Noninteractive flags and exit codes remain compatible.

## Development

```bash
python3 -m unittest discover -s tests -v
bash -n topikomail.sh
```

[Persian guide](README.fa.md)

## Updates and rollback (v0.1.2)

The interactive `check`, `status`, `domain`, and `domain-status` commands check the configured GitHub `origin` for newer `vMAJOR.MINOR.PATCH` tags. If a newer tag is found, eligible clean release checkouts prompt for confirmation before downloading it. No API key is required. Private repositories require existing working Git authentication. The check reads tag metadata only; it does not download project code. Published version tags (including development releases) are considered, not GitHub Release status. Use tags only for tested versions you intend to distribute.

```bash
./topikomail.sh updates
./topikomail.sh update
./topikomail.sh rollback
```

The updater needs a Git checkout (not a standalone ZIP), Git, and a clean working tree at the current version tag. Git is offered through APT if missing when an update command is requested. After explicit confirmation, it fetches the exact tag from your trusted origin, verifies the advertised object and version, requires descendant history, and switches to a detached release checkout. Restart the CLI after updating. It does not advance a development branch. Keep a separate development checkout; review releases before tagging and protect your GitHub account and tags. Tags are not cryptographically signature-verified by this updater.

Rollback restores the previous installed commit locally after confirmation; it requires a clean release checkout and is one-step only. The saved IP and domain state outside the repository is retained. It does not roll back OS packages or future mail data/configuration; a future installer will require separate backup/migration logic. If the restored release predates the updater, use Git directly to select another tag. A failed remote check is UNKNOWN, not proof that you are up to date. No GitHub network check is run for noninteractive scans, --help, or --version.

To install the first updater version from a clone after publishing its tag: `git fetch --tags origin && git checkout --detach v0.1.2`. A private repository must already be accessible to Git; avoid storing broad GitHub credentials on production servers.

## Reset and uninstall (v0.2.2)

Run these commands on the test server, not the publishing laptop.

```bash
topiko-mail reset
topiko-mail uninstall
```

Reset asks for confirmation, deletes the selected IP and domain state files (including their check results), and preserves the installation and rollback history. Run `topiko-mail check` to start Step 1 again. Uninstall asks whether to retain or delete settings and then requests final confirmation. Full uninstall is limited to the root-owned `/opt/topikomail` Git checkout; it removes the checkout, its rollback history, and matching managed launcher/completion files. It refuses dirty checkouts, unmanaged CLI files, unexpected ignored files or unsafe paths. Only the current account's selected state files are affected; use the same account and `--state` if a custom state path was used. Older ZIP copies elsewhere are not deleted. System packages, DNS, firewall and other services remain untouched. Both maintenance commands work without contacting GitHub. Start a new Bash session after uninstall to clear loaded completion.

Reinstall on the server after removal:

```bash
cd ~
git clone --branch v0.2.2 https://github.com/taiko-ir/TopikoMail.git /opt/topikomail
cd /opt/topikomail
./topikomail.sh install-cli
source /etc/bash_completion.d/topiko-mail
```

The unit tests use temporary files and local Git repositories. The domain listing test explicitly disables interactive input to prevent it from waiting at a terminal prompt.

## Extended IPv4 reputation checks (v0.2.3)

Run `topiko-mail check` on the test server. Automatic IP, DNS, DNSBL and port checks are displayed before the manual lookup websites. DroneBL and UCEPROTECT Levels 1–3 are queried without a key, using source-specific response codes and positive/negative controls. DroneBL's positive test returns 127.0.0.1; that response on an actual candidate is UNKNOWN, not a confirmed threat. UCEPROTECT Levels 2–3 indicate network/ASN reputation and are warnings, not individual-IP failures. See [DroneBL documentation](https://dronebl.org/docs/howtouse), [DroneBL classes](https://dronebl.org/classes), [DNSBL test details](https://multirbl.valli.org/detail/dnsbl.dronebl.org.html) and [UCEPROTECT DNS documentation](https://www.uceprotect.net/en/index.php?m=6&s=11). Commercial DroneBL users are asked by the provider to contribute to its ecosystem.

The manual section lists Spamhaus ZEN (unless authorized automatic mode is enabled), Barracuda BRBL, SpamRATS, Abusix, Cisco Talos, Sender Score, MXToolbox and MultiRBL. Some sites may require login or CAPTCHA; no website is scraped. Enter the exact candidate IP. Record individual results, choose 8 to finish/defer, or 0 to cancel. A user-reported listing in Barracuda, SpamRATS or Abusix blocks selection; reputation or aggregate findings are warnings until the underlying listing is verified. Supplemental checks with no reliable result remain UNKNOWN and produce an overall warning; they cannot generate a full PASS. Existing core checks retain their requirements. Manual answers are not independently verified and are retained during retries and stored with the selected IP's check rows; starting a new scan requests fresh answers. Choose action 3 to correct or complete manual answers without leaving the program. No API key is mandatory. Domain checks and mail setup are unchanged.

After uninstall, `hash -r` in the calling Bash shell clears cached command paths; verify removal with `command -v topiko-mail` and `ls -l /usr/local/bin/topiko-mail`.
