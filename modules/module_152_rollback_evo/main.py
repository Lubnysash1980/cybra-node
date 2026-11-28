#!/usr/bin/env python3
"""Read-only rollback candidate planner. Never extracts or restores an archive."""
from __future__ import annotations
import json
import os
import tarfile
from pathlib import Path, PurePosixPath

ROOT = Path(os.environ.get("CYBRA_ROOT", Path(__file__).resolve().parents[2])).expanduser().resolve()
SCAN_ROOTS = ("backups", "state", "out")
MAX_ARCHIVES = 100
MAX_MEMBERS = 50000
MAX_UNPACKED_BYTES = 512 * 1024**2


def audit_archive(path: Path) -> dict:
    try:
        if path.stat().st_size > 512 * 1024**2:
            return {"path": str(path), "safe": False, "reason": "archive_size_limit_exceeded"}
        count = 0
        total = 0
        unsafe = []
        with tarfile.open(path, "r|*") as archive:
            for member in archive:
                count += 1
                if count > MAX_MEMBERS:
                    return {"path": str(path), "safe": False, "reason": "member_limit_exceeded"}
                name = PurePosixPath(member.name)
                if name.is_absolute() or ".." in name.parts or member.issym() or member.islnk() or member.isdev():
                    unsafe.append(member.name)
                if member.isfile():
                    total += max(0, member.size)
                    if total > MAX_UNPACKED_BYTES:
                        return {"path": str(path), "safe": False, "reason": "unpacked_size_limit_exceeded",
                                "members": count, "unpacked_bytes": total}
        return {"path": str(path), "safe": not unsafe,
                "reason": "unsafe_member_paths_or_links" if unsafe else "archive_readable",
                "members": count, "unpacked_bytes": total,
                "unsafe_members": unsafe[:20]}
    except (OSError, tarfile.TarError) as exc:
        return {"path": str(path), "safe": False, "reason": type(exc).__name__}


def build_plan(root: Path | None = None) -> dict:
    base = (root or ROOT).resolve()
    candidates = []
    for name in SCAN_ROOTS:
        directory = base / name
        if not directory.is_dir():
            continue
        for current, dirs, files in os.walk(directory, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not (Path(current) / d).is_symlink())
            for filename in sorted(files):
                path = Path(current) / filename
                if path.is_symlink() or not filename.lower().endswith((".tar", ".tar.gz", ".tgz")):
                    continue
                candidates.append(path)
                if len(candidates) >= MAX_ARCHIVES:
                    break
            if len(candidates) >= MAX_ARCHIVES:
                break
        if len(candidates) >= MAX_ARCHIVES:
            break
    audited = [audit_archive(path) for path in candidates]
    return {
        "schema": "cybra.rollback-plan.v1",
        "mode": "plan_only",
        "root": str(base),
        "archives_found": len(audited),
        "safe_candidates": sum(1 for item in audited if item["safe"]),
        "rejected": sum(1 for item in audited if not item["safe"]),
        "archives": audited,
        "restore_performed": False,
        "limitations": [
            "No archive was extracted or restored.",
            "A readable archive is not a trusted Golden Dump without a signed manifest and per-file hashes.",
            "Manual review and a current-state backup are required before any restore implementation is enabled."
        ]
    }


def main() -> int:
    report = build_plan()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["archives_found"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
