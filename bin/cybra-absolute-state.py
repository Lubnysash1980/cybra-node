#!/usr/bin/env python3
"""Absolute State: read-only evidence report, not live runtime telemetry."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CYBRA_ROOT", Path(__file__).resolve().parents[1])).resolve()
METRIC = "verified_required_manifest_percent"

def report(root=ROOT):
    path = root / "readiness/true100_manifest.json"
    try:
        if path.is_symlink() or path.parent.is_symlink() or path.stat().st_size > 2_000_000:
            raise ValueError("invalid manifest path or size")
        data = json.loads(path.read_text(encoding="utf-8"))
        items = [i for group in data["workstreams"] for i in group["items"]]
        ids = [i["id"] for i in items]
        if len(set(ids)) != len(ids) or any(type(i["required"]) is not bool for i in items):
            raise ValueError("invalid item IDs or required flags")
        allowed = {"verified", "partial", "blocked", "not_started", "unverified"}
        if any(i["status"] not in allowed or
               (i["status"] == "verified" and not i.get("evidence")) for i in items):
            raise ValueError("invalid status or missing evidence")
        required = [i for i in items if i["required"]]
        if not required:
            raise ValueError("no required items")
        verified = sum(i["status"] == "verified" for i in required)
        return {"metric": METRIC, "status": "manifest_report_only",
                "score": round(100 * verified / len(required), 2),
                "verified": verified, "required": len(required),
                "runtime_verified": False, "true100": False,
                "blockers": [i["id"] for i in required if i["status"] != "verified"]}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"metric": METRIC, "status": "blocked_manifest",
                "score": None, "runtime_verified": False, "true100": False,
                "error": type(exc).__name__}

def main():
    result = report()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["score"] is not None else 2

if __name__ == "__main__":
    raise SystemExit(main())
