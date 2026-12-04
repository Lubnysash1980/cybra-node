#!/data/data/com.termux/files/usr/bin/bash
# Long-running loop; PM2 supervises this process.
set -u
ROOT="${CYBRA_HOME:-$HOME/CYBRA}"
INTERVAL="${CYBRA_UPDATE_INTERVAL:-900}"
SYNC="$ROOT/termux/cybra-sync.sh"
mkdir -p "$ROOT/logs"
while true; do
  if [ -x "$SYNC" ]; then
    "$SYNC" || printf '[%s] sync returned non-zero\n' "$(date -u +%FT%TZ)" >> "$ROOT/logs/github-sync-loop.log"
  else
    printf '[%s] missing updater: %s\n' "$(date -u +%FT%TZ)" "$SYNC" >> "$ROOT/logs/github-sync-loop.log"
  fi
  sleep "$INTERVAL"
done
