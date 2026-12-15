#!/usr/bin/env bash
# Local CYBRA Actions: offline Ledger acceptance suite, not a production release.
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")/.."
root="$(git rev-parse --show-toplevel)"
cd "$root"
state="${CYBRA_LEDGER_QA_STATE:-$HOME/.local/state/cybra-ledger-qa}"
mkdir -p "$state"
state="$(cd "$state" && pwd -P)"
case "$state/" in "$(pwd -P)/"*) echo "Evidence must be outside Git" >&2; exit 2;; esac
exec 9>"$state/qa.lock"
flock -n 9 || { echo "Ledger QA busy" >&2; exit 75; }
[[ -z "$(git status --porcelain --untracked-files=normal)" ]] || { echo "Clean checkout required" >&2; exit 2; }
sha="$(git rev-parse HEAD)"
run="$(mktemp -d "$state/run.XXXXXXXX")"
sandbox="$(mktemp -d)"
trap 'rm -rf -- "$sandbox"' EXIT
mkdir -p "$sandbox/home" "$sandbox/tmp"
rc=0
checks=0
failed=0
# Explicit allowlist; no bank API, live wallet, PM2 mutation or production restore.
# Retain only the host runtime variables needed by Android/Termux.
# In particular, termux-exec is needed for Android app-data executables.
platform_env=()
if [[ -n "${PREFIX:-}" && "$PREFIX" == /data/*/files/usr ]]; then
  for key in PREFIX LD_PRELOAD LD_LIBRARY_PATH ANDROID_ROOT ANDROID_DATA ANDROID_RUNTIME_ROOT ANDROID_ART_ROOT ANDROID_I18N_ROOT ANDROID_TZDATA_ROOT; do
    if [[ -v "$key" ]]; then platform_env+=("$key=${!key}"); fi
  done
  while IFS= read -r key; do
    case "$key" in TERMUX__*|TERMUX_EXEC__*) platform_env+=("$key=${!key}");; esac
  done < <(compgen -e)
fi
check() {
  checks=$((checks + 1))
  printf '\n>>> %s\n' "$*" >>"$run/test.log"
  local result=0
  env -i "${platform_env[@]}" PATH="$PATH" HOME="$sandbox/home" TMPDIR="$sandbox/tmp" PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 LC_ALL=C timeout 180 "$@" 9>&- >>"$run/test.log" 2>&1 || result=$?
  printf 'exit=%s\n' "$result" >>"$run/test.log"
  if (( result != 0 )); then rc=1; failed=$((failed + 1)); fi
}
check bash -n qa/run-ledger-cron.sh
check bash -n qa/run-ledger-loop.sh
check bash -n modules/stakeawtodump/bin/dump.sh
check bash -n bin/cybra_restore_component.sh
check bash -n bin/cybra_autorestore.sh
check bash -n modules/stakeawtodump/bin/restore.sh
check python3 qa/board_ledger_reconcile.py --self-test
check python3 qa/synthetic_board_export.py --self-test
for name in test_synthetic_dump_roundtrip test_stake_dump_interface test_dump_integrity test_stake_dump_restore_dispatch test_autorestore_runtime_guard test_stake_dump_failure_propagation test_ledger_payment_contract_spec test_ledger_sdk_smart_dump_integrity test_ledger_v1_mapping test_hub_actions_status; do
  check python3 -m unittest "qa.$name" -v
done
if [[ "$(git rev-parse HEAD)" != "$sha" || -n "$(git status --porcelain --untracked-files=normal)" ]]; then
  echo "Checkout changed during execution" >>"$run/test.log"; rc=1
fi
printf 'schema=1\nmodule=CYBRA-Ledger\ncommit=%s\nexit_code=%s\nchecks=%s\nfailed_checks=%s\nscope=offline-synthetic-and-contract\nproduction_ready=false\ngolden_smart_dump=NOT_PROMOTED\n' "$sha" "$rc" "$checks" "$failed" >"$run/manifest"
(cd "$run" && sha256sum manifest test.log > SHA256SUMS.tmp && mv -- SHA256SUMS.tmp SHA256SUMS)
# Keep at most 50 completed, checksum-verified evidence directories.
# Incomplete or damaged evidence is preserved for diagnosis.
python3 - "$state" <<'PY'
import hashlib
import pathlib
import shutil
import sys

state = pathlib.Path(sys.argv[1])
completed = []
for run in state.glob("run.*"):
    if run.is_symlink() or not run.is_dir():
        continue
    marker = run / "SHA256SUMS"
    try:
        paths = [run / name for name in ("manifest", "test.log", "SHA256SUMS")]
        if any(p.is_symlink() or not p.is_file() for p in paths):
            continue
        expected = "".join(
            hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name + "\n"
            for p in paths[:2]
        )
        if marker.read_text(encoding="ascii") == expected:
            completed.append((marker.stat().st_mtime_ns, run))
    except (OSError, UnicodeError):
        continue
for _, old in sorted(completed, reverse=True)[50:]:
    shutil.rmtree(old)
PY
printf 'Ledger QA exit=%s evidence=%s\n' "$rc" "$run"
exit "$rc"
