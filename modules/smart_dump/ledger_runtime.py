"""Local Ledger file operations, without network or financial operations.
Use an explicitly selected private directory on the target filesystem.
No overwrite; no automatic discovery of drives. SHA-256 is integrity, not encryption.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def root_path(value):
    p = Path(value)
    if p.is_symlink():
        raise ValueError("symlink root")
    return p.resolve(strict=True)

def record(root, name):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name):
        raise ValueError("invalid record name")
    p = root / name
    if p.is_symlink():
        raise ValueError("symlink record")
    return p

def copy_verified(source, destination, expected):
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("trusted SHA-256 required")
    if source.is_symlink() or not source.is_file():
        raise ValueError("regular source required")
    if destination.exists() or destination.is_symlink():
        raise ValueError("destination exists")
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as out:
            tmp = Path(out.name)
            h = hashlib.sha256()
            with source.open("rb") as inp:
                for block in iter(lambda: inp.read(1024 * 1024), b""):
                    out.write(block)
                    h.update(block)
            out.flush()
            os.fsync(out.fileno())
        if h.hexdigest() != expected or digest(tmp) != expected:
            raise ValueError("integrity failure")
        # Fail closed on filesystems without exclusive hard-link publication.
        os.link(tmp, destination)
        if digest(destination) != expected:
            raise ValueError("published integrity failure; inspect destination")
        return expected
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=["init", "write", "read", "verify", "copy", "backup", "restore"])
    p.add_argument("root")
    p.add_argument("--name")
    p.add_argument("--source")
    p.add_argument("--target")
    p.add_argument("--sha256")
    a = p.parse_args()
    root = root_path(a.root)
    if not root.is_dir():
        raise ValueError("directory required")
    if a.operation == "init":
        store = root / "cybra-ledger"
        store.mkdir(mode=0o700, exist_ok=False)
        result = {"directory": str(store)}
    else:
        if not a.name:
            p.error("--name required")
        item = record(root, a.name)
        if a.operation in ("write", "restore"):
            if not a.source or not a.sha256:
                p.error("--source and --sha256 required")
            result = {"sha256": copy_verified(Path(a.source), item, a.sha256)}
        elif a.operation in ("copy", "backup", "read"):
            if not a.target or not a.sha256:
                p.error("--target and --sha256 required")
            target = root_path(a.target)
            result = {"sha256": copy_verified(item, record(target, a.name), a.sha256)}
        else:
            if not a.sha256 or not item.is_file() or digest(item) != a.sha256:
                raise ValueError("integrity failure")
            result = {"sha256": a.sha256}
    print(json.dumps({"operation": a.operation, "result": result,
                      "runtime_status": "operation_completed", "physical_media_verified": False}))

if __name__ == "__main__":
    main()
