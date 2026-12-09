#!/usr/bin/env bash
set -euo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
launcher=/usr/local/bin/topiko-mail
completion=/etc/bash_completion.d/topiko-mail
marker='# Managed by TopikoMail CLI installer'
paint() {
    if [[ -t 1 && ! -v NO_COLOR && ${TERM:-dumb} != dumb ]]; then
        printf '\033[%sm%s\033[0m' "$1" "$2"
    else
        printf '%s' "$2"
    fi
}
if (( EUID != 0 )); then
    printf 'Run as root: sudo ./topikomail.sh install-cli\n' >&2
    exit 2
fi
# A system-wide command must not point into a user-writable directory.
path=$repo
while :; do
    owner=$(stat -c '%u' -- "$path")
    mode=$(stat -c '%a' -- "$path")
    if [[ $owner != 0 ]] || (( (8#$mode & 8#022) != 0 )); then
        printf 'Unsafe checkout path: %s. Use a root-owned checkout such as /opt/topikomail.\n' "$path" >&2
        exit 2
    fi
    [[ $path == / ]] && break
    path=$(dirname -- "$path")
done
if [[ -n $(find "$repo" -path "$repo/.git" -prune -o \( -type f -o -type d \) \( ! -user root -o -perm /022 \) -print -quit) ]]; then
    printf 'Checkout contains non-root-owned or group/world-writable files. Use a trusted root-owned checkout.\n' >&2
    exit 2
fi
for target in "$launcher" "$completion"; do
    if [[ -L $target ]] || { [[ -e $target ]] && { [[ ! -f $target ]] || ! grep -Fxq -- "$marker" "$target"; }; }; then
        printf 'Refusing to overwrite an unmanaged file: %s\n' "$target" >&2
        exit 2
    fi
done
printf '\n%s\n' "$(paint '1;36' '  TOPIKOMAIL | COMMAND SETUP')"
printf '%s\n  │ Install a global command and Bash completion.\n  │ Launcher: %s\n  │ Completion: %s\n  │ Checkout: %s\n%s\n' "$(paint '33' '  ┌─ ACTION REQUIRED')" "$launcher" "$completion" "$repo" "$(paint '33' '  └────────────────────────────────────────────────')"
if [[ ! -t 0 ]]; then printf 'Interactive confirmation required.\n' >&2; exit 2; fi
read -r -p '  Install global command and completion? [y/N]: ' answer || exit 2
case "$answer" in y|Y|yes|YES|Yes) ;; *) printf '  Setup cancelled.\n'; exit 0;; esac
install -d -m 755 /usr/local/bin /etc/bash_completion.d
# Stage files in the destination directories before replacing managed files.
ltmp=$(mktemp /usr/local/bin/.topiko-mail.XXXXXX)
ctmp=$(mktemp /etc/bash_completion.d/.topiko-mail.XXXXXX)
trap 'rm -f -- "$ltmp" "$ctmp"' EXIT
{
    printf '#!/usr/bin/env bash\n%s\n' "$marker"
    printf 'repo=%q\n' "$repo"
    cat <<'WRAPPER'
export TOPIKOMAIL_CLI=topiko-mail
case "${1:-}" in
    version) shift; set -- --version "$@" ;;
    help) shift; set -- --help "$@" ;;
esac
exec "$repo/topikomail.sh" "$@"
WRAPPER
} > "$ltmp"
{
    printf '%s\n' "$marker"
    printf '_topiko_mail_checkout=%q\n' "$repo"
    cat <<'COMPLETION'
_topiko_mail_complete() {
    if [[ -r $_topiko_mail_checkout/cli/completion.bash ]]; then
        source "$_topiko_mail_checkout/cli/completion.bash"
        _topiko_mail_complete_impl
    else
        # Keep basic completion when rolling back to a release before CLI setup.
        COMPREPLY=()
        if (( COMP_CWORD == 1 )); then
            mapfile -t COMPREPLY < <(compgen -W 'check domain domain-status status version updates update rollback help --help --version' -- "${COMP_WORDS[COMP_CWORD]}")
        fi
    fi
}
complete -F _topiko_mail_complete topiko-mail
COMPLETION
} > "$ctmp"
bash -n "$ltmp" && bash -n "$ctmp"
chmod 755 "$ltmp"; chmod 644 "$ctmp"
mv -fT -- "$ltmp" "$launcher"
mv -fT -- "$ctmp" "$completion"
printf '%s\n' "$(paint '32' '  [ PASS ] Global command and Bash completion installed.')"
printf '%s\n  │ Enable completion in the current Bash session:\n  │ %s\n%s\n' "$(paint '33' '  ┌─ ACTION REQUIRED')" "$(paint '1;32' '$ source /etc/bash_completion.d/topiko-mail')" "$(paint '33' '  └────────────────────────────────────────────────')"
printf '  $ topiko-mail version\n'
if [[ ! -r /usr/share/bash-completion/bash_completion && ! -r /etc/bash_completion ]]; then
    printf '%s\n' "$(paint '33' '  [ INFO ] bash-completion is missing; automatic loading in new sessions may be unavailable.')"
    if command -v apt-get >/dev/null 2>&1; then
        printf '  %s\n' "$(paint '1;32' '$ apt-get update && apt-get install -y bash-completion')"
        read -r -p '  Install bash-completion for future Bash sessions? [y/N]: ' answer || answer=n
        case "$answer" in
            y|Y|yes|YES|Yes)
                if apt-get update && apt-get install -y bash-completion; then
                    printf '%s\n' "$(paint '32' '  [ PASS ] bash-completion installed.')"
                else
                    printf '%s\n' "$(paint '33' '  [ WARN ] Package installation failed. The global command is installed; source the completion file manually.')"
                fi ;;
            *) printf '  Package installation skipped. Source the completion file manually when needed.\n' ;;
        esac
    fi
fi
