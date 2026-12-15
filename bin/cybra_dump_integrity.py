#!/usr/bin/env python3
"""Fail-closed SHA-256 integrity manifest for CYBRA dump directories.

Usage: python3 bin/cybra_dump_integrity.py create|verify DUMP_DIRECTORY
The manifest itself must be trusted by the caller (protected storage or signed
external digest); this protects against accidental corruption, not an attacker
who can rewrite both payload and manifest.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

MANIFEST = "SHA256-MANIFEST.json"

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def _walk_error(error):
    # os.walk silently skips unreadable directories unless onerror is set.
    raise error

def inventory(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("invalid dump directory")
    files = {}
    for base, dirs, names in os.walk(root, followlinks=False, onerror=_walk_error):
        for name in dirs + names:
            path = Path(base) / name
            if path.is_symlink():
                raise ValueError("symlink rejected")
        for name in names:
            path = Path(base) / name
            relative = path.relative_to(root).as_posix()
            if relative == MANIFEST:
                continue
            if not path.is_file():
                raise ValueError("non-regular file rejected")
            files[relative] = digest(path)
    if not files:
        raise ValueError("empty dump")
    return files

def create(root):
    root = Path(root)
    manifest = root / MANIFEST
    if manifest.exists() or manifest.is_symlink():
        raise ValueError("manifest already exists")
    data = {"format": 1, "algorithm": "sha256", "files": inventory(root)}
    # exclusive create; do not overwrite an existing integrity baseline
    with manifest.open("x", encoding="utf-8") as out:
        json.dump(data, out, sort_keys=True, separators=(",", ":"))
    return data

def verify(root, expected_manifest_sha=None):
    root = Path(root)
    manifest = root / MANIFEST
    if manifest.is_symlink() or not manifest.is_file():
        raise ValueError("missing or unsafe integrity manifest")
    if expected_manifest_sha is not None:
        if (not isinstance(expected_manifest_sha, str) or len(expected_manifest_sha) != 64
                or any(c not in "0123456789abcdef" for c in expected_manifest_sha)):
            raise ValueError("invalid trusted manifest digest")
        if digest(manifest) != expected_manifest_sha:
            raise ValueError("trusted manifest digest mismatch")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or set(data) != {"format", "algorithm", "files"}
            or data["format"] != 1 or data["algorithm"] != "sha256"
            or not isinstance(data["files"], dict)):
        raise ValueError("invalid integrity manifest")
    current = inventory(root)
    if current != data["files"]:
        raise ValueError("dump integrity mismatch")
    return data

if __name__ == "__main__":
    if len(sys.argv) not in (3, 4) or sys.argv[1] not in ("create", "verify") or (len(sys.argv) == 4 and sys.argv[1] != "verify"):
        sys.exit("usage: cybra_dump_integrity.py create|verify DUMP_DIRECTORY")
    try:
        if sys.argv[1] == "verify":
            verify(sys.argv[2], sys.argv[3] if len(sys.argv) == 4 else None)
        else:
            create(sys.argv[2])
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        sys.exit("dump integrity check failed: " + str(exc))
