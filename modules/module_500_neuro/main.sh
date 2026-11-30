#!/data/data/com.termux/files/usr/bin/bash
set -u
ROOT="${CYBRA_ROOT:-$HOME/CYBRA}"
export CYBRA_ROOT="$ROOT"
NEURO="$ROOT/modules/module_500_neuro/neuro.py"
while :; do
  clear
  printf '\033[36m═══ CYBRA NEURO — AI patch staging ═══\033[0m\n\n'
  python3 "$NEURO" status 2>&1
  printf '\n  1) Створити AI patch у staging\n'
  printf '  2) Передати patch до Parliament\n'
  printf '  3) Перевірити статус\n'
  printf '  4) AI: створити пропозиції пунктів меню + задачі\n'
  printf '  5) Створити нову Python-програму (staging + AutoFix)\n'
  printf '  6) Запустити офлайн-тести NEURO\n'
  printf '  7) Сканувати каталог 500+\n'
  printf '  8) Передати до 10 задач у Task Engine 405 (review)\n'
  printf '  9) Створити програму за ID каталогу (review staging)\n'
  printf '  0) Назад\n'
  read -r -p 'Вибір: ' choice
  case "$choice" in
    1)
      read -r -p 'Опиши задачу: ' task
      read -r -p 'Файли modules/module_*/... (через пробіл): ' files
      if [ -z "$task" ] || [ -z "$files" ]; then
        echo 'Потрібно вказати задачу та файли.'
      else
        # shellcheck disable=SC2206
        read -r -a file_args <<< "$files"
        python3 "$NEURO" generate --task "$task" -- "${file_args[@]}"
      fi
      read -r -p 'Enter…' _
      ;;
    2)
      read -r -p 'PATCH_ID: ' patch_id
      [ -n "$patch_id" ] && python3 "$NEURO" propose "$patch_id"
      read -r -p 'Enter…' _
      ;;
    3)
      python3 "$NEURO" status
      read -r -p 'Enter…' _
      ;;
    4)
      read -r -p 'Ціль для NEURO (які функції/пункти додати): ' goal
      [ -n "$goal" ] && python3 "$NEURO" plan --goal "$goal"
      read -r -p 'Enter…' _
      ;;
    5)
      read -r -p 'Опиши нову програму: ' task
      read -r -p 'Нові Python-файли modules/module_*/...: ' files
      read -r -a file_args <<< "$files"
      if [ -n "$task" ] && [ "${#file_args[@]}" -gt 0 ]; then
        python3 "$NEURO" create --task "$task" -- "${file_args[@]}"
      else
        echo 'Потрібно вказати завдання та файли.'
      fi
      read -r -p 'Enter…' _
      ;;
    6)
      python3 -m unittest discover -s "$ROOT/modules/module_500_neuro" -p test_neuro.py -v
      read -r -p 'Enter…' _
      ;;
    7)
      python3 "$ROOT/modules/module_500_neuro/catalog_queue.py" scan
      read -r -p 'Enter…' _
      ;;
    8)
      read -r -p 'Кількість задач (1–10): ' limit
      python3 "$ROOT/modules/module_500_neuro/catalog_queue.py" export --limit "$limit"
      read -r -p 'Enter…' _
      ;;
    9)
      read -r -p 'ID каталогу (legacy-NNN): ' catalog_id
      read -r -p 'Вимоги до програми: ' requirements
      read -r -p 'Нові Python-файли (через пробіл): ' files
      read -r -a file_args <<< "$files"
      if [ -n "$catalog_id" ] && [ -n "$requirements" ] && [ "${#file_args[@]}" -gt 0 ]; then
        python3 "$ROOT/modules/module_500_neuro/catalog_queue.py" prepare --catalog-id "$catalog_id" --requirements "$requirements" --files "${file_args[@]}" &&
        {
          read -r -p 'Підготувати AI-програму у staging? (yes): ' confirm
          if [ "$confirm" = yes ]; then
            python3 "$ROOT/modules/module_500_neuro/catalog_queue.py" stage --catalog-id "$catalog_id" --requirements "$requirements" --files "${file_args[@]}"
          fi
        }
      fi
      read -r -p 'Enter…' _
      ;;
    0) exit 0 ;;
    *) echo 'Невідомий пункт'; sleep 1 ;;
  esac
done
