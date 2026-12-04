#!/data/data/com.termux/files/usr/bin/bash
# CYBRA Android/Termux installer. Safe: does not delete existing PM2 processes.
set -Eeuo pipefail
ROOT="${CYBRA_HOME:-$HOME/CYBRA}"
BRANCH="${CYBRA_BRANCH:-feature/cybra-readonly-contract-catalog-20261128}"
BIN="$ROOT/termux"
BOOT="$HOME/.termux/boot"
say(){ printf '\n[CYBRA] %s\n' "$*"; }
die(){ say "ERROR: $*"; exit 1; }

command -v git >/dev/null || die "Install git: pkg install git"
git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1 || die "Not a Git checkout: $ROOT"
command -v node >/dev/null || die "Install Node.js: pkg install nodejs"
command -v npm >/dev/null || die "npm missing"
command -v pm2 >/dev/null || { say "Installing PM2"; npm install -g pm2; }
[ -f "$BIN/cybra-sync.sh" ] || die "Missing $BIN/cybra-sync.sh; update repository first."
chmod +x "$BIN/"*.sh
mkdir -p "$ROOT/logs" "$ROOT/backups" "$BOOT"

# Write the absolute checkout path into the boot hook; CYBRA_HOME from the
# one-time installer command is not guaranteed to exist after Android reboot.
{
  printf '%s\n' '#!/data/data/com.termux/files/usr/bin/bash'
  printf '%s\n' '# Termux:Boot hook — restore the saved PM2 process list.'
  printf 'export HOME=%q\n' "$HOME"
  printf 'export PATH=%q\n' "/data/data/com.termux/files/usr/bin:$PATH"
  printf 'ROOT=%q\n' "$ROOT"
  printf 'export CYBRA_HOME=%q\\n' "$ROOT"
  printf 'export CYBRA_BRANCH=%q\\n' "$BRANCH"
  cat <<'BOOTEOF'
sleep 10
mkdir -p "$ROOT/logs"
if command -v pm2 >/dev/null 2>&1; then
  pm2 resurrect >> "$ROOT/logs/termux-boot.log" 2>&1
  pm2 start "$ROOT/termux/cybra-autoupdate-loop.sh" --name cybra-github-sync --interpreter bash --update-env 2>/dev/null || true
  pm2 save >> "$ROOT/logs/termux-boot.log" 2>&1
fi
BOOTEOF
} > "$BOOT/cybra"
chmod 700 "$BOOT/cybra"

say "Registering GitHub updater in PM2"
pm2 delete cybra-github-sync >/dev/null 2>&1 || true
CYBRA_HOME="$ROOT" CYBRA_BRANCH="$BRANCH" pm2 start "$BIN/cybra-autoupdate-loop.sh" --name cybra-github-sync --interpreter bash --update-env
if [ -d "$ROOT/catalog" ]; then
  command -v python3 >/dev/null 2>&1 || command -v python >/dev/null 2>&1 || die "Install Python: pkg install python"
  pm2 delete cybra-web >/dev/null 2>&1 || true
  PYTHON_BIN="$(command -v python3 || command -v python)"
  pm2 start "$PYTHON_BIN" --name cybra-web --interpreter none -- -m http.server 8787 --bind 127.0.0.1 --directory "$ROOT/catalog"
fi
pm2 save
say "Installed. Existing PM2 processes were not deleted."
say "Local catalog: http://127.0.0.1:8787"
say "Boot hook: $BOOT/cybra"
say "For Android boot autostart, install and launch Termux:Boot once."
say "Open the menu with: bash $BIN/cybra-menu.sh"
say "Status: pm2 status | updater logs: pm2 logs cybra-github-sync"
