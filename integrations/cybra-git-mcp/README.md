# CYBRA Git MCP

Незалежний MCP-конектор до публічного репозиторію `Lubnysash1980/cybra-node`.
Три read-only інструменти: node_status, recent_commits, workflow_status.
Немає GitHub токенів, доступу до файлів ноди, приватних репозиторіїв, логів, гаманців чи команд оболонки. GitHub має ліміти для неавторизованих API-запитів.

## Запуск і тести
Python 3.11+; з цього каталогу:
```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
python server.py
```
Локальний MCP endpoint: http://127.0.0.1:8765/mcp. Не відкривайте порт ноди напряму в Інтернет.
Для підключення до ChatGPT потрібен доступний HTTPS MCP endpoint або підтримуваний Secure MCP Tunnel. Розгортання, TLS, контроль доступу та реєстрація виконуються окремо. За наявності функції Add custom MCP server у ChatGPT задайте назву CYBRA Git та адресу розгорнутого MCP. Не передавайте секрети у чат. Не вмикайте публічний доступ до приватних даних.

Документація: https://developers.openai.com/plugins/deploy/connect-chatgpt
`CYBRA_MCP_TRANSPORT=stdio python server.py` — локальний транспорт для тестів та MCP-клієнтів.
