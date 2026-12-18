#!/usr/bin/env python3
"""CYBRA Hub private loopback-only status panel (no framework/dependencies).

Serves only sanitized LOCAL supervisor status, never stack files, .env,
private keys, order JSON, or any absolute filesystem path. No internet
listener or browser-to-GitHub requirement. Use a separately secured tunnel
for remote access; never bind this raw HTTP dashboard to 0.0.0.0.
"""
import argparse
from datetime import datetime, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ops.cybra_hub_supervisor import load_config,private_dir,read_json

ALLOWED_STATES={"passed","failed","unverified","skipped","active"}
# Render only fixed labels. Even nested strings from a damaged local
# receipt must never disclose a path, credential or arbitrary data.
MODULE_DETAILS={
    "CYBRA Hub":"Локальний контролер",
    "Ledger":"Канонічні сценарії Ledger QA",
    "Smart Dump":"Локальна перевірка Smart Dump",
    "Board HTTPS":"Віддалена інтеграція потребує окремого підтвердження",
    "PM2 / nohup":"Один локальний спосіб запуску",
}


def sanitized_status(data):
    if type(data) is not dict or data.get("source")!="cybra-hub-local" or data.get("format")!=1:
        return None
    if type(data.get("cycle")) is not int or data["cycle"]<1:
        return None
    if not isinstance(data.get("generated_at"),str) or len(data["generated_at"])>48:
        return None
    try:
        stamp=datetime.fromisoformat(data["generated_at"])
        if stamp.tzinfo is None:
            return None
        generated_at=stamp.astimezone(timezone.utc).isoformat()
    except (ValueError,OverflowError):
        return None
    raw=data.get("modules")
    if type(raw) is not list or len(raw)>30:
        return None
    modules=[]
    seen=set()
    for row in raw:
        if (type(row) is not dict or
                not isinstance(row.get("name"),str) or
                not isinstance(row.get("detail"),str) or
                row.get("status") not in ALLOWED_STATES or
                row["name"] not in MODULE_DETAILS or row["name"] in seen or
                len(row["detail"])>240):
            return None
        seen.add(row["name"])
        detail=MODULE_DETAILS[row["name"]]
        modules.append({"name":row["name"],"status":row["status"],
                        "detail":detail})
    return {"format":1,"source":"cybra-hub-local",
            "cycle":data["cycle"],"generated_at":generated_at,
            "modules":modules,"live_money":False,
            "server_identity_attestation":False}


def dashboard(status):
    if status is None:
        message="<p>Ще немає перевіреного локального звіту. Запустіть Ledger Supervisor.</p>"
    else:
        rows=[]
        for row in status["modules"]:
            rows.append("<article><h2>"+escape(row["name"])+"</h2><strong>"+
                        escape(row["status"])+"</strong><p>"+escape(row["detail"])+
                        "</p></article>")
        message=("<p>Локальний цикл №"+str(status["cycle"])+" · "+
                 escape(status["generated_at"])+"</p><section>"+
                 "".join(rows)+"</section>")
    return ("""<!doctype html><html lang="uk"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="30"><title>CYBRA Hub · Локальний стан</title>
<style>body{background:#101d1a;color:#eaf5ef;font:16px system-ui;margin:auto;max-width:960px;padding:24px}
section{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
article{background:#1d312a;border:1px solid #355b49;padding:16px;border-radius:12px}
a{color:#9ae5bd}p{line-height:1.5}small{color:#aec8b9}</style></head><body>
<header><h1>CYBRA Hub · локальний контролер</h1></header>"""+message+
"""<footer><p><small>Локальний файл стану, без віддаленого підтвердження.
Не підтверджує фінансові перекази, production Golden Dump чи захист пристрою.</small></p>
<a href="/api/status">Стан JSON</a></footer></body></html>""")


def server_for_state(folder,port):
    if type(port) is not int or not 0<=port<65536:
        raise ValueError("Hub dashboard port out of range")
    folder=private_dir(folder)
    class Handler(BaseHTTPRequestHandler):
        def _send(self,code,content,mime):
            self.send_response(code)
            self.send_header("Content-Type",mime)
            self.send_header("Cache-Control","private, no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'")
            self.send_header("Content-Length",str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        def do_GET(self):
            allowed={f"127.0.0.1:{self.server.server_port}",
                     f"localhost:{self.server.server_port}"}
            hosts=self.headers.get_all("Host",[])
            origins=self.headers.get_all("Origin",[])
            if (len(hosts)!=1 or hosts[0] not in allowed or
                    len(origins)>1 or (origins and origins[0]!="http://"+hosts[0]) or
                    self.headers.get("Sec-Fetch-Site")=="cross-site"):
                self._send(403,b"Forbidden", "text/plain; charset=utf-8")
                return
            if self.path not in ("/","/api/status"):
                self._send(404,b"Not found","text/plain; charset=utf-8")
                return
            try:
                status=sanitized_status(read_json(folder/"status.json",{}))
            except (ValueError,OSError,TypeError,json.JSONDecodeError):
                status=None
            if self.path=="/api/status":
                body=json.dumps(status or {"status":"unverified_local"},
                                sort_keys=True,ensure_ascii=False).encode()
                self._send(200,body,"application/json; charset=utf-8")
            else:
                self._send(200,dashboard(status).encode("utf-8"),
                           "text/html; charset=utf-8")
        def do_POST(self):
            self._send(405,b"Read-only","text/plain; charset=utf-8")
        def log_message(self,*args):
            # Do not persist paths or browser agent strings to public logs.
            return
    return ThreadingHTTPServer(("127.0.0.1",port),Handler)


def main():
    p=argparse.ArgumentParser(description="CYBRA Hub local-only status dashboard")
    p.add_argument("--env-file")
    args=p.parse_args()
    try:
        config=load_config(args.env_file)
        with server_for_state(config["state_dir"],config["panel_port"]) as server:
            print("CYBRA Hub local status: http://127.0.0.1:"+
                  str(server.server_port)+"/",flush=True)
            server.serve_forever(poll_interval=0.5)
    except (OSError,ValueError) as exc:
        print("CYBRA Hub local status blocked: "+str(exc),file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
