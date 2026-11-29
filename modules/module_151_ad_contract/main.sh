#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
ROOT="${CYBRA_ROOT:-$HOME/CYBRA}"
exec python3 "$ROOT/modules/module_151_ad_contract/main.py"
