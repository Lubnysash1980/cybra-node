"""Read-only statistics for the existing Parliament TODO plan.

No task execution or system changes. Resource overlaps are review candidates,
not evidence of a runtime collision. Raw targets and issue details are omitted.
"""
from collections import Counter, defaultdict
import json
import sys
import unittest

RESOURCE = {
    "create_tui_backup": "tui",
    "restore_tui": "tui",
    "restart_autonode": "autonode",
    "rm_dead_pid": "autonode",
    "cleanup_logs": "log-storage",
    "install_pkg": "system-packages",
    "pip_install": "python-environment",
}

def summarize(items):
    severity, levels = Counter(), Counter()
    exact, resources = defaultdict(list), defaultdict(list)
    unmapped = []
    for index, item in enumerate(items):
        ref = {"index": index, "check_id": str(item.get("check_id", ""))}
        severity[str(item.get("status", "unknown"))] += 1
        levels[str(item.get("level", "unknown"))] += 1
        action = item.get("action")
        if not action:
            unmapped.append(ref)
            continue
        exact[(str(action), str(item.get("target") or ""))].append(ref)
        resource = RESOURCE.get(action)
        if resource:
            resources[resource].append(ref)
        else:
            unmapped.append(ref)
    duplicates = [
        {"action": action, "tasks": refs}
        for (action, _), refs in exact.items() if len(refs) > 1
    ]
    overlaps = [
        {"resource": resource, "tasks": refs}
        for resource, refs in resources.items() if len(refs) > 1
    ]
    return {
        "scope": "current-plan-only",
        "total": len(items),
        "by_issue_severity": dict(severity),
        "by_approval_level": dict(levels),
        "duplicate_groups": duplicates,
        "resource_overlap_groups": overlaps,
        "unmapped_resource_tasks": unmapped,
        "dependency_status": "not_available_in_current_plan",
        "runtime_task_status": "not_available_in_current_plan",
    }

class StatisticsTests(unittest.TestCase):
    def test_overlap_and_duplicate(self):
        report = summarize([
            {"check_id": "a", "action": "restore_tui", "status": "fail", "level": "vote"},
            {"check_id": "b", "action": "create_tui_backup", "status": "warn", "level": "auto"},
            {"check_id": "c", "action": "restore_tui", "status": "fail", "level": "vote"},
            {"check_id": "d", "action": None, "status": "warn", "level": "manual"},
        ])
        self.assertEqual(report["total"], 4)
        self.assertEqual(len(report["duplicate_groups"]), 1)
        self.assertEqual(len(report["resource_overlap_groups"]), 1)
        self.assertEqual(len(report["resource_overlap_groups"][0]["tasks"]), 3)
        self.assertEqual(len(report["unmapped_resource_tasks"]), 1)
        self.assertEqual(report["by_issue_severity"], {"fail": 2, "warn": 2})

    def test_empty_and_unknown(self):
        self.assertEqual(summarize([])["total"], 0)
        report = summarize([{"action": "unknown", "target": "private"}])
        self.assertEqual(len(report["unmapped_resource_tasks"]), 1)
        self.assertNotIn("private", json.dumps(report))
        self.assertEqual(report["runtime_task_status"], "not_available_in_current_plan")

if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        unittest.main(argv=[sys.argv[0]])
    else:
        print(json.dumps(summarize(json.load(sys.stdin)), ensure_ascii=False, indent=2))
