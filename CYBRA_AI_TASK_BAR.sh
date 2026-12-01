#!/data/data/com.termux/files/usr/bin/bash
# Interactive foreground tools for the catalog in this checkout.
set -eu
root="$(cd -- "$(dirname -- "$0")" && pwd -P)"
while true; do
  printf '\nAI Task Bar\n1) Відкрити веб-меню\n2) Звірити каталог і чергу\n0) Назад\n'
  IFS= read -r choice || exit 0
  case "$choice" in
    1)
      python3 - "$root/catalog" <<'PY'
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import shutil
import subprocess
import sys

handler = partial(SimpleHTTPRequestHandler, directory=sys.argv[1])
with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"Веб-меню: {url}\nCtrl+C повертає до бар-меню.", flush=True)
    opener = shutil.which("termux-open-url")
    if opener:
        subprocess.run([opener, url], check=False)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
PY
      ;;
    2) CYBRA_ROOT="$root" python3 "$root/modules/module_500_neuro/catalog_queue.py" scan ;;
    0|q) exit 0 ;;
    *) printf 'Невідомий пункт.\n' ;;
  esac
done
