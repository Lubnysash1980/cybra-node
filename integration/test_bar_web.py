"""End-to-end smoke tests for the BAR Ads/Clip launcher."""
import json
import os
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]

class BarWebLaunchTests(unittest.TestCase):
    def test_ads_launcher_starts_web_and_clip_api(self):
        with tempfile.TemporaryDirectory() as data:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            env = {**os.environ, "CYBRA_WEB_PORT": str(port), "CYBRA_WEB_DATA": data}
            env.pop("CYBRA_WEB_ADMIN_KEY", None)
            process = subprocess.Popen(
                ["bash", "barmenu/actions/ecosystem-ads.sh"],
                cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
            )
            try:
                for _ in range(100):
                    if process.poll() is not None:
                        self.fail("BAR launcher exited before serving requests")
                    try:
                        with urlopen(f"http://127.0.0.1:{port}/health", timeout=.2) as response:
                            self.assertEqual(json.load(response)["status"], "ok")
                        break
                    except OSError:
                        time.sleep(.05)
                else:
                    self.fail("BAR launcher did not start the web server")
                for endpoint in ("/", "/app.js", "/api/ads", "/api/clips"):
                    with urlopen(f"http://127.0.0.1:{port}{endpoint}", timeout=2) as response:
                        self.assertEqual(response.status, 200)
            finally:
                process.terminate()
                process.wait(timeout=5)
                process.stderr.close()

if __name__ == "__main__":
    unittest.main()
