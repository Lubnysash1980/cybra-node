#!/data/data/com.termux/files/usr/bin/bash
# CYBRA read-only runtime inventory. Does not modify files, PM2, services, wallets, or chains.
set +e
ROOT="${CYBRA_ROOT:-$HOME/CYBRA}"
printf '\n===== CYBRA READ-ONLY MAP =====\n'
printf 'TIME: '; date -Is 2>/dev/null || date
printf 'ROOT: %s\n' "$ROOT"
printf 'HOST: '; uname -srm 2>/dev/null
printf '\n===== TOOL VERSIONS =====\n'
for cmd in git node npm python python3 pm2 redis-cli; do
  if command -v "$cmd" >/dev/null 2>&1; then
    printf '%-10s %s\n' "$cmd" "$(command -v "$cmd")"
  else
    printf '%-10s MISSING\n' "$cmd"
  fi
done
printf '\n===== REPOSITORY =====\n'
if [ -d "$ROOT/.git" ]; then
  git -C "$ROOT" branch --show-current
  printf 'HEAD: '; git -C "$ROOT" rev-parse --short HEAD
  git -C "$ROOT" status --short --branch
else
  echo 'GIT_REPOSITORY_NOT_FOUND'
fi
if [ ! -d "$ROOT" ]; then
  echo 'CYBRA_ROOT_NOT_FOUND'
  exit 0
fi
printf '\n===== TOP-LEVEL DIRECTORIES =====\n'
find "$ROOT" -mindepth 1 -maxdepth 1 -type d \
  ! -name .git ! -name node_modules ! -name '*BACKUP*' -printf '%f/\n' 2>/dev/null | sort | head -80
printf '\n===== MODULE INVENTORY =====\n'
if [ -d "$ROOT/modules" ]; then
  printf 'MODULE_DIR_COUNT: '
  find "$ROOT/modules" -mindepth 1 -maxdepth 1 -type d | wc -l
  find "$ROOT/modules" -mindepth 1 -maxdepth 1 -type d -printf '%f/\n' 2>/dev/null | sort | head -160
else
  echo 'MODULES_DIRECTORY_MISSING'
fi
printf '\n===== MAPPING / TAXI CANDIDATE PATHS (NAMES ONLY) =====\n'
find "$ROOT" \
  \( -path "$ROOT/.git" -o -path '*/node_modules' -o -path '*/.venv' -o -path '*/vendor' -o -path '*/backups' \) -prune -o \
  -type f \( -iname '*map*' -o -iname '*geo*' -o -iname '*taxi*' -o -iname '*route*' -o -iname '*driver*' -o -iname '*ride*' \) -print 2>/dev/null | sed "s#^$ROOT/##" | head -160
printf '\n===== SOLIDITY SOURCE PATHS =====\n'
find "$ROOT" \( -path "$ROOT/.git" -o -path '*/node_modules' -o -path '*/vendor' \) -prune -o -type f -name '*.sol' -print 2>/dev/null | sed "s#^$ROOT/##" | sort | head -200
printf '\n===== TEST / HEALTH FILE PRESENCE (NO CONTENTS) =====\n'
find "$ROOT" \( -path "$ROOT/.git" -o -path '*/node_modules' \) -prune -o -type f \( -iname '*test*' -o -iname '*health*' -o -iname '*manifest*' \) -print 2>/dev/null | sed "s#^$ROOT/##" | sort | head -120
printf '\n===== PM2 PROCESS SUMMARY =====\n'
if command -v pm2 >/dev/null 2>&1; then
  pm2 ls --no-color 2>&1
else
  echo 'PM2_NOT_INSTALLED'
fi
printf '\n===== END — READ ONLY =====\n'
echo 'Do not send .env files, tokens, private keys, seed phrases, full PM2 jlist, or wallet data.'
