#!/usr/bin/env bash
set -euo pipefail
CYBRA="${CYBRA_ROOT:-$HOME/CYBRA}"
case "${1:-all}" in
  all) exec bash "$CYBRA/bin/cybra_autorestore.sh" ;;
  *)   exec bash "$CYBRA/bin/cybra_autorestore.sh" "$1" ;;
esac
