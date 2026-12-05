#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
service="${1:-}"
case "$service" in
  taxi)
    if [[ -f taxi-web/server.mjs ]]; then
      command -v node >/dev/null || { echo "Node.js не встановлено"; exit 1; }
      node -e 'if (+process.versions.node.split(".")[0]<24) process.exit(1)' || { echo "Taxi потребує Node.js 24+"; exit 1; }
      echo "Taxi локально: http://127.0.0.1:${CYBRA_TAXI_PORT:-3715}"
      exec node taxi-web/server.mjs
    fi
    echo "Taxi ще не перенесено до інтеграційної гілки (PR #15)."
    ;;
  chat)
    if [[ -f chat/server.cjs ]]; then
      command -v node >/dev/null || { echo "Node.js не встановлено"; exit 1; }
      node -e 'if (+process.versions.node.split(".")[0]<22) process.exit(1)' || { echo "Chat потребує Node.js 22+"; exit 1; }
      echo "Chat локально: http://127.0.0.1:${CYBRA_CHAT_PORT:-8790}"
      exec node chat/server.cjs
    fi
    echo "Chat ще не перенесено до інтеграційної гілки (PR #13)."
    ;;
  ledger)
    if [[ -f modules/cybra_ledger/journal.py ]]; then
      echo "Ledger: локальний журнал доступний; перевірка цілісності:"
      python3 -c 'import sys; sys.path.insert(0, "modules/cybra_ledger"); from journal import Ledger; import os; print(len(Ledger(os.environ.get("CYBRA_LEDGER_PATH", "data/cybra-ledger.jsonl")).verify()), "записів перевірено")'
    else
      echo "Ledger: реалізацію ще не інтегровано."
    fi
    ;;
  ads)
    if [[ -f modules/cybra_ads/store.py ]]; then
      echo "Дошка: SQLite-сховище оголошень доступне; вебінтерфейс і авторизація ще не інтегровані."
    else
      echo "Дошка: модуль відсутній."
    fi
    ;;
  clip)
    if [[ -f modules/cybra_clip/store.py ]]; then
      echo "CYBRA Clip: стрічка метаданих доступна; завантаження та відтворення відео ще не інтегровані."
    else
      echo "CYBRA Clip: модуль відсутній."
    fi
    ;;
  hab)
    [[ -f modules/cybra_hab/store.py ]] && echo "HAB: модуль є; запуск сервісу не налаштовано." || echo "HAB: очікує інтеграції PR #19."
    ;;
  fix)
    [[ -f modules/smart_dump/map_guard.py ]] && echo "CYBRAFIX: планувальник доступний; автоматичне застосування патчів вимкнено." || echo "CYBRAFIX: очікує інтеграції PR #18."
    ;;
  *) echo "Невідомий сервіс: $service" >&2; exit 2 ;;
esac
