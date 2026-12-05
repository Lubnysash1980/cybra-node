#!/usr/bin/env python3
"""Static integration checks; no network, wallets, PM2 or production side effects."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
menu = json.loads((ROOT / "barmenu/menu.json").read_text())
ids = [item["id"] for item in menu["items"]]
assert len(ids) == len(set(ids)), "duplicate menu IDs"
for item in menu["items"]:
    assert item["action"].replace("-", "").replace("_", "").isalnum(), item
    assert (ROOT / "barmenu/actions" / (item["action"] + ".sh")).is_file(), item
for service in ("taxi", "chat", "ledger", "ads", "clip", "hab", "fix"):
    assert any(item["action"] == "ecosystem-" + service for item in menu["items"])
launcher = (ROOT / "barmenu/actions/ecosystem.sh").read_text()
assert "ads|clip)" in launcher and "exec python3 cybra-web/server.py" in launcher
assert (ROOT / "cybra-web/server.py").is_file()
print("CYBRA integration menu: 7 ecosystem entries and all action paths OK")
