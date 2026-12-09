"""CYBRA local Ads + Clip web gateway.

Loopback-only prototype. Never expose this server to public networks:
there is no account registration, session authentication, or abuse moderation.
"""
import json
import hmac
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "modules/cybra_ads"))
from store import Ads
sys.path.pop(0)
import importlib.util
spec = importlib.util.spec_from_file_location("cybra_clip_store", ROOT / "modules/cybra_clip/store.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
Clips = module.Clips

DATA = Path(os.environ.get("CYBRA_WEB_DATA", str(ROOT / "data")))
ads = Ads(DATA / "ads.sqlite")
clips = Clips(DATA / "clips.sqlite")
PAGE = (Path(__file__).parent / "index.html").read_bytes()
SCRIPT = (Path(__file__).parent / "app.js").read_bytes()
STYLE = (Path(__file__).parent / "style.css").read_bytes()

class Handler(BaseHTTPRequestHandler):
    def send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        if url.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; base-uri 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", str(len(PAGE)))
            self.end_headers()
            self.wfile.write(PAGE)
        elif url.path == "/app.js":
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(SCRIPT)))
            self.end_headers()
            self.wfile.write(SCRIPT)
        elif url.path == "/style.css":
            self.send_response(200)
            self.send_header("Content-Type", "text/css; charset=utf-8")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(STYLE)))
            self.end_headers()
            self.wfile.write(STYLE)
        elif url.path == "/api/ads":
            self.send_json(200, ads.search(country=query.get("country", [None])[0]))
        elif url.path == "/api/clips":
            self.send_json(200, clips.feed())
        elif url.path == "/health":
            self.send_json(200, {"status": "ok", "scope": "local-demo"})
        else:
            self.send_json(404, {"error": "Not found"})

    def do_POST(self):
        # Single-owner local prototype. This is NOT multi-user authentication.
        key = os.environ.get("CYBRA_WEB_ADMIN_KEY", "")
        supplied = self.headers.get("Authorization", "")
        if len(key) < 24 or not hmac.compare_digest(supplied, "Bearer " + key):
            self.send_json(403, {"error": "Admin authorization required"})
            return
        if urlsplit(self.path).path not in ("/api/ads", "/api/clips") or self.path != urlsplit(self.path).path:
            self.send_json(404, {"error": "Not found"})
            return
        try:
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
                self.send_json(415, {"error": "application/json required"})
                return
            length = int(self.headers.get("Content-Length", "-1"))
            if length < 2 or length > 16384:
                self.send_json(413, {"error": "Invalid request size"})
                return
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("JSON object required")
            if self.path == "/api/ads":
                allowed = {"title", "description", "country", "language"}
                if set(payload) != allowed:
                    raise ValueError("Invalid listing fields")
                record = ads.create(**payload, seller_id="local-admin")
            else:
                allowed = {"title", "media_url"}
                if set(payload) != allowed:
                    raise ValueError("Invalid clip fields")
                record = clips.publish(creator_id="local-admin", **payload)
            self.send_json(201, record)
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            self.send_json(400, {"error": str(exc)})


    def do_PATCH(self):
        key = os.environ.get("CYBRA_WEB_ADMIN_KEY", "")
        if len(key) < 24 or not hmac.compare_digest(self.headers.get("Authorization", ""), "Bearer " + key):
            self.send_json(403, {"error": "Admin authorization required"})
            return
        url = urlsplit(self.path)
        parts = url.path.strip("/").split("/")
        if self.path != url.path or len(parts) != 3 or parts[:2] not in (["api", "ads"], ["api", "clips"]) or not parts[2].isdigit():
            self.send_json(404, {"error": "Not found"})
            return
        try:
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
                self.send_json(415, {"error": "application/json required"})
                return
            length = int(self.headers.get("Content-Length", "-1"))
            if length < 2 or length > 1024:
                self.send_json(413, {"error": "Invalid request size"})
                return
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict) or set(payload) != {"status"}:
                raise ValueError("Expected status field")
            if parts[1] == "ads":
                record = ads.update_status(int(parts[2]), "local-admin", payload["status"])
            else:
                if payload["status"] != "unpublished":
                    raise ValueError("Clips can only be unpublished")
                record = clips.unpublish(int(parts[2]), "local-admin")
            self.send_json(200, record)
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            self.send_json(400, {"error": str(exc)})
        except PermissionError:
            self.send_json(404, {"error": "Record not found"})

def run():
    host = "127.0.0.1"
    port = int(os.environ.get("CYBRA_WEB_PORT", "8765"))
    print(f"CYBRA local demo: http://{host}:{port}", flush=True)
    ThreadingHTTPServer((host, port), Handler).serve_forever()

if __name__ == "__main__":
    run()
