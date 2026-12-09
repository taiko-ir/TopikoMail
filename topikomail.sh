#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if ! command -v python3 >/dev/null 2>&1; then
  printf '\n[ ACTION REQUIRED ] Install Python 3 first:\n  sudo apt update && sudo apt install -y python3\n\n' >&2
  exit 2
fi
exec python3 -m topikomail "$@"
