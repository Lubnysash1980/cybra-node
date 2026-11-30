"""Verify supplied staged bytes against a creation manifest; never execute files."""
import hashlib
import re

def audit(manifest, files):
    expected = manifest.get("files") if isinstance(manifest, dict) else None
    if not isinstance(expected, dict) or not 1 <= len(expected) <= 8 or not isinstance(files, dict):
        raise ValueError("invalid manifest or files")
    issues = []
    if manifest.get("status") != "creation_review_only":
        issues.append("unexpected status")
    for path, entry in expected.items():
        if not isinstance(path, str) or not re.fullmatch(r"modules/module_[A-Za-z0-9_-]+/[A-Za-z0-9_-]+\.py", path):
            issues.append("invalid path")
            continue
        data = files.get(path)
        if not isinstance(data, bytes) or len(data) > 200000:
            issues.append("missing or oversized: " + path)
            continue
        if not isinstance(entry, dict) or entry.get("before_sha256") is not None or entry.get("after_sha256") != hashlib.sha256(data).hexdigest():
            issues.append("hash mismatch: " + path)
    if set(files) - set(expected):
        issues.append("unexpected files")
    return {"ok": not issues, "issues": issues, "runtime": "not_run"}
