#!/data/data/com.termux/files/usr/bin/bash
# CYBRA interactive control menu — safe local operations only.
set -u
SCRIPT_DIR="$(cd -- "$(dirname -- "$0")" && pwd)"
ROOT="${CYBRA_HOME:-$(cd -- "$SCRIPT_DIR/.." && pwd)}"
BIN="$ROOT/termux"
clear_screen(){ printf '\033[2J\033[H'; }
pause(){ printf '\nНатисни Enter, щоб повернутися в меню...'; read -r _; }
while true; do
  clear_screen
  printf '%s\n' '====================================' '          CYBRA CONTROL MENU' '===================================='
  printf 'Каталог: %s\n' "$ROOT"
  printf '%s\n' '' '1) Статус PM2' '2) Синхронізація з GitHub зараз' '3) Відкрити адресу вебпанелі' '4) Останні логи синхронізації' '5) Перевірити Git-гілку та зміни' '6) Перезапустити вебпанель' '0) Вихід' ''
  printf 'Обери пункт: '
  read -r choice || exit 0
  case "$choice" in
    1)
      if command -v pm2 >/dev/null 2>&1; then pm2 status; else echo "PM2 не встановлено."; fi
      pause ;;
    2)
      if [ -x "$BIN/cybra-sync.sh" ]; then CYBRA_HOME="$ROOT" "$BIN/cybra-sync.sh"; else echo "Не знайдено $BIN/cybra-sync.sh"; fi
      pause ;;
    3)
      echo "Вебпанель: http://127.0.0.1:8787"
      if command -v termux-open-url >/dev/null 2>&1; then termux-open-url "http://127.0.0.1:8787"; else echo "Відкрий адресу у браузері Android."; fi
      pause ;;
    4)
      if [ -f "$HOME/.cybra/logs/github-sync.log" ]; then tail -n 60 "$HOME/.cybra/logs/github-sync.log"; elif [ -f "$ROOT/logs/github-sync-loop.log" ]; then tail -n 60 "$ROOT/logs/github-sync-loop.log"; else echo "Логів поки немає."; fi
      pause ;;
    5)
      if git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
        printf 'Гілка: '; git -C "$ROOT" branch --show-current
        printf '\nСтан робочого дерева:\n'; git -C "$ROOT" status --short
        printf '\nОстанній коміт:\n'; git -C "$ROOT" log -1 --oneline
      else echo "Не знайдено Git checkout: $ROOT"; fi
      pause ;;
    6)
      if command -v pm2 >/dev/null 2>&1 && pm2 describe cybra-web >/dev/null 2>&1; then pm2 restart cybra-web; else echo "cybra-web ще не встановлено. Спочатку запусти інсталятор."; fi
      pause ;;
    0) exit 0 ;;
    *) echo "Невідомий пункт."; pause ;;
  esac
done
