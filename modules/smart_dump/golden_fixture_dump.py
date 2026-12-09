"""Golden recovery rehearsal for synthetic Ledger and Smart Dump fixtures.

No production data, credentials, network transfers or deployment.
"""
from contextlib import closing, contextmanager
import fcntl
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path

FILES = ("ledger.jsonl", "checkpoints.sqlite")

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def _require_absent(target):
    if os.path.lexists(target):
        raise FileExistsError(target)

@contextmanager
def _staged_destination(target):
    """Publish complete output on POSIX, in a trusted local parent directory.

    Participating writers use the same parent lock. This prevents partial
    visibility after process interruption, not loss after a power failure.
    An abrupt exit can leave a private, unpublished .stage-* directory.
    """
    _require_absent(target)
    with tempfile.TemporaryDirectory(prefix=f".{target.name}.stage-", dir=target.parent) as tmp:
        ready = Path(tmp) / "ready"
        ready.mkdir(mode=0o700)
        yield ready
        parent_fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(parent_fd, fcntl.LOCK_EX)
            _require_absent(target)
            ready.rename(target)
        finally:
            os.close(parent_fd)

def create_fixture_dump(ledger, checkpoints, target):
    target = Path(target)
    with _staged_destination(target) as staging:
        shutil.copyfile(ledger, staging / FILES[0])
        uri = Path(checkpoints).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as source:
            with closing(sqlite3.connect(staging / FILES[1])) as destination:
                source.backup(destination)
        manifest = {"format": 1, "scope": "synthetic-fixtures-only",
                    "sha256": {name: sha256(staging / name) for name in FILES}}
        manifest_path = staging / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
        verify_fixture_dump(staging, sha256(manifest_path))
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
    with _staged_destination(destination) as staging:
        for name in FILES:
            shutil.copyfile(target / name, staging / name)
            if sha256(staging / name) != manifest["sha256"][name]:
                raise ValueError("restored file integrity failure")
    return destination
