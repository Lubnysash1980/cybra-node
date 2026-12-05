# Oracle Cloud: автоматичний запуск CYBRA без Termux

Підготовлено GitHub Actions → SSH → Oracle Ubuntu VM → systemd user service.
Це **staging**, не публічний запуск: CYBRA Web слухає лише 127.0.0.1:8765.
Відкривати 8765 в OCI Security List/NSG або UFW **не потрібно**.

## Одноразова підготовка Oracle

1. Створіть Ubuntu VM, отримайте її реальну публічну IP-адресу та користувача SSH (зазвичай ubuntu або opc).
2. На VM установіть git, python3, systemd; переконайтеся, що користувач може виконувати `systemctl --user`.
3. Для роботи після перезавантаження адміністратор VM один раз виконує
   `sudo loginctl enable-linger <ssh-user>`.
4. У GitHub створіть Environment `oracle-staging` із необхідними правилами доступу.
   Налаштуйте **environment secrets**:
   - `CYBRA_ORACLE_HOST` — реальна IP-адреса або DNS Oracle VM;
   - `CYBRA_ORACLE_USER` — SSH користувач VM;
   - `CYBRA_ORACLE_SSH_KEY` — приватний SSH ключ **лише для деплою**, не гаманець;
   - `CYBRA_ORACLE_KNOWN_HOSTS` — заздалегідь **перевірений** запис SSH host key сервера.
   Публічний ключ деплою має бути в `~/.ssh/authorized_keys` користувача VM.
   Не отримуйте host key без перевірки його відбитка.
5. Workflow `CYBRA Oracle deployment (after successful CI)` запускається після успішного
   `CYBRA ecosystem integration checks` для інтеграційної гілки.
   **GitHub workflow_run зазвичай потребує, щоб workflow-файл існував у default branch**;
   перед автоматичним запуском потрібно переглянути та перенести workflow у main.
   Якщо CI неуспішний, деплой не запускається.

## Перевірка

На VM: `systemctl --user status cybra-web.service` та
`curl -fsS http://127.0.0.1:8765/health`.

Служба автоматично перезапускається після падіння. Файл
`~/.config/cybra/web.env` генерується один раз, з правами 0600;
не записуйте його в Git і не надсилайте ключ у чат.

Дані SQLite: `~/cybra-deploy/data/`. Для production потрібні резервне
копіювання, автентифікація користувачів, HTTPS reverse proxy, обмеження
доступу, моніторинг і перевірка безпеки. Наразі розгортається лише
CYBRA Web (Ads + Clip); Taxi/Chat не ввімкнені в Oracle service.
