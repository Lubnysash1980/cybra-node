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
from datetime import datetime, timezone
from collections import defaultdict
from pathlib import Path

ROOT = Path(os.environ.get("CYBRA_ROOT", Path(__file__).resolve().parents[2])).expanduser().resolve()
SKIP = {".git", "node_modules", ".venv", "__pycache__", ".pytest_cache", "vendor"}
SCAN_ROOTS = ("modules", "bin", "config", "src", "test", "catalog", "readiness", "logs", "state", "backups")
MAX_FILES = 50000
UNITS = (("B", 1), ("KiB", 1024), ("MiB", 1024**2), ("GiB", 1024**3), ("TiB", 1024**4))


def bit_units(bits: int) -> dict:
    bits = max(0, int(bits))
    decimal_units = (("bit", 1), ("kbit", 1000), ("Mbit", 1000**2),
                     ("Gbit", 1000**3), ("Tbit", 1000**4))
    binary_units = (("bit", 1), ("Kibit", 1024), ("Mibit", 1024**2),
                    ("Gibit", 1024**3), ("Tibit", 1024**4))
    def convert(units):
        unit, scale = units[0]
        for candidate, factor in units:
            if bits >= factor:
                unit, scale = candidate, factor
        return {"value": round(bits / scale, 3), "unit": unit}
    return {"bits": bits, "decimal": convert(decimal_units), "binary": convert(binary_units)}


def size_unit(value: int) -> dict:
    value = max(0, int(value))
    unit, scale = UNITS[0]
    for candidate, factor in UNITS:
        if value >= factor:
            unit, scale = candidate, factor
    return {"bytes": value, "bits": value * 8, "unit": unit,
            "value": round(value / scale, 3), "bit_units": bit_units(value * 8)}


def image_metadata(path: Path) -> dict | None:
    """Read dimensions and declared pixel depth from PNG/GIF/JPEG headers only."""
    try:
        with path.open("rb") as stream:
            head = stream.read(26)
            if head.startswith(b"\x89PNG\r\n\x1a\n") and len(head) >= 26 and head[12:16] == b"IHDR":
                width, height = struct.unpack(">II", head[16:24])
                bit_depth, color_type = head[24], head[25]
                channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
                if width and height:
                    bpp = bit_depth * channels if channels and bit_depth else None
                    pixels = width * height
                    return {"pixels": pixels, "bits_per_pixel": bpp,
                            "pixel_bits": pixels * bpp if bpp else None,
                            "format": "PNG"}
            if head[:6] in (b"GIF87a", b"GIF89a") and len(head) >= 13:
                width, height = struct.unpack("<HH", head[6:10])
                packed = head[10]
                if width and height:
                    bpp = (packed & 0x07) + 1 if packed & 0x80 else None
                    pixels = width * height
                    return {"pixels": pixels, "bits_per_pixel": bpp,
                            "pixel_bits": pixels * bpp if bpp else None,
                            "format": "GIF"}
            if head[:2] == b"\xff\xd8":
                stream.seek(2)
                sof = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                       0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
                scanned = 0
                while scanned < 1024 * 1024:
                    prefix = stream.read(1)
                    if not prefix:
                        break
                    scanned += 1
                    if prefix != b"\xff":
                        continue
                    marker_byte = stream.read(1)
                    scanned += len(marker_byte)
                    while marker_byte == b"\xff":
                        marker_byte = stream.read(1)
                        scanned += len(marker_byte)
                    if not marker_byte:
                        break
                    marker = marker_byte[0]
                    if marker in {0xD8, 0xD9, 0x01, *range(0xD0, 0xD8)}:
                        continue
                    length_raw = stream.read(2)
                    scanned += len(length_raw)
                    if len(length_raw) != 2:
                        break
                    length = struct.unpack(">H", length_raw)[0]
                    if length < 2 or scanned + length > 1024 * 1024:
                        break
                    if marker in sof and length >= 8:
                        dims = stream.read(6)
                        if len(dims) != 6:
                            break
                        precision = dims[0]
                        height, width = struct.unpack(">HH", dims[1:5])
                        components = dims[5]
                        if width and height:
                            bpp = precision * components if precision and components else None
                            pixels = width * height
                            return {"pixels": pixels, "bits_per_pixel": bpp,
                                    "pixel_bits": pixels * bpp if bpp else None,
                                    "format": "JPEG"}
                        break
                    stream.seek(length - 2, 1)
                    scanned += length - 2
    except OSError:
        return None
    return None


def image_pixels(path: Path) -> int | None:
    """Compatibility helper returning only the pixel count."""
    metadata = image_metadata(path)
    return metadata["pixels"] if metadata else None


def derive_complexity(total_bytes: int, available_ram_bytes: int | None,
                      telemetry: dict | None) -> dict:
    """Recommend a bounded level from measured workload footprint + fresh server telemetry."""
    keys = ("ram_pct", "cpu_pct", "disk_pct")
    valid = (isinstance(telemetry, dict)
             and telemetry.get("telemetry_complete") is True
             and all(isinstance(telemetry.get(key), (int, float))
                     and not isinstance(telemetry.get(key), bool)
                     and 0 <= float(telemetry[key]) <= 100 for key in keys))
    if not valid:
        return {"level": 1, "name": "SAFE_MINIMAL", "pressure_pct": 100.0,
                "workload_pct_of_available_ram": None, "telemetry_complete": False,
                "reason": "missing_or_invalid_resource_telemetry"}
    if not isinstance(available_ram_bytes, int) or available_ram_bytes <= 0:
        return {"level": 1, "name": "SAFE_MINIMAL", "pressure_pct": 100.0,
                "workload_pct_of_available_ram": None, "telemetry_complete": False,
                "reason": "available_ram_unavailable"}
    workload_pct = min(100.0, max(0, total_bytes) / available_ram_bytes * 100.0)
    pressure = max([float(telemetry[key]) for key in keys] + [workload_pct])
    thresholds = ((92, 1), (85, 2), (78, 3), (70, 4), (62, 5), (52, 6))
    level = next((candidate for limit, candidate in thresholds if pressure >= limit), 7)
    names = {1: "SAFE_MINIMAL", 2: "LOW", 3: "GUARDED", 4: "NORMAL",
             5: "ADVANCED", 6: "HIGH", 7: "MAX"}
    return {"level": level, "name": names[level], "pressure_pct": round(pressure, 1),
            "workload_pct_of_available_ram": round(workload_pct, 3),
            "telemetry_complete": True, "reason": "resource_and_workload_pressure"}


def read_available_ram_bytes() -> int | None:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def read_level_telemetry() -> dict | None:
    path = ROOT / "state" / "7levels_state.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        stamp = data.get("updated")
        if not isinstance(stamp, str):
            return None
        parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - parsed.astimezone(timezone.utc)).total_seconds()
        if age < 0 or age > 180:
            return None
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, TypeError):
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
    scan_truncated = False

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
                        scan_truncated = True
                        break
                if scan_truncated:
                    break
        for path in candidates:
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                rel = path.relative_to(ROOT)
                size = path.stat().st_size
                files.append((rel, size, image_metadata(path)))
            except OSError as exc:
                errors.append({"path": str(path), "error": type(exc).__name__})
        if len(files) >= MAX_FILES:
            break

    totals = defaultdict(int)
    counts = defaultdict(int)
    pixels = 0
    pixel_bits = 0
    pixel_bits_known = False
    image_count = 0
    module_totals = defaultdict(int)
    for rel, size, pixel_meta in files:
        group = classify(rel)
        totals[group] += size
        counts[group] += 1
        if group == "module":
            module = rel.parts[1] if len(rel.parts) > 1 else "modules"
            module_totals[module] += size
        if pixel_meta is not None:
            pixels += pixel_meta["pixels"]
            image_count += 1
            if pixel_meta["pixel_bits"] is not None:
                pixel_bits += pixel_meta["pixel_bits"]
                pixel_bits_known = True

    total_bytes = sum(size for _, size, _ in files)
    total_dirs = directory_count
    complexity = derive_complexity(total_bytes, read_available_ram_bytes(), read_level_telemetry())
    largest_modules = sorted(module_totals.items(), key=lambda item: item[1], reverse=True)[:20]
    top_module_sizes = dict(sorted(largest_modules))
    return {
        "schema": "cybra.scale-probe.v1",
        "root": str(ROOT),
        "read_only": True,
        "limits": {"max_files": MAX_FILES, "files_truncated": scan_truncated or len(files) >= MAX_FILES},
        "units": {"base": 1024, "size": size_unit(total_bytes)},
        "complexity": complexity,
        "levels": [
            {"level": 0, "name": "raw_bits_and_pixels", "files": len(files),
             "bits": total_bytes * 8, "image_files": image_count, "pixel_count": pixels,
             "uncompressed_pixel_bits": pixel_bits if pixel_bits_known else None,
             "uncompressed_pixel_bit_units": bit_units(pixel_bits) if pixel_bits_known else None,
             "note": "pixel dimensions/depth are header metadata; uncompressed pixel bits are estimated; no decoding"},
            {"level": 1, "name": "file_and_directory", "directories": total_dirs,
             "files": len(files), "bytes": total_bytes},
            {"level": 2, "name": "module", "module_count": len(module_totals),
             "groups": top_module_sizes, "omitted_modules": max(0, len(module_totals) - len(top_module_sizes))},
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
        "largest_modules": [{"module": key, **size_unit(value)} for key, value in largest_modules],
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
