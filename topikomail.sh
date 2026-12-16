#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if [[ ${1:-} == install-cli ]]; then
  shift
  if (( $# )); then printf "Usage: ./topikomail.sh install-cli\n" >&2; exit 2; fi
  exec bash cli/install.sh
fi
case ${1:-} in
  version) shift; set -- --version "$@" ;;
  help) shift; set -- --help "$@" ;;
esac

color() {
  if [[ -t 1 && ! -v NO_COLOR && ${TERM:-dumb} != dumb ]]; then
    printf '\033[%sm%s\033[0m' "$1" "$2"
  else
    printf '%s' "$2"
  fi
}

# Status/help/version need Python only; actual checks need network tools.
need_network=1
need_git=0
for arg in "$@"; do
  case "$arg" in
    updates|update|rollback|uninstall) need_network=0; need_git=1; break ;;
    status|domain-status|reset|--help|-h|--version) need_network=0; break ;;
    check|domain) break ;;
  esac
done
missing=()
command -v python3 >/dev/null 2>&1 || missing+=(python3)
if (( need_git )); then
  command -v git >/dev/null 2>&1 || missing+=(git)
fi
if (( need_network )); then
  command -v dig >/dev/null 2>&1 || missing+=(dnsutils)
  command -v ip >/dev/null 2>&1 || missing+=(iproute2)
fi

if (( ${#missing[@]} )); then
  printf '\n%s\n' "$(color '1;36' '════════════════════════════════════════════════════════════════')"
  printf '%s\n' "$(color '1;36' '  TOPIKOMAIL | DEPENDENCY SETUP')"
  printf '%s\n\n' "$(color '1;36' '════════════════════════════════════════════════════════════════')"
  printf '  %s  %s\n' "$(color '33' '[ MISSING ]')" "${missing[*]}"
  printf '\n%s\n' "$(color '33' '  ┌─ ACTION REQUIRED')"
  printf '  │ Only missing dependencies will be requested through APT.\n'
  prefix=()
  if (( EUID != 0 )); then prefix=(sudo); fi
  printf '  │ %s\n' "$(color '1;32' "\$ ${prefix[*]:+${prefix[*]} }apt-get update")"
  printf '  │ %s\n' "$(color '1;32' "\$ ${prefix[*]:+${prefix[*]} }apt-get install -y ${missing[*]}")"
  printf '%s\n' "$(color '33' '  └────────────────────────────────────────────────')"
  if ! command -v apt-get >/dev/null 2>&1; then
    printf '  APT unavailable. Install the missing tools using your system package manager.\n' >&2
    exit 2
  fi
  if (( EUID != 0 )) && ! command -v sudo >/dev/null 2>&1; then
    printf '  sudo unavailable. Run as root or install dependencies manually.\n' >&2
    exit 2
  fi
  if [[ ! -t 0 ]]; then
    printf '  Interactive confirmation required. Run in a terminal or install manually.\n' >&2
    exit 2
  fi
  read -r -p '  Install missing dependencies now? [y/N]: ' answer || exit 2
  case "$answer" in
    y|Y|yes|YES|Yes) ;;
    *) printf '  Installation skipped. No package changes made.\n'; exit 2 ;;
  esac
  if ! "${prefix[@]}" apt-get update || ! "${prefix[@]}" apt-get install -y "${missing[@]}"; then
    printf '  %s\n' "$(color '31' '[ FAIL ] Dependency installation failed. Review APT output and retry.')" >&2
    exit 2
  fi
  command -v python3 >/dev/null 2>&1 || { printf 'Python 3 is still missing.\n' >&2; exit 2; }
  if (( need_network )); then
    command -v dig >/dev/null 2>&1 && command -v ip >/dev/null 2>&1 || { printf 'Network tools are still missing.\n' >&2; exit 2; }
  fi
  if (( need_git )); then
    command -v git >/dev/null 2>&1 || { printf 'Git is still missing.\n' >&2; exit 2; }
  fi
  printf '  %s\n' "$(color '32' '[ PASS ] Dependencies ready. Continuing ...')"
fi
exec python3 -m topikomail "$@"
