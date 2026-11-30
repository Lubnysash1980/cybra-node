#!/usr/bin/env python3
"""Local FIDIC draft schema and read-only structural validation; no signing."""
import argparse
import json
import math
import os
import re
import time
from pathlib import Path

ROOT = Path(os.environ.get("CYBRA_ROOT", Path(__file__).resolve().parents[1])).resolve()

def contract_path(cid, root=ROOT):
    if not isinstance(cid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", cid):
        raise ValueError("invalid contract ID")
    directory = root / "data/fidic"
    path = directory / (cid + ".json")
    if any(p.is_symlink() for p in (root / "data", directory, path)):
        raise ValueError("linked contract path")
    return path

def create_fidic_draft(cid, root=ROOT):
    path = contract_path(cid, root)
    draft = {"fidic_cid": cid, "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "state": "DRAFT", "general_conditions": {"type": "Red Book", "engineer": "TBD",
             "employer": "TBD", "contractor": "TBD"}, "particular_conditions": {},
             "boq": [], "payment_terms": {"currency": "UAH", "advance_percent": None,
             "retention_percent": None}}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(draft, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return draft

def validate_contract(cid, root=ROOT):
    path = contract_path(cid, root)
    if not path.is_file() or path.stat().st_size > 1_000_000:
        raise ValueError("contract unavailable or oversized")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("fidic_cid") != cid:
        raise ValueError("invalid contract identity")
    errors = []
    conditions = data.get("general_conditions")
    if not isinstance(conditions, dict):
        conditions = {}
    for field in ("employer", "contractor"):
        value = conditions.get(field)
        if not isinstance(value, str) or not value.strip() or value.strip().upper() == "TBD":
            errors.append("missing " + field)
    boq = data.get("boq")
    if not isinstance(boq, list) or not boq or len(boq) > 1000:
        errors.append("BOQ must contain 1-1000 items")
    else:
        for i, item in enumerate(boq, 1):
            for field in ("qty", "rate"):
                value = item.get(field) if isinstance(item, dict) else None
                if type(value) not in (int, float) or not 0 < value <= 1e12:
                    errors.append(f"BOQ {i}: invalid {field}")
    return {"id": cid, "structural_validation": "fail" if errors else "pass",
            "errors": errors, "state_changed": False, "legal_validation": False,
            "signed": False, "payment_executed": False}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["create", "validate"])
    parser.add_argument("cid")
    args = parser.parse_args()
    try:
        result = create_fidic_draft(args.cid) if args.action == "create" else validate_contract(args.cid)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if result.get("structural_validation") == "fail" else 0
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"status": "blocked", "reason": type(exc).__name__}))
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
