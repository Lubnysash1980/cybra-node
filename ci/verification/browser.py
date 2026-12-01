"""Browser acceptance in a network namespace with loopback only, using the runner's ChromeDriver."""
import functools
import http.server
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time
from urllib.error import URLError
from urllib.request import Request, urlopen


def wait_for(fn):
    end = time.monotonic() + 35
    while time.monotonic() < end:
        try:
            result = fn()
            if result:
                return result
        except (URLError, ConnectionError):
            pass
        time.sleep(0.1)
    raise RuntimeError("Timed out waiting for " + fn.__name__)


def main(directory):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    endpoint = f"http://127.0.0.1:{port}"
    def request(method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = Request(endpoint + path, data=data, headers={"Content-Type": "application/json"}, method=method)
        with urlopen(req, timeout=90 if path == "/session" else 25) as response:
            return json.load(response)["value"]
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=directory)
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, subprocess.Popen(
        ["chromedriver", "--port=" + str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    ) as driver:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            wait_for(lambda: request("GET", "/status")["ready"])
            chrome = shutil.which("google-chrome") or shutil.which("chromium")
            if not chrome:
                raise RuntimeError("Browser missing")
            options = {"binary": chrome, "args": ["--headless=new", "--disable-dev-shm-usage", "--no-first-run",
                                           "--disable-background-networking", "--disable-component-update",
                                           "--disable-sync", "--no-proxy-server", "--remote-debugging-pipe"]}
            session = request("POST", "/session", {"capabilities": {"alwaysMatch": {"browserName": "chrome",
                                          "goog:chromeOptions": options}}})["sessionId"]
            prefix = "/session/" + session
            def js(expression):
                return request("POST", prefix + "/execute/sync", {"script": expression, "args": []})
            request("POST", prefix + "/url", {"url": f"http://127.0.0.1:{server.server_port}/index.html"})
            count = len(json.loads((Path(directory) / "contracts.json").read_text())["items"])
            wait_for(lambda: js("return document.querySelectorAll('#rows .status').length") == count)
            if js("return [...document.querySelectorAll('#rows .status')].some(e => e.textContent === 'Невідомо')"):
                raise RuntimeError("Missing display label")
            if js("return document.querySelector('#verifyResult').textContent") != "Очікує запуску.":
                raise RuntimeError("Unexpected initial local check")
            js("document.querySelector('#verifyStart').click()")
            wait_for(lambda: js("return document.querySelector('#verifyResult').textContent") == f"Перевірено записів: {count}")
            js("document.querySelector('#verifyStart').click(); document.querySelector('#verifyStop').click()")
            if js("return document.querySelector('#verifyResult').textContent") != "Локальну перевірку зупинено.":
                raise RuntimeError("Local cancellation failed")
            js("document.querySelector('#neuroFilter').click()")
            if not js("return document.querySelector('#rows').textContent.includes('automation-500')"):
                raise RuntimeError("NEURO filter failed")
            js("document.querySelector('#refreshCi').click()")
            wait_for(lambda: js("return document.querySelector('#ciResult').textContent.startsWith('Статус CI недоступний')"))
            # Change only the served fixture to exercise the negative result in the real worker.
            queue = Path(directory) / "neuro_creation_queue.json"
            data = json.loads(queue.read_text())
            data["tasks"].append(data["tasks"][0])
            queue.write_text(json.dumps(data))
            js("document.querySelector('#verifyStart').click()")
            wait_for(lambda: js("return document.querySelector('#verifyResult').textContent.startsWith('Помилка:')"))
            request("DELETE", prefix)
        finally:
            driver.terminate()
            server.shutdown()


if __name__ == "__main__":
    main(sys.argv[1])
