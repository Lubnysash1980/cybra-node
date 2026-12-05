#!/usr/bin/env bash
# Run on Oracle Ubuntu host via GitHub Actions SSH; never from Termux.
set -euo pipefail
[[ "$(id -u)" -ne 0 ]] || { echo "Run as the deployment user, not root" >&2; exit 1; }
command -v python3 >/dev/null
command -v git >/dev/null
command -v systemctl >/dev/null
# SSH noninteractive sessions may lack the user bus environment.
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
[[ -S "$XDG_RUNTIME_DIR/bus" ]] || { echo "systemd user bus unavailable; enable linger and verify user service" >&2; exit 1; }
: "${CYBRA_DEPLOY_SHA:?Pinned commit required}"
[[ "$CYBRA_DEPLOY_SHA" =~ ^[0-9a-f]{40}$ ]] || exit 2
APP_DIR="$HOME/cybra-deploy"
REPO_URL="https://github.com/Lubnysash1980/cybra-node.git"
mkdir -p "$APP_DIR"
if [[ ! -d "$APP_DIR/.git" ]]; then
  git clone --no-checkout "$REPO_URL" "$APP_DIR"
fi
git -C "$APP_DIR" fetch --depth=1 origin integration/cybra-ecosystem-20261205
[[ "$(git -C "$APP_DIR" rev-parse FETCH_HEAD)" == "$CYBRA_DEPLOY_SHA" ]] || { echo "Branch moved: refusing mismatched commit" >&2; exit 1; }
git -C "$APP_DIR" checkout --detach --force "$CYBRA_DEPLOY_SHA"
# The web gateway binds only 127.0.0.1. Never open its port in OCI security lists.
mkdir -p "$HOME/.config/systemd/user" "$HOME/.config/cybra"
if [[ ! -f "$HOME/.config/cybra/web.env" ]]; then
  umask 077
  python3 - <<'PY' > "$HOME/.config/cybra/web.env"
import secrets
print("CYBRA_WEB_ADMIN_KEY=" + secrets.token_urlsafe(40))
PY
fi
chmod 600 "$HOME/.config/cybra/web.env"
cat > "$HOME/.config/systemd/user/cybra-web.service" <<EOF
[Unit]
Description=CYBRA local web gateway (loopback only)
After=network.target

[Service]
Type=simple
WorkingDirectory=$APP_DIR
EnvironmentFile=%h/.config/cybra/web.env
ExecStart=/usr/bin/python3 $APP_DIR/cybra-web/server.py
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=$APP_DIR/data
PrivateTmp=true

[Install]
WantedBy=default.target
EOF
mkdir -p "$APP_DIR/data"
chmod 700 "$APP_DIR/data"
systemctl --user daemon-reload
systemctl --user enable --now cybra-web.service
systemctl --user restart cybra-web.service
python3 - <<'PY'
import json, time, urllib.request
for _ in range(30):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8765/health", timeout=2) as r:
            if json.load(r).get("status") == "ok":
                print("CYBRA Oracle loopback health OK")
                break
    except Exception:
        time.sleep(1)
else:
    raise SystemExit("CYBRA health check failed")
PY
