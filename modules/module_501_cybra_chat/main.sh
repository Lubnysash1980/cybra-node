#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="${CYBRA_ROOT:-$(cd "$HERE/../.." && pwd)}"
export CYBRA_ROOT="$ROOT"
exec python3 "$HERE/server.py"
