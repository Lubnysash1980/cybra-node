#!/usr/bin/env python3
"""CYBRA scale probe: read-only evidence from bits/files through system levels.

Scans repository metadata only. It never opens secrets for display, follows no
symlinks, mutates no files, and caps the number of entries inspected.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
from collections import defaultdict
from pathlib import Path

ROOT = Path(os.environ.get("CYBRA_ROOT", Path(__file__).resolve().parents[2])).expanduser().resolve()
SKIP = {".git", "node_modules", ".venv", "__pycache__", ".pytest_cache", "vendor"}
SCAN_ROOTS = ("modules", "bin", "config", "src", "test", "catalog", "readiness", "logs", "state", "backups")
MAX_FILES = 50000
UNITS = (("B", 1), ("KiB", 1024), ("MiB", 1024**2), ("GiB", 1024**3), ("TiB", 1024**4))


def size_unit(value: int) -> dict:
    value = max(0, int(value))
    unit, scale = UNITS[0]
    for candidate, factor in UNITS:
        if value >= factor:
            unit, scale = candidate, factor
    return {"bytes": value, "bits": value * 8, "unit": unit,
            "value": round(value / scale, 3)}


def image_pixels(path: Path) -> int | None:
    """Read dimensions for PNG/GIF without decoding pixels or loading whole files."""
    try:
        with path.open("rb") as stream:
            head = stream.read(24)
            if head.startswith(b"\x89PNG\r\n\x1a\n") and len(head) >= 24:
                width, height = struct.unpack(">II", head[16:24])
                return width * height if width and height else None
            if head[:6] in (b"GIF87a", b"GIF89a") and len(head) >= 10:
                width, height = struct.unpack("<HH", head[6:10])
                return width * height if width and height else None
    except OSError:
        return None
    return None


def classify(path: Path) -> str:
    parts = path.parts
    if parts and parts[0] == "modules":
        return "module"
    if parts and parts[0] in {"logs", "state", "backups"}:
        return "data_storage"
    if parts and parts[0] in {"config", "bin"}:
        return "service_runtime"
    if parts and parts[0] in {"src", "test"}:
        return "code_contracts"
    return "system_metadata"


def scan() -> dict:
    files = []
    errors = []
    directory_count = 0

    def walk_error(exc):
        errors.append({"path": getattr(exc, "filename", None) or "unknown", "error": type(exc).__name__})
    for root_name in SCAN_ROOTS:
        base = ROOT / root_name
        if not base.exists():
            continue
        if base.is_file():
            candidates = [base]
        else:
            candidates = []
            for current, dirs, names in os.walk(base, followlinks=False, onerror=walk_error):
                directory_count += 1
                dirs[:] = sorted(d for d in dirs if d not in SKIP and not (Path(current) / d).is_symlink())
                for name in sorted(names):
                    candidates.append(Path(current) / name)
                    if len(candidates) + len(files) >= MAX_FILES:
                        break
                if len(candidates) + len(files) >= MAX_FILES:
                    break
        for path in candidates:
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                rel = path.relative_to(ROOT)
                size = path.stat().st_size
                files.append((rel, size, image_pixels(path)))
            except OSError as exc:
                errors.append({"path": str(path), "error": type(exc).__name__})
        if len(files) >= MAX_FILES:
            break

    totals = defaultdict(int)
    counts = defaultdict(int)
    pixels = 0
    image_count = 0
    module_totals = defaultdict(int)
    for rel, size, pixel_count in files:
        group = classify(rel)
        totals[group] += size
        counts[group] += 1
        if group == "module":
            module = rel.parts[1] if len(rel.parts) > 1 else "modules"
            module_totals[module] += size
        if pixel_count is not None:
            pixels += pixel_count
            image_count += 1

    total_bytes = sum(size for _, size, _ in files)
    total_dirs = directory_count
    return {
        "schema": "cybra.scale-probe.v1",
        "root": str(ROOT),
        "read_only": True,
        "limits": {"max_files": MAX_FILES, "files_truncated": len(files) >= MAX_FILES},
        "units": {"base": 1024, "size": size_unit(total_bytes)},
        "levels": [
            {"level": 0, "name": "raw_bits_and_pixels", "files": len(files),
             "bits": total_bytes * 8, "image_files": image_count, "pixel_count": pixels,
             "note": "pixel dimensions are metadata-only for PNG/GIF; no pixel decoding"},
            {"level": 1, "name": "file_and_directory", "directories": total_dirs,
             "files": len(files), "bytes": total_bytes},
            {"level": 2, "name": "module", "groups": dict(sorted(module_totals.items()))},
            {"level": 3, "name": "service_runtime", "files": counts["service_runtime"],
             "bytes": totals["service_runtime"]},
            {"level": 4, "name": "data_storage", "files": counts["data_storage"],
             "bytes": totals["data_storage"]},
            {"level": 5, "name": "server_repository", "files": len(files),
             "bytes": total_bytes, "errors": len(errors)},
            {"level": 6, "name": "system", "groups": dict(sorted(totals.items()))},
            {"level": 7, "name": "evolution", "readiness_manifest_present":
             (ROOT / "readiness" / "true100_manifest.json").is_file(),
             "evidence_report_present": (ROOT / "readiness" / "true100_report.json").is_file()},
        ],
        "groups": {key: {"files": counts[key], **size_unit(totals[key])}
                   for key in sorted(totals)},
        "largest_modules": [{"module": key, **size_unit(value)}
                            for key, value in sorted(module_totals.items(),
                            key=lambda item: item[1], reverse=True)[:20]],
        "scan_errors": errors[:100],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only CYBRA hierarchical scale probe")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    args = parser.parse_args()
    report = scan()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if not report["limits"]["files_truncated"] and not report["scan_errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
