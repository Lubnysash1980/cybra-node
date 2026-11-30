#!/usr/bin/env python3
"""Validate catalog coverage and export bounded review-only Task Engine records."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from collections import Counter

ROOT = Path(os.environ.get("CYBRA_ROOT", Path(__file__).resolve().parents[2])).resolve()
ACTIONS = {
    "validate_existing_handler", "manual_signing_review",
    "identify_requirements_before_creation", "inspect_existing_and_wire",
    "compile_and_test_only", "validate_module",
}

def load_plan(root=ROOT):
    catalog = json.loads((root / "catalog/contracts.json").read_text(encoding="utf-8"))
    queue = json.loads((root / "catalog/neuro_creation_queue.json").read_text(encoding="utf-8"))
    if queue.get("schema") != "cybra.neuro.catalog-queue.v1":
        raise ValueError("unknown queue schema")
    items = catalog["items"]
    tasks = queue["tasks"]
    ids = [x["id"] for x in items]
    mapped = [x["catalogId"] for x in tasks]
    if len(ids) != len(set(ids)) or len(mapped) != len(set(mapped)) or set(ids) != set(mapped):
        raise ValueError("catalog coverage mismatch or duplicate")
    by_id = {x["id"]: x for x in items}
    for task in tasks:
        item = by_id[task["catalogId"]]
        if (task["id"] != "NEURO-CATALOG-" + item["id"] or
                task["name"] != item["name"] or task["type"] != item["type"] or
                task["action"] not in ACTIONS or task.get("autoApply") is not False or
                task.get("status") != "pending_review"):
            raise ValueError("invalid or stale task")
        if not isinstance(task.get("acceptance"), list) or not task["acceptance"]:
            raise ValueError("missing acceptance criteria")
    return tasks, catalog["targetCount"]

def report(root=ROOT):
    tasks, target = load_plan(root)
    return {"catalog_entries": len(tasks), "target": target,
            "unallocated_slots": max(0, target-len(tasks)),
            "actions": dict(Counter(t["action"] for t in tasks)),
            "status": "review_only", "generated_programs": 0}

def export_tasks(root=ROOT, limit=5):
    if type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError("limit must be 1-10")
    tasks, _ = load_plan(root)
    dest = root / "modules/module_405_task_engine/data/tasks"
    for parent in (dest, *dest.parents):
        if parent == root:
            break
        if parent.is_symlink():
            raise ValueError("task directory symlink")
    dest.mkdir(parents=True, exist_ok=True)
    priority = {"inspect_existing_and_wire": 0, "identify_requirements_before_creation": 1}
    created = 0
    for task in sorted(tasks, key=lambda t: priority.get(t["action"], 2)):
        if created >= limit:
            break
        tid = "NC-" + hashlib.sha256(task["id"].encode()).hexdigest()[:24]
        path = dest / (tid + ".json")
        issue = {"type": "neuro_catalog_review", "target": task["catalogId"],
                 "severity": "normal", "detail": task["name"], "source": "catalog500"}
        fingerprint = hashlib.sha256(json.dumps(
            {k: issue[k] for k in ("type", "target", "source")},
            sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        record = {"id": tid, "status": "awaiting_requirements_review", "issue": issue,
                  "issue_fingerprint": fingerprint, "attempts": 0, "action": task,
                  "sandbox_path": None, "test_result": None, "apply_result": None,
                  "verify_result": None}
        # Exclusive creation: never replace a prior task or its evidence.
        try:
            with path.open("x", encoding="utf-8") as stream:
                json.dump(record, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
        except FileExistsError:
            continue
        created += 1
    return {"created": created, "status": "review_only", "generated_programs": 0}

def prepare_creation(catalog_id, requirements, paths, root=ROOT):
    """Prepare explicit creation requirements, never invent unspecified modules."""
    tasks, _ = load_plan(root)
    task = next((t for t in tasks if t["catalogId"] == catalog_id), None)
    if task is None or task["action"] != "identify_requirements_before_creation":
        raise ValueError("catalog item is not eligible for new program creation")
    if not isinstance(requirements, str) or not 30 <= len(requirements.strip()) <= 8000:
        raise ValueError("explicit requirements of 30-8000 characters required")
    if not 1 <= len(paths) <= 8 or len(set(paths)) != len(paths):
        raise ValueError("provide 1-8 unique Python paths")
    import re
    number = int(catalog_id.split("-")[-1])
    for raw in paths:
        if not re.fullmatch(r"modules/module_" + str(number) + r"_[A-Za-z0-9_-]+/[A-Za-z0-9_-]+\.py", raw):
            raise ValueError("new paths must match the catalog module number")
        target = root / raw
        if target.exists() or target.is_symlink() or target.parent.is_symlink():
            raise ValueError("existing or linked target")
    # Check other module directories with equivalent numeric IDs.
    for entry in (root / "modules").glob("module_*"):
        match = re.match(r"module_(\d+)(?:_|$)", entry.name)
        if match and int(match.group(1)) == number:
            raise ValueError("module number already exists; inspect before creation")
    return {"task_id": task["id"], "catalog_id": catalog_id,
            "requirements": requirements.strip(), "paths": paths,
            "acceptance": task["acceptance"], "status": "ready_for_staging",
            "autoApply": False}

def stage_creation(catalog_id, requirements, paths):
    plan = prepare_creation(catalog_id, requirements, paths)
    import neuro
    prompt = ("Catalog task " + plan["task_id"] + "\nRequirements:\n" +
              plan["requirements"] + "\nAcceptance criteria:\n" +
              "\n".join(plan["acceptance"]))
    # Existing NEURO generator validates paths, syntax and bounded repairs.
    patch_id = neuro.create_program(prompt, plan["paths"])
    return {**plan, "patch_id": patch_id, "status": "creation_review_only",
            "runtime": "not_run"}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["scan", "export", "prepare", "stage"])
    p.add_argument("--limit", type=int, default=5)
    p.add_argument("--catalog-id")
    p.add_argument("--requirements")
    p.add_argument("--files", nargs="+")
    a = p.parse_args()
    if a.command == "scan":
        result = report()
    elif a.command == "export":
        result = export_tasks(limit=a.limit)
    else:
        if not a.catalog_id or not a.requirements or not a.files:
            p.error("catalog-id, requirements and files are required")
        fn = prepare_creation if a.command == "prepare" else stage_creation
        result = fn(a.catalog_id, a.requirements, a.files)
    print(json.dumps(result, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
