#!/usr/bin/env python3
"""CYBRA static site builder: deterministic, offline and fail-closed."""
import argparse
import hashlib
import html
import json
from pathlib import Path

PRIMARY = "https://cybra-private.outstandingsandpiper4.chatgpt.site/"
BOARD = "https://misto-doshka-ua.outstandingsandpiper4.chatgpt.site/"
ROUTES = {"ledger": "Ledger", "hub": "CYBRA Hub", "ads": "Дошка оголошень",
          "taxi": "CYBRA Taxi", "chat": "CYBRA Chat", "clip": "CYBRA Clip",
          "delivery": "Доставка", "contracts": "Контракти"}

def ledger_panel(status_path: Path | None) -> str:
    """Render a read-only snapshot; never claim a live API connection."""
    state, count = "unavailable", 0
    if status_path is not None:
        try:
            path = Path(status_path)
            if path.is_symlink() or not path.is_file():
                raise ValueError("status unavailable")
            status = json.loads(path.read_text(encoding="utf-8"))
            if (status.get("module") == "ledger"
                    and status.get("state") == "local_integrity_verified"
                    and type(status.get("files_verified")) is int
                    and status["files_verified"] >= 0
                    and status.get("physical_media_verified") is False
                    and status.get("production_api_verified") is False
                    and status.get("operations_enabled") is False):
                state, count = "local_integrity_verified", status["files_verified"]
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    if state == "local_integrity_verified":
        return ("Локальна цілісність Golden Smart Dump підтверджена. "
                "Перевірено файлів: " + str(count) + ". "
                "Фізичні SD/USB та production API не перевірені. Операції вимкнено.")
    return "Ledger: статус сховища недоступний. Статус API: не підключено. Операції вимкнено."


def build(output: Path, *, revision: str, portal: str = "private",
          ledger_status: Path | None = None) -> dict:
    if portal not in ("private", "board"):
        raise ValueError("unsupported portal")
    if not revision or not all(c in "0123456789abcdef" for c in revision.lower()) or len(revision) < 7:
        raise ValueError("revision must be a git hex SHA")
    output = Path(output)
    if output.is_symlink():
        raise ValueError("output symlink rejected")
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("output directory must be empty")
    if portal == "private":
        links = [(label, "#" + key) for key, label in ROUTES.items()]
        links.append(("Дошка (окремий сайт)", "../board/"))
        descriptions = {
            "ledger": html.escape(ledger_panel(ledger_status)),
            "hub": "Інтеграція GitHub — у розробці. Статус перевірок наведено нижче, якщо надані докази.",
            "ads": "Перейти до дошки CYBRA: <a href='../board/'>Дошка оголошень</a>.",
            "taxi": "Замовлення поїздок недоступне: API не підключено.",
            "chat": "Повідомлення недоступні: сервер чату не підключено.",
            "clip": "Публікація відео недоступна: сховище не підключено.",
            "delivery": "Оформлення доставки недоступне: перевізники не підключені.",
            "contracts": "Підписання контрактів недоступне: сервіс не підключено.",
        }
        ledger_features = (
            ("Сховище на пристрої", "Локальне зберігання; керування через сайт ще не підключено."),
            ("SD-карта", "Фізичний носій не перевірений; доступ через сайт вимкнено."),
            ("USB / флешнакопичувач", "Фізичний носій не перевірений; доступ через сайт вимкнено."),
            ("Ledger Pool", "Пул не підключений; залишки та операції недоступні."),
            ("QR-оплата", "Платіжний провайдер не підключений; платежі вимкнено."),
            ("Утримання коштів", "UAH / USD / EUR: escrow та банківські рахунки не підключені; кошти не приймаються."),
            ("Створення Ledger", "Робочий локальний скрипт існує; запуск через сайт не підключено."),
            ("Запис / читання / копіювання", "Локальні runtime-операції існують; сайт не має доступу до носіїв."),
            ("Перенесення між пристроєм, SD та USB", "Потрібні дозволи пристрою, реальний запуск та звірка SHA-256."),
            ("Шифрування AES-GCM", "Окремий runtime-модуль; керування ключами та інтеграція із сайтом не підтверджені."),
            ("Резервна копія та відновлення", "Окремі скрипти існують; відновлення на фізичних носіях не підтверджене."),
            ("NFC-оплата", "Зчитувач і платіжний провайдер не підключені; платежі вимкнено."),
            ("QR отримання / надсилання", "Адреси й платіжний провайдер не підключені; реальні перекази вимкнено."),
            ("Перевірка адреси", "Валідація платіжних адрес у production не підключена."),
            ("Утримання та звільнення коштів", "UAH / USD / EUR: потрібен ліцензований платіжний партнер та підтверджений escrow; перекази вимкнено."),
            ("Golden Smart Dump", "Перевірка локальної цілісності доступна через статус вище."),
        )
        ledger_feature_html = '<div aria-label="Модулі Ledger"><h3>Функції Ledger</h3><ul>' + "".join(
            '<li><strong>' + html.escape(name) + '</strong>: ' + html.escape(detail) + '</li>'
            for name, detail in ledger_features
        ) + '</ul></div>'
        sections = "".join(
            '<section id="' + key + '"><h2>' + html.escape(label) +
            '</h2><p>' + descriptions[key] + '</p>' + (ledger_feature_html if key == 'ledger' else '') + '</section>'
            for key, label in ROUTES.items()
        )
    else:
        links = [('CYBRA Private', '../private/'), ('Ledger', '../private/#ledger'),
                 ('CYBRA Hub', '../private/#hub'), ('Дошка', '#ads')]
        sections = ('<section id="ads"><h2>Дошка CYBRA</h2>'
                    '<p>Каталог оголошень не підключено. Розміщення та оплата вимкнені.</p>'
                    '<p><a href="../private/#ledger">Відкрити Ledger</a></p>'
                    '<p><a href="' + html.escape(PRIMARY, quote=True) +
                    '">Поточна адреса CYBRA Private (окремий сервіс)</a></p></section>')
    nav = ''.join('<a href="'+html.escape(url, quote=True)+'">'+html.escape(label)+'</a>' for label,url in links)
    page = ('<!doctype html><html lang="uk"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; style-src &#39;unsafe-inline&#39;; base-uri &#39;none&#39;; form-action &#39;none&#39;">'
            '<title>CYBRA '+portal+'</title><style>body{font:16px system-ui;max-width:900px;margin:auto;padding:2rem;background:#101827;color:#fff}'
            'nav{display:flex;gap:1rem;flex-wrap:wrap}a{color:#7dd3fc}section{padding:1rem;margin-top:2rem;border:1px solid #64748b;border-radius:12px}</style>'
            '<h1>CYBRA '+portal+'</h1><nav>'+nav+'</nav><main>'+sections+'</main><footer>Release '+html.escape(revision)+'</footer></html>')
    data = page.encode("utf-8")
    (output / "index.html").write_bytes(data)
    manifest = {"portal": portal, "revision": revision, "files": {"index.html": hashlib.sha256(data).hexdigest()}}
    (output / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":"))+"\n", encoding="utf-8")
    return manifest

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--revision", required=True)
    ap.add_argument("--portal", choices=["private", "board"], required=True)
    ap.add_argument("--ledger-status", type=Path, help="read-only JSON status exported by Ledger runtime")
    args = ap.parse_args()
    print(json.dumps(build(args.output, revision=args.revision, portal=args.portal, ledger_status=args.ledger_status), ensure_ascii=False))
