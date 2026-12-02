#!/usr/bin/env bash
set -euo pipefail
umask 077
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

mode=${1:-}
case "$mode" in
  '') ;;
  --demo) ;;
  *) printf '%s\n' 'Запуск: bash start-termux.sh [--demo]' >&2; exit 2 ;;
esac


if ! command -v node >/dev/null || ! node -e "require('node:sqlite').DatabaseSync" >/dev/null 2>&1; then
  if ! command -v pkg >/dev/null; then
    printf '%s\n' 'Потрібен Node.js із підтримкою node:sqlite.' >&2
    exit 1
  fi
  pkg install -y nodejs-lts
  node -e "require('node:sqlite').DatabaseSync" || exit 1
fi


export HOST=127.0.0.1
export PORT=3715
unset CYBRA_TAXI_TLS_KEY CYBRA_TAXI_TLS_CERT
if [[ $mode == --demo ]]; then
  export CYBRA_TAXI_DEMO=1
  demo_dir="${CYBRA_TAXI_DEMO_DIR:-$HOME/.cybra-taxi-demo}"
  mkdir -p -- "$demo_dir"
  chmod 700 -- "$demo_dir"
  export CYBRA_TAXI_DB="$demo_dir/taxi.sqlite"
  keys="$demo_dir/keys.json"
  if ! mkdir -- "$demo_dir/setup.lock" 2>/dev/null; then
    printf '%s\n' 'Підготовка тестових акаунтів уже виконується.' >&2
    exit 1
  fi
  trap 'rmdir -- "$demo_dir/setup.lock"' EXIT
  if [[ ! -s $keys || ! -f $CYBRA_TAXI_DB ]]; then
    tmp=$(mktemp "$demo_dir/keys.XXXXXXXX")
    if ! node server.mjs demo-accounts > "$tmp"; then
      rm -f -- "$tmp"
      exit 1
    fi
    mv -- "$tmp" "$keys"
  fi
  rmdir -- "$demo_dir/setup.lock"
  trap - EXIT
  node - "$keys" <<'JS'
const keys = JSON.parse(require('node:fs').readFileSync(process.argv[2],'utf8'));
for (const [role,label] of Object.entries({client:'Клієнт',driver:'Водій',admin:'Адмін',owner:'Суперадмін'})) {
  console.log(label + '  http://127.0.0.1:3715/?role=' + role);
  console.log('Ключ  ' + keys[role]);
}
JS
else
  export CYBRA_TAXI_DB="${CYBRA_TAXI_DB:-taxi-web.sqlite}"
fi

printf '\n%s\n' 'CYBRA Taxi  http://127.0.0.1:3715/' 'Для зупинки натисніть Ctrl+C.'
exec node server.mjs
