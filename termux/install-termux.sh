#!/data/data/com.termux/files/usr/bin/bash
# CYBRA Android/Termux installer. Safe: does not delete existing PM2 processes.
set -Eeuo pipefail
ROOT="${CYBRA_HOME:-$HOME/CYBRA}"
BRANCH="${CYBRA_BRANCH:-feature/cybra-readonly-contract-catalog-20261128}"
BIN="$ROOT/termux"
BOOT="$HOME/.termux/boot"
say(){ printf '\n[CYBRA] %s\n' "$*"; }
die(){ say "ERROR: $*"; exit 1; }
[ -d "$ROOT/.git" ] || die "Clone the repository into $ROOT first."
command -v git >/dev/null || die "Install git: pkg install git"
command -v node >/dev/null || die "Install Node.js: pkg install nodejs"
command -v npm >/dev/null || die "npm missing"
command -v pm2 >/dev/null || { say "Installing PM2"; npm install -g pm2; }
[ -f "$BIN/cybra-sync.sh" ] || die "Missing $BIN/cybra-sync.sh; update repository first."
chmod +x "$BIN/"*.sh
mkdir -p "$ROOT/logs" "$ROOT/backups" "$BOOT"
# Create/update only the CYBRA boot hook; preserve other boot hooks.
cat > "$BOOT/cybra" <<'BOOTEOF'
#!/data/data/com.termux/files/usr/bin/bash
# Termux:Boot hook — restore the saved PM2 process list after Android boot.
export HOME="${HOME:-/data/data/com.termux/files/home}"
export PATH="/data/data/com.termux/files/usr/bin:$PATH"
ROOT="${CYBRA_HOME:-$HOME/CYBRA}"
sleep 10
if command -v pm2 >/dev/null 2>&1; then
  pm2 resurrect >> "$ROOT/logs/termux-boot.log" 2>&1
  pm2 start "$ROOT/termux/cybra-autoupdate-loop.sh" --name cybra-github-sync --interpreter bash --update-env 2>/dev/null || true
  pm2 save >> "$ROOT/logs/termux-boot.log" 2>&1
fi
BOOTEOF
chmod 700 "$BOOT/cybra"
# Register updater under PM2, start local catalog web panel, persist state.
pm2 delete cybra-github-sync >/dev/null 2>&1 || true
pm2 start "$BIN/cybra-autoupdate-loop.sh" --name cybra-github-sync --interpreter bash --update-env
if [ -d "$ROOT/catalog" ]; then
  pm2 delete cybra-web >/dev/null 2>&1 || true
  pm2 start "$(command -v python3 || command -v python)" --name cybra-web --interpreter none -- -m http.server 8787 --bind 127.0.0.1 --directory "$ROOT/catalog"
fi
pm2 save
say "Installed. PM2 state saved. Local catalog: http://127.0.0.1:8787"
say "For Android boot autostart, install and launch the separate Termux:Boot app once."
say "Then run: bash $BIN/cybra-sync.sh"
say "Status: pm2 status | logs: pm2 logs cybra-github-sync"
