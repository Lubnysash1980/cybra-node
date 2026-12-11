"""Create and verify an immutable Golden Smart Dump manifest for Ledger files.

Offline metadata only: no wallet secrets, payments, deletion, or overwrite.
Use explicitly named files in a private directory; encrypted files remain encrypted.
"""
import argparse
import json
import os
from pathlib import Path
import tempfile

from modules.smart_dump.ledger_runtime import digest, record, root_path

def build_manifest(root, names):
    root = root_path(root)
    if not root.is_dir() or not names or len(names) != len(set(names)):
        raise ValueError("existing directory and unique file names required")
    entries = []
    for name in sorted(names):
        path = record(root, name)
        if not path.is_file() or path.is_symlink():
            raise ValueError("regular file required: " + name)
        entries.append({"name": name, "sha256": digest(path), "size": path.stat().st_size})
    return {"format": "cybra-ledger-golden-smart-dump-v1", "files": entries}

def verify(root, manifest):
    if manifest.get("format") != "cybra-ledger-golden-smart-dump-v1":
        raise ValueError("unknown manifest format")
    entries = manifest.get("files")
    if not isinstance(entries, list) or not entries:
        raise ValueError("empty manifest")
    names = [e["name"] for e in entries]
    expected = build_manifest(root, names)
    if expected != manifest:
        raise ValueError("Golden Smart Dump integrity mismatch")
    return {"verified": len(entries), "status": "passed", "physical_media_verified": False}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=("create", "verify"))
    p.add_argument("root")
    p.add_argument("manifest", type=Path)
    p.add_argument("names", nargs="*")
    a = p.parse_args()
    if a.manifest.is_symlink():
        p.error("manifest symlink not allowed")
    if a.operation == "create":
        if not a.manifest.parent.is_dir() or a.manifest.exists():
            p.error("new manifest in existing directory required")
        data = build_manifest(a.root, a.names)
        payload = (json.dumps(data, sort_keys=True, indent=2) + "\n").encode()
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=a.manifest.parent, delete=False) as f:
                temp = Path(f.name)
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.link(temp, a.manifest)
        finally:
            if temp:
                temp.unlink(missing_ok=True)
        print(json.dumps({"status": "created", "files": len(data["files"])}))
    else:
        if a.names or not a.manifest.is_file():
            p.error("verify requires an existing manifest and no names")
        print(json.dumps(verify(a.root, json.loads(a.manifest.read_text()))))

if __name__ == "__main__":
    main()
