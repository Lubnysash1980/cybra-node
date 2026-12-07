# CYBRA Git — синхронізація GitHub → MCP → ChatGPT

CI створює cybra-git-source.zip після успішних тестів. sync-manifest.json містить точний Git SHA та контрольні суми вихідних файлів. Це пакет джерел, а не інстальований плагін.

Сервер залишається на localhost і працює лише з публічними даними репозиторію. Не відкривати порт ноди напряму. Підтримуваний HTTPS-хостинг або Secure MCP Tunnel налаштовується власником окремо. Не зберігати токени в Git.

Для ChatGPT Sites: відкрийте власний Site, попросіть додати MCP-інструменти CYBRA Git за цим пакетом, збережіть обмеження read-only і перевірте три інструменти. Опублікуйте Site та встановіть плагін з його картки. Після змін повторно опублікуйте Site. Якщо дозволено custom MCP, можна підключити HTTPS endpoint /mcp або підтримуваний Secure MCP Tunnel замість Sites.

Офіційні інструкції:
- https://help.openai.com/en/articles/20001547-hosting-a-plugin-with-chatgpt-sites
- https://developers.openai.com/plugins/deploy/connect-chatgpt

Критерії завершення: CI success, HTTP discovery success, встановлення плагіна власником, реальний виклик node_status із ChatGPT. До останніх двох перевірок не вважати ChatGPT синхронізованим.
