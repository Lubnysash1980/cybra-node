#!/usr/bin/env python3
"""Offline, atomic CYBRA site release staging. Never publishes to chatgpt.site."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

class ReleaseError(ValueError):
    pass

def verify(artifact: Path) -> dict:
    artifact = Path(artifact)
    if artifact.is_symlink() or not artifact.is_dir():
        raise ReleaseError("artifact directory invalid")
    manifest_path = artifact / "manifest.json"
    if manifest_path.is_symlink():
        raise ReleaseError("manifest symlink rejected")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("portal") not in ("private", "board") or not isinstance(manifest.get("revision"), str):
        raise ReleaseError("invalid manifest metadata")
    files = manifest.get("files")
    if not isinstance(files, dict) or set(files) != {"index.html"}:
        raise ReleaseError("unexpected artifact files")
    if {p.name for p in artifact.iterdir()} != {"index.html", "manifest.json"}:
        raise ReleaseError("unexpected artifact contents")
    page = artifact / "index.html"
    if page.is_symlink() or not page.is_file():
        raise ReleaseError("page invalid")
    if hashlib.sha256(page.read_bytes()).hexdigest() != files["index.html"]:
        raise ReleaseError("artifact checksum mismatch")
    return manifest

def stage(artifact: Path, releases: Path) -> str:
    manifest = verify(artifact)
    releases = Path(releases)
    if releases.is_symlink():
        raise ReleaseError("releases symlink rejected")
    releases.mkdir(parents=True, exist_ok=True)
    name = manifest["portal"] + "-" + manifest["revision"]
    if not all(c.isalnum() or c in "-_" for c in name):
        raise ReleaseError("unsafe release name")
    target = releases / name
    if target.exists() or target.is_symlink():
        raise ReleaseError("release already exists")
    tmp = Path(tempfile.mkdtemp(prefix=".staging-", dir=releases))
    try:
        shutil.copy2(Path(artifact) / "index.html", tmp / "index.html")
        shutil.copy2(Path(artifact) / "manifest.json", tmp / "manifest.json")
        verify(tmp)
        tmp.rename(target)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)
    return name

def activate(releases: Path, name: str) -> None:
    """Switch local release pointer; passing a previous name rolls back."""
    releases = Path(releases)
    if not name or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for c in name):
        raise ReleaseError("unsafe release name")
    target = releases / name
    if target.is_symlink() or not target.is_dir():
        raise ReleaseError("unknown release")
    manifest = verify(target)
    if name != manifest["portal"] + "-" + manifest["revision"]:
        raise ReleaseError("release identity mismatch")
    pointer = releases / ("current-" + manifest["portal"] + ".json")
    if pointer.is_symlink():
        raise ReleaseError("pointer symlink rejected")
    fd, tmp_name = tempfile.mkstemp(prefix=".pointer-", dir=releases)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"release": name, "revision": manifest["revision"]}, f, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, pointer)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="action", required=True)
    v = sub.add_parser("verify")
    v.add_argument("artifact", type=Path)
    s = sub.add_parser("stage")
    s.add_argument("artifact", type=Path)
    s.add_argument("releases", type=Path)
    a = sub.add_parser("activate")
    a.add_argument("releases", type=Path)
    a.add_argument("name")
    args = ap.parse_args()
    if args.action == "verify":
        print(json.dumps(verify(args.artifact)))
    elif args.action == "stage":
        print(stage(args.artifact, args.releases))
    else:
        activate(args.releases, args.name)
