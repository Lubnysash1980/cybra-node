#!/usr/bin/env python3
"""CYBRA static site builder: deterministic, offline and fail-closed."""
import argparse
import hashlib
import html
import json
from pathlib import Path

PRIMARY = "https://cybra-private.outstandingsandpiper4.chatgpt.site/"
BOARD = "https://misto-doshka-ua.outstandingsandpiper4.chatgpt.site/"
ROUTES = {"ledger": "Ledger", "hub": "CYBRA Hub", "ads": "Дошка оголошень",\n          "taxi": "CYBRA Taxi", "chat": "CYBRA Chat", "clip": "CYBRA Clip",\n          "delivery": "Доставка", "contracts": "Контракти"}

def build(output: Path, *, revision: str, portal: str = "private") -> dict:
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
            "ledger": "Режим перегляду. Реальні операції вимкнено. Статус API: не підключено",
            "hub": "Інтеграція GitHub — у розробці. Статус перевірок наведено нижче, якщо надані докази.",
            "ads": "Перейти до дошки CYBRA: <a href='../board/'>Дошка оголошень</a>.",
            "taxi": "Замовлення поїздок недоступне: API не підключено.",
            "chat": "Повідомлення недоступні: сервер чату не підключено.",
            "clip": "Публікація відео недоступна: сховище не підключено.",
            "delivery": "Оформлення доставки недоступне: перевізники не підключені.",
            "contracts": "Підписання контрактів недоступне: сервіс не підключено.",
        }
        sections = "".join(
            '<section id="' + key + '"><h2>' + html.escape(label) +
            '</h2><p>' + descriptions[key] + '</p></section>'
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
    args = ap.parse_args()
    print(json.dumps(build(args.output, revision=args.revision, portal=args.portal), ensure_ascii=False))
