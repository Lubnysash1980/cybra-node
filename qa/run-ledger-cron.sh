#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")/.."
export CYBRA_LEDGER_QA_STATE="${CYBRA_LEDGER_QA_STATE:-$HOME/.local/state/cybra-ledger-qa}"
mkdir -p "$CYBRA_LEDGER_QA_STATE"
CYBRA_LEDGER_QA_STATE="$(cd "$CYBRA_LEDGER_QA_STATE" && pwd -P)"
case "$CYBRA_LEDGER_QA_STATE/" in "$(pwd -P)/"*) echo "Evidence must be outside Git" >&2; exit 2;; esac
exec 8>"$CYBRA_LEDGER_QA_STATE/supervisor.lock"
flock -n 8 || { echo "SKIPPED: active supervisor"; exit 0; }
bash qa/run-ledger-local.sh 8>&-
