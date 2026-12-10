"""Read-only verification of a Golden Smart Dump file manifest.

Manifest format: {"files": {"relative/path": "<sha256 hex>"}}.
No repair, extraction, publishing, or financial operations.
"""
import hashlib
import json
import re
from pathlib import Path, PurePosixPath

SHA256 = re.compile(r"^[0-9a-f]{64}$")

def verify(root: Path, manifest: Path):
    root = Path(root).resolve(strict=True)
    manifest = Path(manifest).resolve(strict=True)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict) or not data["files"]:
        raise ValueError("manifest must contain nonempty files object")
    results = {}
    for name, expected in data["files"].items():
        if not isinstance(name, str) or not name or not isinstance(expected, str) or not SHA256.fullmatch(expected):
            raise ValueError("invalid file entry")
        path = PurePosixPath(name)
        if path.is_absolute() or any(part in (".", "..") for part in name.split("/")) or "\\" in name:
            raise ValueError("unsafe manifest path")
        target = root.joinpath(*path.parts)
        if not target.resolve().is_relative_to(root):
            raise ValueError("path escapes root")
        if not target.is_file() or target.is_symlink():
            results[name] = "failed"
            continue
        digest = hashlib.sha256()
        with target.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        results[name] = "passed" if digest.hexdigest() == expected else "failed"
    return {"status": "passed" if all(v == "passed" for v in results.values()) else "failed",
            "files": results}
