# CYBRA Trading Node V95 · окремі Bot Pool / Ledger Pool (TEST only)

**TESTED local candidate, draft. MAIN, реальні угоди та фінансовий постинг заблоковані.** Залежність: Node 22+ (24 рекомендовано), лише стандартні модулі. Python 3 із SQLite для окремого Fix Binary Smart Dump. Немає встановлення пакетів, запуску PM2/cron/nohup, читання API ключів чи мережевих запитів.

## Меню та отримання JSON

У корені репозиторію:

    node qa/trading-pool-v95/menu.mjs
    node qa/trading-pool-v95/menu.mjs --init
    node qa/trading-pool-v95/menu.mjs --demo
    node qa/trading-pool-v95/menu.mjs --report journal.json
    node qa/trading-pool-v95/menu.mjs --export journal.json

Команда --export створює точний веб-пакет {"journal": ..., "receipt": ...}. Решта операцій виводять новий JSON журналу, а не змінюють файл. Для збереження скопіюйте вивід у новий файл; не перенаправляйте в існуючий вхідний файл.

TEST операції з явним синтетичним статусом контролера:

    node qa/trading-pool-v95/menu.mjs --close journal.json session-a 8283 PASS
    node qa/trading-pool-v95/menu.mjs --close journal.json session-b 2001 FAIL
    node qa/trading-pool-v95/menu.mjs --recover journal.json recover-b session-b PASS
    node qa/trading-pool-v95/menu.mjs --sync journal.json sync-a session-a PASS

У кожному прикладі використовуйте наступний окремий файл після попереднього результату. PASS, FAIL та MISSING — лише моделювання контролера, не дозвіл до біржі. Числа — цілі мінорні QA-одиниці, не реальна валюта. З чистого позитивного результату вже закритої тестової сесії пул одержує половину, округлену вниз до цілої мінорної одиниці, трейдер — решту. За збитку пул 0. При FAIL/MISSING/некоректній квитанції половина умовно лишається EXCHANGE_HOLD_QA; лише окрема успішна TEST recovery-квитанція переносить її в BOT_POOL_QA. Далі окремий TEST sync переводить її до LEDGER_POOL_QA. Це **бухгалтерська модель**, не фактичне переміщення коштів, не баланс чи гарантія біржі. Немає виведення в MAIN.

## Сусідні перевірки

    node --test qa/trading-pool-v95/tests.mjs
    node qa/trading-pool-v95/verify.mjs journal.json receipt.json
    node qa/trading-pool-v95/real-readonly.mjs journal.json
    node qa/trading-pool-v95/main.mjs
    node qa/trading-pool-v95/verify-main.mjs
    node qa/trading-pool-v95/sync.mjs local.json incoming.json
    python -B qa/trading-pool-v95/fix-fixture.py
    python -B ledger/base/verify_autofix.py

verify.mjs, real-readonly.mjs, menu.mjs, sync.mjs приймають голий журнал або точний веб-пакет з квитанцією. SHA-256 підтверджує цілісність, але не підпис пристрою або особи. Reconciliation приймає лише однаковий префікс хеш-ланцюга. Розбіжність → HOLD, зберегти local журнал, не переписувати. --export не містить секретів.

Реальний read-only скрипт перевіряє фактичну локальну версію Node, платформу, архітектуру, криптографію та наявність конфліктних runtime-перевизначень. Він не читає значення змінних секретів; фізичний пристрій, біржова сесія, баланси та контролер платежів позначені UNVERIFIED. За конфлікту NODE_OPTIONS, NODE_PATH, LD_PRELOAD тощо статус BLOCKED; сам процес не виправляє середовище. Перевірте власне встановлення Node та запустіть у чистому середовищі; не змінюйте системні налаштування автоматично.

main.mjs завжди BLOCKED (код завершення 3), verify-main.mjs перевіряє саме недоступність MAIN. Не плутати PASS від цієї перевірки з готовністю реальної торгівлі.

fix-fixture.py використовує точні оригінальні MIT-ліцензовані CYBRAFIX Binary Fix/Smart Dump та NEURO (пін Git blob) у тимчасовій папці; відтворює лише синтетичне пошкодження, перевіряє SHA і нову копію, не приймає шлях до власницьких даних. Не перезаписує джерело, пошкоджений файл або live-джерело. Живий ремонт, NEURO source patch, production Golden Dump і незалежні verdicts не виконані.

## Мапінг і межі

Див. mapping.json та evidence.json. Це додатковий TEST-контур біля існуючих V94 PIN-файлів, без змін старих сценаріїв. Не замінює SQLite Ledger, повний бот, платіжні системи, API бірж або фізичний Ledger. Canonical 50 сценаріїв не заявлено закритими. Перед будь-якою реальністю потрібні незалежні QA/IT/OPS/Safety, підтверджений контролер, реальний read-only provider evidence, окрема transaction authorization та actual MAIN перевірка після дозволеного merge. Цей PR нічого не активує.
