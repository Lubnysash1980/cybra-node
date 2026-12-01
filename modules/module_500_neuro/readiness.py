#!/usr/bin/env python3
"""Evidence-based CYBRA TRUE_100 readiness report. Never changes item statuses."""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "readiness" / "true100_manifest.json"
VALID = {"verified", "partial", "blocked", "not_started", "unverified"}

def calculate(data):
    items = [item for group in data["workstreams"] for item in group["items"]]
    invalid = []
    for item in items:
        if item.get("status") not in VALID:
            invalid.append(f"{item.get('id')}: invalid status")
        if item.get("status") == "verified" and not item.get("evidence"):
            invalid.append(f"{item.get('id')}: verified without evidence")
        for key in ("id", "name", "priority", "required", "acceptance"):
            if key not in item:
                invalid.append(f"{item.get('id', '?')}: missing {key}")
    required = [item for item in items if item.get("required")]
    if not required:
        invalid.append("no required readiness checks")
    verified = [item for item in required if item["status"] == "verified" and item.get("evidence")]
    blockers = [item for item in required if item not in verified]
    score = round(100 * len(verified) / max(1, len(required)), 2)
    return {
        "schema": "cybra.true100-readiness-report.v1",
        "manifest": str(MANIFEST.relative_to(ROOT)),
        "total_items": len(items),
        "required_items": len(required),
        "verified_required": len(verified),
        "remaining_required": len(blockers),
        "readiness_percent": score,
        "true100": not blockers and not invalid,
        "invalid_manifest_entries": invalid,
        "by_status": {s: sum(1 for i in items if i["status"] == s) for s in sorted(VALID)},
        "blockers": [{"id": i["id"], "name": i["name"], "status": i["status"],
                      "priority": i["priority"], "acceptance": i["acceptance"],
                      "evidence": i.get("evidence", [])} for i in blockers],
        "rule": data["completion_rule"]
    }

def main():
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    report = calculate(data)
    out = ROOT / "readiness" / "true100_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(out)
    print(json.dumps({k: report[k] for k in ("total_items", "required_items",
          "verified_required", "remaining_required", "readiness_percent", "true100", "by_status")},
          ensure_ascii=False, indent=2))
    return 0 if report["true100"] else 2

if __name__ == "__main__":
    raise SystemExit(main())
