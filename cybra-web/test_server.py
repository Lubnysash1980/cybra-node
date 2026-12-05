import os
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
            env={**os.environ, "CYBRA_WEB_PORT": str(cls.port), "CYBRA_WEB_DATA": cls.tmp.name},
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
        for path in ("/", "/app.js", "/api/ads", "/api/clips", "/health"):
            with urlopen(f"http://127.0.0.1:{self.port}{path}") as response:
                self.assertEqual(response.status, 200)

    def test_mutations_disabled(self):
        request = Request(f"http://127.0.0.1:{self.port}/api/ads", data=b"{}", method="POST")
        with self.assertRaises(HTTPError) as error:
            urlopen(request)
        self.assertEqual(error.exception.code, 403)

if __name__ == "__main__":
    unittest.main()
