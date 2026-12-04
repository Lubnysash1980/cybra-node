#!/usr/bin/env bash

cd -- "$(dirname -- "$0")/../.." || exit 1
if ! command -v node >/dev/null 2>&1 || ! node -e 'process.exit(Number(process.versions.node.split(".")[0]) >= 22 ? 0 : 1)' >/dev/null 2>&1; then
  printf '%s\n' 'Для CYBRA Chat потрібен Node.js 22 або новіший.' >&2
  exit 1
fi
printf 'CYBRA Chat: http://127.0.0.1:%s\n' "${CYBRA_CHAT_PORT:-8790}"
printf '%s\n' 'Відкрийте адресу у браузері. Для зупинки натисніть Ctrl+C.'
exec node chat/server.cjs
