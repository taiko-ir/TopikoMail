# Bash completion for the TopikoMail command.
_topiko_mail_complete_impl() {
    local cur prev commands flags
    cur=${COMP_WORDS[COMP_CWORD]}
    prev=${COMP_WORDS[COMP_CWORD-1]}
    commands='check domain domain-status status version updates update rollback reset uninstall install-cli help'
    flags='--help --version --file --spamhaus --spamhaus-manual-clear --inbound --select --state --domain-manual --save-domain'
    COMPREPLY=()
    case "$prev" in
        --file|--state) mapfile -t COMPREPLY < <(compgen -f -- "$cur"); return ;;
        --domain-manual) mapfile -t COMPREPLY < <(compgen -W 'clear listed' -- "$cur"); return ;;
        --select|--spamhaus-manual-clear) return ;;
    esac
    if (( COMP_CWORD == 1 )); then
        mapfile -t COMPREPLY < <(compgen -W "$commands --help --version" -- "$cur")
    elif [[ $cur == -* || -z $cur ]]; then
        case "${COMP_WORDS[1]}" in
            check) flags='--help --file --spamhaus --spamhaus-manual-clear --inbound --select --state' ;;
            domain) flags='--help --spamhaus --domain-manual --save-domain --state' ;;
            status|domain-status|reset|uninstall) flags='--help --state' ;;
            *) flags='--help' ;;
        esac
        mapfile -t COMPREPLY < <(compgen -W "$flags" -- "$cur")
    fi
}
