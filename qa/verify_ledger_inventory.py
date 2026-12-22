#!/usr/bin/env python3
"""Independent, read-only acceptance inventory and filesystem reference validator.

This is the authoritative 50-ID shape check; missing test coverage is checked
separately by qa/ledger_coverage.py. No network access or state mutation.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
EXPECTED_COUNTS = {"mapping": 8, "init": 10, "core": 8, "escrow": 8,
                   "bank": 6, "qr": 5, "dump": 5}


def expected_ids():
    return {f"ledger.{component}.{number:02d}"
            for component, count in EXPECTED_COUNTS.items()
            for number in range(1, count + 1)}


def inventory_rows(mapping, components, dependencies):
    return [
        {"id": f"ledger.{components[group][0]}.{index:02d}",
         "group": group, "scenario": scenario, "implementation": components[group][1],
         "dependencies": dependencies.get(group, ()), "test": test}
        for group, scenarios in mapping.items()
        for index, (scenario, test) in enumerate(scenarios.items(), 1)
    ]


def validate_references(row, root=ROOT):
    errors = []
    source = row.get("implementation")
    if not isinstance(source, str) or not source or not (root / source).is_file():
        errors.append(f"{row.get('id')}: missing implementation reference")
    deps = row.get("dependencies")
    if not isinstance(deps, (tuple, list)) or not deps:
        errors.append(f"{row.get('id')}: missing dependency reference")
    else:
        for dependency in deps:
            if not isinstance(dependency, str) or not (root / dependency).is_file():
                errors.append(f"{row.get('id')}: invalid dependency reference: {dependency}")
    return errors


def validate_inventory(rows):
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        return ["invalid inventory rows"]
    ids = [row.get("id") for row in rows]
    if any(not isinstance(key, str) for key in ids):
        return ["invalid canonical ID"]
    bindings = [row.get("test") for row in rows]
    expected = expected_ids()
    actual = set(ids)
    errors = []
    if any(not isinstance(test, str) or not test.strip() for test in bindings):
        errors.append("missing canonical test binding")
    elif len(set(bindings)) != len(bindings):
        errors.append("duplicate canonical test binding")
    if len(ids) != len(actual):
        errors.append("duplicate canonical ID")
    if expected != actual:
        errors.append(f"canonical inventory mismatch: missing={sorted(expected-actual)}, extra={sorted(actual-expected)}")
    return errors


def verify():
    from qa.ledger_coverage import COMPONENTS, DEPENDENCY_PATHS, MAPPING
    rows = inventory_rows(MAPPING, COMPONENTS, DEPENDENCY_PATHS)
    errors = validate_inventory(rows)
    for row in rows:
        errors.extend(validate_references(row))
    return {"status": "verified" if not errors else "failed",
            "rows": len(rows), "errors": errors}


if __name__ == "__main__":
    result = verify()
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(0 if result["status"] == "verified" else 1)
