# Changelog

## 0.1.1 - Dependency setup and PTR guidance
- Detect and offer to install missing APT dependencies with explicit interactive consent.
- Keep PTR/forward DNS warnings non-blocking for candidate selection; clarify final hostname verification.
- No change to DNSBL, SMTP probes or saved state format.

## 0.1.0 - Development preview
- IPv4 candidate scanner, PTR/FCrDNS, RDAP and DNSBL controls.
- Optional Spamhaus, user-reported manual confirmation and external inbound port 25 probe; local outbound TCP test.
- Colored CLI, separate action guidance, persistent candidate state.
- Offline unit tests and GitHub Actions workflow.
