"""Build a traceable deployment source archive, not an installed plugin."""
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile

root = Path(__file__).resolve().parent
commit = sys.argv[1]
if not re.fullmatch(r"[0-9a-f]{40}", commit):
    raise SystemExit("Expected exact Git commit SHA")
files = ("server.py", "requirements.txt", "test_server.py", "smoke_http.py", "README.md", "SYNC.md")
contents = {name: (root / name).read_bytes() for name in files}
manifest = {
    "name": "CYBRA Git",
    "source_commit": commit,
    "repository": "Lubnysash1980/cybra-node",
    "transport": "streamable-http",
    "tools": ["node_status", "recent_commits", "workflow_status"],
    "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in contents.items()},
    "deployment": "not_performed_by_this_workflow",
    "chatgpt_registration": "not_verified",
}
out = Path("dist")
out.mkdir(exist_ok=True)
with zipfile.ZipFile(out / "cybra-git-source.zip", "w", zipfile.ZIP_DEFLATED) as archive:
    for name, data in contents.items():
        archive.writestr(name, data)
    archive.writestr("sync-manifest.json", json.dumps(manifest, indent=2))
print(json.dumps(manifest, indent=2))
