"""Offline cold storage for test data; no blockchain or network operations."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

def digest(data):
    return hashlib.sha256(data).hexdigest()

def _within(root, name):
    if not name or Path(name).name != name or name in (".", ".."):
        raise ValueError("name must be one simple filename")
    root = Path(root).resolve(strict=True)
    if root.is_symlink():
        raise ValueError("symlink root not allowed")
    target = root / name
    if target.is_symlink() or target.exists():
        raise FileExistsError("refusing to overwrite existing file")
    return target

def _atomic_new(target, data):
    fd = os.open(str(target), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        target.unlink(missing_ok=True)
        raise

def store(source, destination_dir, name):
    source = Path(source)
    if not source.is_file() or source.is_symlink():
        raise ValueError("source must be a regular file")
    target = _within(destination_dir, name)
    data = source.read_bytes()
    _atomic_new(target, data)
    if digest(target.read_bytes()) != digest(data):
        target.unlink(missing_ok=True)
        raise IOError("storage integrity check failed")
    return {"status": "VERIFIED", "file": str(target), "sha256": digest(data), "bytes": len(data)}

def verify(path, expected_sha256):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("regular file required")
    actual = digest(path.read_bytes())
    return {"status": "VERIFIED" if actual == expected_sha256 else "FAIL", "sha256": actual}

def restore(backup, destination_dir, name, expected_sha256):
    checked = verify(backup, expected_sha256)
    if checked["status"] != "VERIFIED":
        raise ValueError("backup integrity mismatch")
    return store(backup, destination_dir, name)

def main():
    p = argparse.ArgumentParser(description="CYBRA offline cold storage; never overwrites files")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("store")
    s.add_argument("source"); s.add_argument("destination_dir"); s.add_argument("name")
    v = sub.add_parser("verify")
    v.add_argument("path"); v.add_argument("sha256")
    r = sub.add_parser("restore")
    r.add_argument("backup"); r.add_argument("destination_dir"); r.add_argument("name"); r.add_argument("sha256")
    a = p.parse_args()
    if a.command == "store":
        result = store(a.source, a.destination_dir, a.name)
    elif a.command == "verify":
        result = verify(a.path, a.sha256)
    else:
        result = restore(a.backup, a.destination_dir, a.name, a.sha256)
    print(json.dumps(result, ensure_ascii=False))
    if result["status"] != "VERIFIED":
        raise SystemExit(1)

if __name__ == "__main__":
    main()
