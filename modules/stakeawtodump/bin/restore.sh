#!/usr/bin/env bash
set -euo pipefail
MOD="$(cd "$(dirname "$0")/.." && pwd)"
CYBRA="$(cd "$MOD/../.." && pwd)"
if [ -n "${1:-}" ]; then
  bash "$CYBRA/bin/cybra_restore_component.sh" "$1"
else
  bash "$CYBRA/bin/cybra_restore_component.sh" all
fi
