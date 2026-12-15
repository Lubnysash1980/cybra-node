#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")/.."
export CYBRA_LEDGER_QA_STATE="${CYBRA_LEDGER_QA_STATE:-$HOME/.local/state/cybra-ledger-qa}"
mkdir -p "$CYBRA_LEDGER_QA_STATE"
CYBRA_LEDGER_QA_STATE="$(cd "$CYBRA_LEDGER_QA_STATE" && pwd -P)"
case "$CYBRA_LEDGER_QA_STATE/" in "$(pwd -P)/"*) echo "Evidence must be outside Git" >&2; exit 2;; esac
exec 8>"$CYBRA_LEDGER_QA_STATE/supervisor.lock"
flock -n 8 || exit 75
while true; do
  bash qa/run-ledger-local.sh 8>&- || printf 'Ledger QA nonzero: %s\n' "$(date -u +%FT%TZ)" >&2
  sleep 600 8>&-
done
