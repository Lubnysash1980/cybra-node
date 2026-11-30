#!/usr/bin/env python3
"""EvoSafe: read-only comparison against explicit compatible baseline evidence."""
import importlib.util
import json
import math
import os
import re
from pathlib import Path

ROOT = Path(os.environ.get("CYBRA_ROOT", Path(__file__).resolve().parents[1])).resolve()
METRIC = "verified_required_manifest_percent"

def compare(current, baseline):
    result = {"mode": "review_only", "metric": METRIC, "delta_pp": None,
              "automatic_rollback": False, "automatic_commit": False,
              "runtime_verified": False}
    def valid_score(x):
        return type(x) in (int, float) and math.isfinite(x) and 0 <= x <= 100
    if not isinstance(current, dict) or current.get("metric") != METRIC or not valid_score(current.get("score")):
        return {**result, "status": "blocked_current"}
    if (not isinstance(baseline, dict) or baseline.get("metric") != METRIC or
            not valid_score(baseline.get("score")) or not isinstance(baseline.get("commit"), str) or
            not re.fullmatch(r"[0-9a-f]{40}", baseline["commit"]) or
            not isinstance(baseline.get("required"), int) or
            baseline["required"] != current.get("required") or baseline["required"] <= 0):
        return {**result, "status": "blocked_baseline"}
    delta = round(current["score"] - baseline["score"], 2)
    status = "review_regression" if delta <= -3 else "review_progress" if delta >= 3 else "within_threshold"
    return {**result, "status": status, "delta_pp": delta,
            "baseline_commit": baseline["commit"], "baseline_authenticity": "not_verified"}

def report(root=ROOT):
    spec = importlib.util.spec_from_file_location("absolute_state", Path(__file__).with_name("cybra-absolute-state.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    current = module.report(root)
    path = root / "state/evo_safe_baseline.json"
    try:
        if path.is_symlink() or path.parent.is_symlink() or path.stat().st_size > 65536:
            raise ValueError("invalid baseline path or size")
        baseline = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        baseline = None
    return compare(current, baseline)

def main():
    result = report()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result["status"].startswith("blocked_") else 0

if __name__ == "__main__":
    raise SystemExit(main())
