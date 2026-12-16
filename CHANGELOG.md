# Changelog

## 0.2.3 - Extended IPv4 reputation checks
- Add DroneBL and UCEPROTECT Levels 1–3 DNSBL checks with validated controls.
- Treat broad network listings as warnings and unknown supplemental sources as incomplete.
- Display automatic results before manual lookup links and record individual user-reported results.
- Add separated terminal sections and in-session manual review/correction.
- Preserve domain verification, reset, uninstall, update and rollback.

## 0.2.2 - Reset and uninstall
- Add confirmed offline reset of IP/domain setup state.
- Add confirmed uninstall of the managed server checkout with keep/delete settings choices.
- Refuse unsafe paths, unmanaged CLI files and local checkout changes.
- Add maintenance command completion and fix the interactive domain unit-test hang.

## 0.2.1 - Interactive checks and global CLI
- Clarify manual Spamhaus IP/domain review with explicit numbered choices and input validation.
- Add in-session retry, defer, manual-answer correction and cancel without saving for unresolved checks.
- Add opt-in global `topiko-mail` launcher and dynamic Bash completion, with compatibility for earlier release rollback.
- Preserve saved candidates, update behavior, existing flags and bilingual documentation.

## 0.2.0 - Domain verification
- Add read-only domain registration and DNS checks tied to a saved IPv4 candidate.
- Add manual Spamhaus domain review and authorized DBL opt-in with control queries.
- Show mail A record guidance, existing DNS policies and migration warnings.
- Save domain state separately; preserve existing IP state, update and rollback behavior.
- Add domain tests and bilingual documentation.

## 0.1.2 - GitHub updates and rollback
- Check version tags on interactive startup, with explicit update confirmation.
- Download and verify the selected tag, preserve local state, and support one-step rollback.
- Keep English-only source and terminal UI, with separate Persian documentation.
- Offer Git installation for update commands if missing.

## 0.1.1 - Dependency setup and PTR guidance
- Detect and offer to install missing APT dependencies with explicit interactive consent.
- Keep PTR/forward DNS warnings non-blocking for candidate selection; clarify final hostname verification.
- No change to DNSBL, SMTP probes or saved state format.

## 0.1.0 - Development preview
- IPv4 candidate scanner, PTR/FCrDNS, RDAP and DNSBL controls.
- Optional Spamhaus, user-reported manual confirmation and external inbound port 25 probe; local outbound TCP test.
- Colored CLI, separate action guidance, persistent candidate state.
- Offline unit tests and GitHub Actions workflow.
