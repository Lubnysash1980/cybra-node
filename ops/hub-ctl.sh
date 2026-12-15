#!/usr/bin/env bash
# Owner-controlled CYBRA Hub daemon. Choose one mode: PM2 OR nohup.
set -euo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${CYBRA_HUB_ENV_FILE:-$ROOT/ops/hub-runtime.env}"
PYTHON="${CYBRA_PYTHON:-python3}"
STATE="$ROOT/runtime/hub"
mkdir -p "$STATE"
chmod 700 "$STATE"
usage(){ echo "Usage: bash ops/hub-ctl.sh {once|pm2-start|pm2-stop|nohup-start|nohup-stop|status|verify}" >&2; exit 2; }
[ "$#" -eq 1 ] || usage
case "$1" in
  pm2-start)
    command -v pm2 >/dev/null || { echo "PM2 is not installed" >&2; exit 2; }
    [ ! -f "$STATE/nohup.pid" ] && [ ! -f "$STATE/nohup-panel.pid" ] || { echo "First stop the nohup instance" >&2; exit 2; }
    [ -f "$ENV_FILE" ] || { echo "Create ops/hub-runtime.env from the example (chmod 600)" >&2; exit 2; }
    pm2 start "$ROOT/ops/ecosystem.hub.config.cjs" --only cybra-hub-ledger,cybra-hub-panel
    ;;
  pm2-stop)
    command -v pm2 >/dev/null || exit 2
    pm2 stop cybra-hub-ledger cybra-hub-panel
    ;;
  nohup-start)
    [ -f "$ENV_FILE" ] || { echo "Create ops/hub-runtime.env from the example (chmod 600)" >&2; exit 2; }
    if command -v pm2 >/dev/null && pm2 pid cybra-hub-ledger 2>/dev/null | grep -Eq '^[1-9][0-9]*$'; then
      echo "Stop the PM2 instance before starting nohup" >&2; exit 2
    fi
    if [ -f "$STATE/nohup.pid" ]; then
      old="$(cat "$STATE/nohup.pid")"
      if [[ "$old" =~ ^[1-9][0-9]*$ ]] && kill -0 "$old" 2>/dev/null; then
        echo "nohup already running" >&2; exit 2
      fi
      rm -f "$STATE/nohup.pid"
    fi
    # No unbounded plaintext logs or captured secrets. Status/stack dump
    # are maintained by the supervisor (last 50 hash-linked events).
    nohup "$PYTHON" "$ROOT/ops/cybra_hub_supervisor.py" loop --env-file "$ENV_FILE" --runner nohup >/dev/null 2>&1 &
    echo "$!" > "$STATE/nohup.pid"
    nohup "$PYTHON" "$ROOT/ops/cybra_hub_local_panel.py" --env-file "$ENV_FILE" >/dev/null 2>&1 &
    echo "$!" > "$STATE/nohup-panel.pid"
    echo "CYBRA Hub nohup supervisor and loopback panel launched; inspect status locally."
    ;;
  nohup-stop)
    for pair in "nohup.pid:cybra_hub_supervisor.py" "nohup-panel.pid:cybra_hub_local_panel.py"; do
      file="${pair%%:*}"
      expected="${pair#*:}"
      [ -f "$STATE/$file" ] || continue
      pid="$(cat "$STATE/$file")"
      if [[ "$pid" =~ ^[1-9][0-9]*$ ]] && kill -0 "$pid" 2>/dev/null; then
        command_line="$(ps -p "$pid" -o args= 2>/dev/null || true)"
        case "$command_line" in
          *"$expected"*) kill "$pid";;
          *) echo "Refusing to kill unrelated process" >&2; exit 2;;
        esac
      fi
      rm -f "$STATE/$file"
    done
    ;;
  once|status|verify)
    [ -f "$ENV_FILE" ] || { echo "Create private ops/hub-runtime.env" >&2; exit 2; }
    "$PYTHON" "$ROOT/ops/cybra_hub_supervisor.py" "$1" --env-file "$ENV_FILE"
    ;;
  *) usage;;
esac
