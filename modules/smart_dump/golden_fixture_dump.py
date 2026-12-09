"""Golden recovery rehearsal for synthetic Ledger and Smart Dump fixtures.

No production data, credentials, network transfers or deployment.
"""
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

FILES = ("ledger.jsonl", "checkpoints.sqlite")

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def create_fixture_dump(ledger, checkpoints, target):
    target = Path(target)
    target.mkdir(mode=0o700, parents=False, exist_ok=False)
    shutil.copyfile(ledger, target / FILES[0])
    with sqlite3.connect(str(checkpoints)) as source:
        with sqlite3.connect(target / FILES[1]) as destination:
            source.backup(destination)
    manifest = {"format": 1, "scope": "synthetic-fixtures-only",
                "sha256": {name: sha256(target / name) for name in FILES}}
    (target / "manifest.json").write_text(json.dumps(manifest, sort_keys=True),
                                         encoding="utf-8")
    return manifest

def verify_fixture_dump(target, expected_manifest_sha):
    target = Path(target)
    path = target / "manifest.json"
    if path.is_symlink() or not path.is_file() or sha256(path) != expected_manifest_sha:
        raise ValueError("manifest integrity failure")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if (set(manifest) != {"format", "scope", "sha256"} or
        manifest["format"] != 1 or manifest["scope"] != "synthetic-fixtures-only" or
        set(manifest["sha256"]) != set(FILES)):
        raise ValueError("invalid fixture manifest")
    for name in FILES:
        path = target / name
        if path.is_symlink() or not path.is_file() or sha256(path) != manifest["sha256"][name]:
            raise ValueError("dump integrity failure: " + name)
    return manifest

def restore_fixture_dump(target, destination, expected_manifest_sha):
    target, destination = Path(target), Path(destination)
    manifest = verify_fixture_dump(target, expected_manifest_sha)
    destination.mkdir(mode=0o700, parents=False, exist_ok=False)
    try:
        for name in FILES:
            shutil.copyfile(target / name, destination / name)
            if sha256(destination / name) != manifest["sha256"][name]:
                raise ValueError("restored file integrity failure")
        return destination
    except Exception:
        shutil.rmtree(destination)
        raise
