#!/usr/bin/env python3
"""CYBRA end-to-end NEURO/IT/Parliament/EVO cycle coordinator.

Default operation is diagnostic and queue-building only. It never edits live
source, approves Parliament proposals, signs, deploys, changes PM2, or restarts.
Actual code application remains in NEURO after Parliament approval; NEURO owns
the Golden Dump, 3% gate, tests, restart and rollback sequence.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("CYBRA_ROOT", Path(__file__).resolve().parents[2])).expanduser().resolve()
MODULES = ROOT / "modules"
NEURO_DIR = ROOT / "neuro"
STATE = NEURO_DIR / "cycle"
TASK_DIR = MODULES / "module_405_task_engine" / "data" / "tasks"
PARLIAMENT_TASK_DIR = MODULES / "module_121_parlament" / "data" / "tasks"
MAX_TASKS = 5000
MAX_REPAIR_ATTEMPTS = 3
TASK_ID_RE = re.compile(r"\bT-\d+-[a-f0-9]{8}\b", re.I)
TERMINAL = {"done", "completed", "applied", "closed", "resolved"}
FAILED = {"failed", "test_failed", "error", "crashed", "cancelled", "abandoned"}
BLOCKED = {"blocked", "veto", "rejected", "permission_denied", "restricted", "awaiting_approval"}
STALE = {"stale", "obsolete", "not_relevant", "deprecated", "outdated"}

class CycleError(RuntimeError):
    pass

def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

def _run(argv: list[str], timeout: int = 90, output_limit: int = 12000) -> dict[str, Any]:
    try:
        p = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True,
                           timeout=timeout, shell=False)
        return {"ok": p.returncode == 0, "returncode": p.returncode,
                "stdout": p.stdout[-output_limit:], "stderr": p.stderr[-4000:]}
    except subprocess.TimeoutExpired as exc:
        return {"ok": False, "returncode": 124, "stdout": str(exc.stdout or "")[-min(output_limit, 12000):],
                "stderr": "timeout"}
    except OSError as exc:
        return {"ok": False, "returncode": 127, "stdout": "", "stderr": str(exc)}

def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError, UnicodeError):
        return None

def load_tasks() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for folder in (TASK_DIR, PARLIAMENT_TASK_DIR):
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.json"))[:MAX_TASKS]:
            item = _read_json(path)
            if not item:
                continue
            tid = str(item.get("id") or item.get("task_id") or path.stem)
            if tid in seen:
                continue
            seen.add(tid)
            item["_record_path"] = str(path.relative_to(ROOT))
            item["_task_id"] = tid
            out.append(item)
    return out

def git_commit_index(limit: int = 1500) -> dict[str, Any]:
    """Index local Git history; associate commits by explicit task ID or target path."""
    result = _run(["git", "log", "--all", f"--max-count={max(1, min(limit, 5000))}",
                   "--format=@@%H%x09%s%x09%b", "--name-only"], timeout=60, output_limit=2_000_000)
    if not result["ok"]:
        return {"ok": False, "error": result["stderr"] or result["stdout"], "commits": []}
    commits: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in result["stdout"].splitlines():
        if line.startswith("@@"):
            if current:
                commits.append(current)
            parts = line[2:].split("\t", 2)
            current = {"sha": parts[0], "subject": parts[1] if len(parts) > 1 else "",
                       "body": parts[2] if len(parts) > 2 else "", "files": []}
        elif current and line.strip() and not line.startswith(" "):
            current["files"].append(line.strip())
    if current:
        commits.append(current)
    return {"ok": True, "commits": commits}

def map_tasks_to_commits(tasks: list[dict[str, Any]], index: dict[str, Any]) -> list[dict[str, Any]]:
    """Separate explicit provenance from weak path overlap; path alone is never proof."""
    commits = index.get("commits", [])
    mapped = []
    for task in tasks:
        tid = task["_task_id"]
        target = str(task.get("target") or (task.get("issue") or {}).get("target") or "")
        explicit = str(task.get("commit_sha") or task.get("commit") or "").lower()
        valid_explicit = bool(re.fullmatch(r"[a-f0-9]{7,64}", explicit))
        matches = []
        for commit in commits:
            text = commit["subject"] + "\n" + commit["body"]
            by_id = tid in text or tid in TASK_ID_RE.findall(text)
            by_sha = bool(valid_explicit and commit["sha"].lower().startswith(explicit))
            by_path = bool(target and target in commit["files"])
            if by_id or by_sha or by_path:
                match = "task_id" if by_id else ("commit_sha" if by_sha else "target_path")
                matches.append({"sha": commit["sha"], "subject": commit["subject"], "match": match})
        explicit_matches = [m for m in matches if m["match"] in {"task_id", "commit_sha"}]
        if explicit_matches:
            mapping_status = "mapped"
            provenance = "explicit_task_or_commit_reference"
        elif matches:
            mapping_status = "path_overlap"
            provenance = "path_overlap_only_not_completion_proof"
        else:
            mapping_status = "unmapped"
            provenance = "no_commit_evidence"
        mapped.append({"task_id": tid, "record": task.get("_record_path"),
                       "status": str(task.get("status", "unknown")).lower(),
                       "target": target, "commits": matches[:20],
                       "mapping_status": mapping_status, "provenance": provenance})
    return mapped

def _attempt_count(task: dict[str, Any]) -> int:
    raw = task.get("attempts", task.get("retry_count", 0))
    try:
        return max(0, int(raw))
    except (TypeError, ValueError, OverflowError):
        # Invalid retry metadata must not reset the retry budget.
        return MAX_REPAIR_ATTEMPTS


def classify_recovery(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Create assistance recommendations without mutating historical task records."""
    queue = []
    for task in tasks:
        status = str(task.get("status", "unknown")).lower()
        if status in TERMINAL:
            continue
        issue = task.get("issue") if isinstance(task.get("issue"), dict) else {}
        target = str(task.get("target") or issue.get("target") or "")
        record = task.get("_record_path")
        attempts = _attempt_count(task)
        category, action, reason = "review", "manual_review", "status requires inspection"
        if status in FAILED or any(x in status for x in ("fail", "crash", "timeout")):
            if attempts >= MAX_REPAIR_ATTEMPTS:
                category, action, reason = "blocked_assistance", "retry_budget_exhausted_manual_review", "repair retry budget exhausted; request human/Parliament assistance"
            else:
                category, action, reason = "neuro_repair_candidate", "create_new_neuro_patch_and_parliament_proposal", "retry only after diagnosis; source changes require NEURO + Parliament approval"
        elif status in BLOCKED or any(x in status for x in ("permission", "limit", "constraint", "veto")):
            category, action, reason = "blocked_assistance", "request_required_approval_or_missing_input", "blocked by policy, permission, vote, or external prerequisite; do not bypass"
        elif status in STALE or any(x in status for x in ("obsolete", "irrelevant", "deprecated")):
            category, action, reason = "stale_revalidation", "revalidate_scope_and_acceptance_criteria", "re-check whether the task is still relevant before reopening"
        elif status in {"created", "new", "pending", "in_progress", "running", "awaiting_approval", "skip_no_sandbox"}:
            category, action, reason = "unfinished", "resume_from_last_verified_checkpoint", "preserve prior evidence and continue from last verified stage"
        if category == "neuro_repair_candidate" and target:
            rel = Path(target)
            if rel.is_absolute() or ".." in rel.parts or not (ROOT / rel).resolve().is_relative_to(MODULES.resolve()):
                category, action, reason = "blocked_assistance", "manual_scope_review", "target is outside the permitted modules tree"
            elif not (ROOT / rel).is_file():
                category, action, reason = "stale_revalidation", "revalidate_missing_target", "target file no longer exists; do not recreate blindly"
        queue.append({"task_id": task["_task_id"], "record": record, "status": status,
                      "target": target, "category": category, "next_action": action,
                      "reason": reason, "attempts": attempts})
    return queue

def _json_command(script: Path, *args: str, timeout: int = 120, output_limit: int = 12000) -> dict[str, Any]:
    if not script.is_file():
        return {"ok": False, "error": f"missing component: {script}"}
    result = _run([sys.executable, str(script), *args], timeout=timeout, output_limit=output_limit)
    if not result["ok"]:
        return result
    try:
        payload = json.loads(result["stdout"])
        return {"ok": True, "result": payload}
    except ValueError:
        return {"ok": False, "error": "component returned invalid JSON",
                "stdout": result["stdout"][-2000:]}

def run_operability_controller() -> dict[str, Any]:
    """Read-only centralized controller check; never invokes auto_fix()."""
    script = MODULES / "module_320_controllers" / "controllers.py"
    result = _json_command(script, "json", timeout=120)
    if not result.get("ok"):
        return result
    items = result["result"]
    return {"ok": all(bool(x.get("ok")) for x in items),
            "checked": len(items), "passed": sum(bool(x.get("ok")) for x in items),
            "failed": [x for x in items if not x.get("ok")], "items": items}

def run_executor_plan() -> dict[str, Any]:
    """Ask Parliament executor for a plan only; never execute actions in the cycle."""
    script = MODULES / "module_121_parlament" / "executor.py"
    result = _json_command(script, "plan", timeout=120)
    if not result.get("ok"):
        return result
    payload = result["result"]
    valid = (isinstance(payload, dict) and payload.get("mode") == "plan_only"
             and isinstance(payload.get("total"), int)
             and isinstance(payload.get("counts"), dict)
             and isinstance(payload.get("items"), list))
    return {"ok": bool(valid), "mode": payload.get("mode") if isinstance(payload, dict) else None,
            "total": payload.get("total") if isinstance(payload, dict) else None,
            "counts": payload.get("counts") if isinstance(payload, dict) else None,
            "items": payload.get("items", []) if isinstance(payload, dict) else [],
            "error": None if valid else "executor did not return a valid plan_only report"}

def run_it_audit() -> dict[str, Any]:
    script = MODULES / "module_121_parlament" / "it_audit.py"
    if not script.is_file():
        return {"ok": False, "error": "Parliament IT audit missing"}
    return _run([sys.executable, str(script)], timeout=180)

def run_evo_gate() -> dict[str, Any]:
    """Read-only 3% comparison. Missing baseline is a hard block, never auto-created."""
    try:
        sys.path.insert(0, str(MODULES / "module_121_parlament"))
        import evolve
        import metrics
        baseline = evolve.load_baseline()
        if not baseline.get("metrics"):
            return {"ok": False, "state": "baseline_missing", "threshold_pct": 3.0,
                    "deviations": [], "message": "No trusted EVO baseline; fail closed"}
        current = metrics.collect()
        assessment = evolve.assess(current, baseline)
        deviations = assessment["regressions"]
        return {"ok": not bool(deviations), "state": "pass" if not deviations else "blocked",
                "threshold_pct": assessment["threshold_pct"], "deviations": deviations,
                "improvements": assessment["improvements"],
                "metrics_keys": sorted(current.keys())}
    except Exception as exc:
        return {"ok": False, "state": "error", "threshold_pct": 3.0,
                "deviations": [], "message": f"{type(exc).__name__}: {exc}"}

def run_scale_probe() -> dict[str, Any]:
    """Read-only bit/byte/pixel metadata and hierarchical storage inventory."""
    script = MODULES / "module_500_neuro" / "scale_probe.py"
    result = _json_command(script, "--json", timeout=180, output_limit=2_000_000)
    if not result.get("ok"):
        return result
    payload = result["result"]
    if not isinstance(payload, dict):
        return {"ok": False, "error": "scale probe returned a non-object report"}
    levels = payload.get("levels")
    size = (payload.get("units") or {}).get("size") if isinstance(payload.get("units"), dict) else None
    valid = (payload.get("schema") == "cybra.scale-probe.v1"
             and isinstance(levels, list) and len(levels) == 8
             and isinstance(size, dict) and isinstance(size.get("bytes"), int)
             and isinstance(payload.get("groups"), dict)
             and isinstance(payload.get("complexity"), dict)
             and isinstance(payload["complexity"].get("level"), int)
             and 1 <= payload["complexity"]["level"] <= 7
             and isinstance(payload.get("scan_errors"), list)
             and not payload.get("scan_errors")
             and isinstance(payload.get("limits"), dict)
             and payload["limits"].get("files_truncated") is False)
    return {"ok": bool(valid), "schema": payload.get("schema"),
            "units": payload.get("units"), "levels": levels,
            "complexity": payload.get("complexity"),
            "groups": payload.get("groups"),
            "largest_modules": payload.get("largest_modules"),
            "scan_errors": payload.get("scan_errors", []),
            "error": None if valid else "scale report schema, levels, or scan completeness invalid"}

def run_task_engine(limit: int) -> dict[str, Any]:
    """Run the Task Engine and validate its persisted result, not just its exit code."""
    module = MODULES / "module_405_task_engine"
    script = module / "engine.py"
    if not script.is_file():
        return {"ok": False, "error": "Task Engine missing"}
    started_at = time.time()
    execution = _run([sys.executable, str(script), "cycle", str(max(1, min(limit, 50)))], timeout=240)
    if not execution.get("ok"):
        return {"ok": False, "error": execution.get("stderr") or execution.get("stdout"), "execution": execution}
    stats_path = module / "data" / "stats.json"
    stats = _read_json(stats_path)
    try:
        if stats_path.stat().st_mtime < started_at - 1:
            return {"ok": False, "error": "Task Engine stats report is stale"}
    except OSError:
        return {"ok": False, "error": "Task Engine stats report is missing"}
    if not stats or not isinstance(stats.get("results"), dict):
        return {"ok": False, "error": "Task Engine did not write a valid stats report"}
    results = stats["results"]
    required = ("created", "tested", "applied", "failed", "skipped", "duplicates")
    if any(not isinstance(results.get(key), int) or results[key] < 0 for key in required):
        return {"ok": False, "error": "Task Engine stats schema is incomplete", "results": results}
    pending = results["skipped"]
    failed = results["failed"]
    return {"ok": failed == 0 and pending == 0,
            "executed": True, "issues_total": stats.get("issues_total"),
            "results": results, "pending_approval_or_sandbox": pending,
            "error": None if failed == 0 and pending == 0 else
                     f"Task Engine has failed={failed}, pending/skipped={pending}"}

def task_limit_for_complexity(requested: int, level: int, scale_ok: bool = True) -> int:
    """Bound Task Engine work by measured server complexity; L1 never starts it."""
    if (not scale_ok or not isinstance(level, int) or isinstance(level, bool)
            or not 1 <= level <= 7 or not isinstance(requested, int)
            or isinstance(requested, bool)):
        return 0
    limits = {1: 0, 2: 1, 3: 3, 4: 5, 5: 10, 6: 20, 7: 50}
    return min(max(0, requested), limits[level])


def cycle_is_complete(audit: dict[str, Any], controllers: dict[str, Any],
                      executor: dict[str, Any], gate: dict[str, Any],
                      index: dict[str, Any], engine: dict[str, Any],
                      scale: dict[str, Any], recovery: list[dict[str, Any]]) -> bool:
    """TRUE means every diagnostic gate passed and no unresolved recovery items remain."""
    return bool(
        audit.get("ok") and controllers.get("ok") and
        executor.get("ok") and executor.get("mode") == "plan_only" and
        gate.get("ok") and index.get("ok") and
        engine.get("ok") and not engine.get("skipped") and
        scale.get("ok") and not recovery
    )


def cycle(limit: int = 10, include_task_engine: bool = True) -> dict[str, Any]:
    STATE.mkdir(parents=True, exist_ok=True)
    tasks = load_tasks()
    index = git_commit_index()
    mapping = map_tasks_to_commits(tasks, index)
    recovery = classify_recovery(tasks)
    audit = run_it_audit()
    controllers = run_operability_controller()
    executor = run_executor_plan()
    gate = run_evo_gate()
    scale = run_scale_probe()
    complexity = scale.get("complexity") if isinstance(scale, dict) else {}
    complexity_level = complexity.get("level", 1) if isinstance(complexity, dict) else 1
    effective_limit = task_limit_for_complexity(limit, complexity_level, scale.get("ok", False))
    if not include_task_engine:
        effective_limit = 0
        engine = {"ok": False, "skipped": True, "effective_limit": 0,
                  "reason": "Task Engine disabled by caller"}
    elif effective_limit > 0:
        engine = run_task_engine(effective_limit)
    else:
        engine = {"ok": False, "skipped": True, "effective_limit": 0,
                  "reason": "Task Engine skipped by L1 or invalid scale evidence"}
    report = {
        "schema": "cybra.evo-cycle.v1", "created_at": _now(), "root": str(ROOT),
        "components": {
            "neuro": "staged-patch-only; Parliament approval required",
            "parliament_it": audit, "operability_controller": controllers, "executor_plan": executor,
            "task_engine": engine, "scale_probe": scale, "evo_3pct_gate": gate,
            "git_commit_index": {"ok": index.get("ok"), "commits_indexed": len(index.get("commits", [])),
                                 "error": index.get("error")},
        },
        "tasks": {"total": len(tasks), "mapped_to_commits": sum(x["mapping_status"] == "mapped" for x in mapping),
                  "path_overlap_only": sum(x["mapping_status"] == "path_overlap" for x in mapping),
                  "unmapped": sum(x["mapping_status"] == "unmapped" for x in mapping),
                  "commit_map": mapping},
        "recovery": {"items": len(recovery), "by_category": {
            key: sum(x["category"] == key for x in recovery)
            for key in sorted({x["category"] for x in recovery})}, "queue": recovery},
        "progress": {"cycle_complete": cycle_is_complete(audit, controllers, executor, gate, index, engine, scale, recovery),
                     "complexity_level": complexity_level, "task_engine_limit_requested": limit,
                     "task_engine_limit_effective": effective_limit,
                     "live_apply": False, "restart_performed": False,
                     "next_step": "NEURO generate -> Parliament propose/approve -> NEURO apply"},
        "safety": {"source_mutation": False, "auto_approval": False, "wallet_or_contract_actions": False,
                   "baseline_rewrite": False, "restart_without_approved_patch": False},
    }
    tmp = STATE / "latest.json.tmp"
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, STATE / "latest.json")
    (STATE / "commit_map.json").write_text(json.dumps(mapping, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (STATE / "recovery_queue.json").write_text(json.dumps(recovery, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"report": str(STATE / "latest.json"), "tasks": report["tasks"]["total"],
                      "mapped": report["tasks"]["mapped_to_commits"],
                      "path_overlap_only": report["tasks"]["path_overlap_only"],
                      "recovery_items": len(recovery),
                      "it_audit_ok": audit["ok"], "controllers_ok": controllers["ok"],
                      "executor_plan_ok": executor["ok"], "evo_gate": gate["state"],
                      "task_engine_ok": engine["ok"], "scale_probe_ok": scale["ok"],
                      "complexity_level": complexity_level, "task_engine_limit_effective": effective_limit,
                      "scale_files": scale.get("levels", [{}])[0].get("files") if scale.get("levels") else None,
                      "cycle_complete": report["progress"]["cycle_complete"]},
                     ensure_ascii=False, indent=2))
    return report

def main() -> int:
    parser = argparse.ArgumentParser(description="CYBRA NEURO/IT/Parliament/EVO cycle controller")
    parser.add_argument("command", choices=("run", "scan", "status"), nargs="?", default="run")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--no-task-engine", action="store_true")
    args = parser.parse_args()
    if args.command == "status":
        report = _read_json(STATE / "latest.json")
        print(json.dumps(report or {"status": "no_cycle_report"}, ensure_ascii=False, indent=2))
        return 0 if report else 2
    if args.command == "scan":
        tasks = load_tasks()
        index = git_commit_index()
        mapping = map_tasks_to_commits(tasks, index)
        recovery = classify_recovery(tasks)
        print(json.dumps({"tasks": len(tasks), "commit_map": mapping, "recovery_queue": recovery},
                         ensure_ascii=False, indent=2))
        return 0 if index["ok"] else 1
    report = cycle(args.limit, not args.no_task_engine)
    return 0 if report["progress"]["cycle_complete"] else 2

if __name__ == "__main__":
    raise SystemExit(main())
