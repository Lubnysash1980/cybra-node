"""Fail-closed synthetic export and repository integrity guard for SYNC-04.

This script never calls a network API, reads secrets, or accesses production.
Input must be a JSON array of synthetic rows with explicitly permitted fields.
"""
import hashlib
import json
import sys
from pathlib import Path

FIELDS = ("order_id", "listing_id", "created_at", "delivery_status")
MARKER = "SYNTHETIC_ONLY"

def sha256(blob):
    return hashlib.sha256(blob).hexdigest()

def sanitize(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("nonempty synthetic array required")
    clean = []
    for row in rows:
        if not isinstance(row, dict) or row.get("_source") != MARKER:
            raise ValueError("missing synthetic-only provenance marker")
        if any(k not in row for k in FIELDS):
            raise ValueError("missing required field")
        if any(not isinstance(row[k], str) or not row[k] for k in FIELDS):
            raise ValueError("invalid field")
        clean.append({k: row[k] for k in FIELDS})
    ids = [r["order_id"] for r in clean]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate source IDs")
    return sorted(clean, key=lambda r: (r["created_at"], r["order_id"]), reverse=True)

def export(source, destination):
    rows = sanitize(json.loads(Path(source).read_text(encoding="utf-8")))
    blob = (json.dumps(rows, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    path = Path(destination)
    if path.exists():
        raise FileExistsError("refusing to overwrite existing export")
    path.write_bytes(blob)
    return {"record_count": len(rows), "sha256": sha256(blob)}

def self_test():
    import tempfile
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        source, dest = root/"input.json", root/"output.json"
        valid = [{"_source":MARKER, "order_id":"synthetic-o1", "listing_id":"synthetic-a1",
                  "created_at":"2026-12-10T00:00:00Z", "delivery_status":"pending",
                  "private_email":"must-not-export@example.invalid"}]
        source.write_text(json.dumps(valid))
        result = export(source, dest)
        assert result["record_count"] == 1
        assert result["sha256"] == sha256(dest.read_bytes())
        assert "private_email" not in dest.read_text()
        try: export(source, dest)
        except FileExistsError: pass
        else: raise AssertionError("overwrote export")
        for rows in ([], [dict(valid[0], _source="REAL")], valid+valid,
                     [dict(valid[0], order_id="")]):
            source.write_text(json.dumps(rows))
            try: sanitize(json.loads(source.read_text()))
            except ValueError: pass
            else: raise AssertionError("unsafe export accepted")
    print("6 synthetic export guard checks passed")

if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "--self-test":
        self_test()
    elif len(sys.argv) == 3:
        try:
            print(json.dumps(export(sys.argv[1], sys.argv[2])))
        except (ValueError, OSError, json.JSONDecodeError) as error:
            print("EXPORT REJECTED:", error, file=sys.stderr)
            sys.exit(2)
    else:
        sys.exit("Usage: python3 qa/synthetic_board_export.py --self-test | input.json output.json")
