"""Index supplied CI evidence by exact SHA; authenticity is not inferred."""
import re

def audit(commit, required_checks, reports):
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("exact commit SHA required")
    if not required_checks or len(set(required_checks)) != len(required_checks):
        raise ValueError("unique checks required")
    entries = []
    for name in required_checks:
        rows = [r for r in reports if r.get("name") == name]
        exact = [r for r in rows if r.get("sha") == commit]
        if not exact:
            status = "stale" if rows else "missing"
        elif len(exact) != 1:
            status = "ambiguous"
        elif exact[0].get("conclusion") == "success" and type(exact[0].get("run_id")) is int and exact[0]["run_id"] > 0:
            status = "reported_success"
        else:
            status = "not_passed"
        entries.append({"check":name,"status":status})
    return {"all_reported_success":all(x["status"]=="reported_success" for x in entries),
            "entries":entries,"authenticity_verified":False}
