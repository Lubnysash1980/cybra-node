import os
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
import socket

ROOT = Path(__file__).resolve().parents[1]

class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        cls.port = sock.getsockname()[1]
        sock.close()
        cls.process = subprocess.Popen([sys.executable, str(ROOT / "cybra-web/server.py")],
            env={**os.environ, "CYBRA_WEB_PORT": str(cls.port), "CYBRA_WEB_DATA": cls.tmp.name, "CYBRA_WEB_ADMIN_KEY": "test-admin-key-12345678901234567890"},
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        for _ in range(100):
            try:
                urlopen(f"http://127.0.0.1:{cls.port}/health", timeout=.1).close()
                break
            except Exception:
                time.sleep(.05)
        else:
            cls.process.terminate()
            raise RuntimeError("Web server failed to start")

    @classmethod
    def tearDownClass(cls):
        cls.process.terminate()
        cls.process.wait(timeout=5)
        cls.process.stderr.close()
        cls.tmp.cleanup()

    def test_read_endpoints(self):
        for path in ("/", "/app.js", "/style.css", "/api/ads", "/api/clips", "/health"):
            with urlopen(f"http://127.0.0.1:{self.port}{path}") as response:
                self.assertEqual(response.status, 200)

    def test_stylesheet_and_csp(self):
        with urlopen(f"http://127.0.0.1:{self.port}/") as response:
            html = response.read().decode()
            self.assertIn('href="/style.css"', html)
            self.assertNotIn("<style>", html)
            self.assertIn("style-src 'self'", response.headers["Content-Security-Policy"])
        with urlopen(f"http://127.0.0.1:{self.port}/style.css") as response:
            self.assertIn("text/css", response.headers["Content-Type"])
            self.assertIn(b"background:", response.read())

    def test_mutations_disabled(self):
        request = Request(f"http://127.0.0.1:{self.port}/api/ads", data=b"{}", method="POST")
        with self.assertRaises(HTTPError) as error:
            urlopen(request)
        self.assertEqual(error.exception.code, 403)

    def test_authenticated_publishing(self):
        key = "Bearer test-admin-key-12345678901234567890"
        samples = [
            ("/api/ads", {"title": "Тест", "description": "Опис", "country": "UA", "language": "uk"}),
            ("/api/clips", {"title": "Кліп", "media_url": "https://example.org/demo.mp4"}),
        ]
        for endpoint, payload in samples:
            request = Request(f"http://127.0.0.1:{self.port}{endpoint}",
                data=json.dumps(payload).encode(),
                headers={"Authorization": key, "Content-Type": "application/json"}, method="POST")
            with urlopen(request) as response:
                self.assertEqual(response.status, 201)
                self.assertEqual(json.load(response)["title"], payload["title"])
            with urlopen(f"http://127.0.0.1:{self.port}{endpoint}") as response:
                self.assertTrue(any(item["title"] == payload["title"] for item in json.load(response)))

    def test_invalid_payload_and_credentials(self):
        request = Request(f"http://127.0.0.1:{self.port}/api/clips",
            data=json.dumps({"title": "Bad", "media_url": "file:///etc/passwd"}).encode(),
            headers={"Authorization": "Bearer test-admin-key-12345678901234567890", "Content-Type": "application/json"}, method="POST")
        with self.assertRaises(HTTPError) as error:
            urlopen(request)
        self.assertEqual(error.exception.code, 400)

    def test_reject_non_json_content_type(self):
        request = Request(f"http://127.0.0.1:{self.port}/api/ads",
            data=b'{"title":"x"}',
            headers={"Authorization": "Bearer test-admin-key-12345678901234567890",
                     "Content-Type": "text/plain"}, method="POST")
        with self.assertRaises(HTTPError) as error:
            urlopen(request)
        self.assertEqual(error.exception.code, 415)

    def test_patch_rejects_non_json(self):
        key = "Bearer test-admin-key-12345678901234567890"
        request = Request(f"http://127.0.0.1:{self.port}/api/ads/1",
            data=b'{"status":"sold"}',
            headers={"Authorization": key, "Content-Type": "text/plain"}, method="PATCH")
        with self.assertRaises(HTTPError) as error:
            urlopen(request)
        self.assertEqual(error.exception.code, 415)

    def test_owner_status_changes(self):
        key = "Bearer test-admin-key-12345678901234567890"
        for endpoint, payload, new_status in (
            ("/api/ads", {"title": "To sell", "description": "x", "country": "UA", "language": "uk"}, "sold"),
            ("/api/clips", {"title": "To remove", "media_url": "https://example.org/video.mp4"}, "unpublished"),
        ):
            create = Request(f"http://127.0.0.1:{self.port}{endpoint}",
                data=json.dumps(payload).encode(), headers={"Authorization": key, "Content-Type": "application/json"}, method="POST")
            with urlopen(create) as response:
                created = json.load(response)
            path = f"http://127.0.0.1:{self.port}{endpoint}/{created['id']}"
            change = Request(path, data=json.dumps({"status": new_status}).encode(),
                headers={"Authorization": key, "Content-Type": "application/json"}, method="PATCH")
            with urlopen(change) as response:
                self.assertEqual(json.load(response)["status"], new_status)
            without_key = Request(path, data=b'{"status":"active"}', method="PATCH")
            with self.assertRaises(HTTPError) as error:
                urlopen(without_key)
            self.assertEqual(error.exception.code, 403)

if __name__ == "__main__":
    unittest.main()
