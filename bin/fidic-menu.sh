#!/data/data/com.termux/files/usr/bin/bash
set -u
ROOT="${CYBRA_ROOT:-$HOME/CYBRA}"
export CYBRA_ROOT="$ROOT"
while true; do
    printf '\n160. FIDIC — локальні чернетки\n1) Створити чернетку\n2) Перевірити структуру\n0) Назад\n'
    read -r -p 'Вибір: ' choice || exit 0
    case "$choice" in
      1|2)
        read -r -p 'ID контракту: ' cid || exit 0
        action=validate
        if [ "$choice" = 1 ]; then action=create; fi
        python3 "$ROOT/bin/fidic-engine.py" "$action" -- "$cid"
        ;;
      0) exit 0 ;;
      *) echo 'Невідомий пункт' ;;
    esac
done
