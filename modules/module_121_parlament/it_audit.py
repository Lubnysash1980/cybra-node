#!/usr/bin/env python3
"""Read-only IT Department audit for CYBRA Parliament.

Runs syntax, import, regression and safety checks. It never restarts services,
changes proposals, writes contract evidence, deploys, or commits repository data.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import subprocess
import sys
import time
from pathlib import Path

MODULE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("CYBRA_ROOT", MODULE.parents[1])).expanduser().resolve()
REPORT = MODULE / "data" / "it_audit_latest.json"

REQUIRED = [
    MODULE / "parliament.py",
    MODULE / "server.py",
    MODULE / "health.py",
    MODULE / "controller_gate.py",
    MODULE / "actions.py",
    MODULE / "it_audit.py",
    MODULE / "executor.py",
    MODULE / "orchestrator.py",
    MODULE / "tests" / "test_executor_safety.py",
    MODULE / "tests" / "test_orchestrator_safety.py",
    MODULE / "tests" / "test_self_audit_safety.py",
    MODULE / "tests" / "test_deployer_safety.py",
    ROOT / "modules" / "module_300_pm" / "test_supervisor_safety.py",
    ROOT / "modules" / "module_300_pm" / "supervisor.py",
    ROOT / "config" / "pm_processes.json",
    MODULE / "deployer.py",
    MODULE / "self_audit.py",
    MODULE / "roadmap.py",
    MODULE / "watchdog.sh",
    MODULE / "main.sh",
    MODULE / "tests" / "test_it_safety.py",
]


def run_check(name: str, command: list[str], cwd: Path = ROOT, timeout: int = 120) -> dict:
    try:
        proc = subprocess.run(command, cwd=str(cwd), capture_output=True, text=True,
                              timeout=timeout, check=False, shell=False)
        output = (proc.stdout + proc.stderr).strip()
        return {"name": name, "ok": proc.returncode == 0,
                "returncode": proc.returncode, "output": output[-4000:]}
    except Exception as exc:
        return {"name": name, "ok": False, "returncode": -1,
                "output": f"{type(exc).__name__}: {exc}"}


def safety_static_checks() -> list[dict]:
    results = []
    health_path = MODULE / "health.py"
    server_path = MODULE / "server.py"
    try:
        tree = ast.parse(health_path.read_text(encoding="utf-8"))
        heal = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "heal")
        calls = {n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id
                 for n in ast.walk(heal) if isinstance(n, ast.Call)}
        forbidden = {"close_proposal", "veto_proposal", "set_level", "subprocess", "Popen"}
        bad = sorted(calls & forbidden)
        results.append({"name": "heal_is_non_mutating", "ok": not bad,
                        "output": "forbidden calls: " + ", ".join(bad) if bad else
                                  "heal() contains no proposal, contract, or process mutation calls"})
    except Exception as exc:
        results.append({"name": "heal_is_non_mutating", "ok": False, "output": str(exc)})

    try:
        source = server_path.read_text(encoding="utf-8")
        ok = ('("127.0.0.1", PORT)' in source and
              "super().do_GET()" not in source and
              "hdr.textContent =" in source and
              "hdr.innerHTML =" not in source and
              "MAX_BODY" in source and "PID_RE.fullmatch" in source)
        results.append({"name": "voting_server_hardening", "ok": ok,
                        "output": "loopback, no static file fallback, safe title rendering, bounded body and PID validation"})
    except Exception as exc:
        results.append({"name": "voting_server_hardening", "ok": False, "output": str(exc)})
    try:
        actions_source = (MODULE / "actions.py").read_text(encoding="utf-8")
        watchdog_source = (MODULE / "watchdog.sh").read_text(encoding="utf-8")
        actions_ok = ("shell=True" not in actions_source and
                      "git add -A" not in actions_source and
                      '"level": "veto"' in actions_source)
        watchdog_ok = ('"${PARLAMENT_ALLOW_MUTATIONS:-0}" = "1"' in watchdog_source and
                       'python3 "$D/health.py" check' in watchdog_source)
        results.append({"name": "action_execution_guards", "ok": actions_ok,
                        "output": "no shell=True, no bulk staging, undo requires veto"})
        results.append({"name": "watchdog_safe_default", "ok": watchdog_ok,
                        "output": "diagnostic-only default; mutations require explicit opt-in"})
    except Exception as exc:
        results.append({"name": "action_execution_guards", "ok": False, "output": str(exc)})

    try:
        executor_path = MODULE / "executor.py"
        tree = ast.parse(executor_path.read_text(encoding="utf-8"))
        propose = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "propose_actions")
        calls = {n.func.attr if isinstance(n.func, ast.Attribute) else n.func.id
                 for n in ast.walk(propose) if isinstance(n, ast.Call)}
        no_self_approval = not ({"cast_vote", "close_proposal", "execute"} & calls)
        executor_source = executor_path.read_text(encoding="utf-8")
        auto_gated = 'os.environ.get("PARLAMENT_ALLOW_MUTATIONS") != "1"' in executor_source
        results.append({"name": "executor_no_solo_self_approval",
                        "ok": no_self_approval and auto_gated,
                        "output": "proposal creation cannot self-vote/execute; auto actions require explicit mutation gate"})
    except Exception as exc:
        results.append({"name": "executor_no_solo_self_approval", "ok": False, "output": str(exc)})

    try:
        orchestrator_source = (MODULE / "orchestrator.py").read_text(encoding="utf-8")
        ecosystem_source = (ROOT / "ecosystem.config.js").read_text(encoding="utf-8")
        orch_ok = 'CYBRA_ALLOW_ORCHESTRATOR_MUTATIONS' in orchestrator_source
        pm2_ok = 'app("cybra-orchestrator"' not in ecosystem_source and '["plan"]' in ecosystem_source
        results.append({"name": "orchestrator_manual_only", "ok": orch_ok and pm2_ok,
                        "output": "mutating orchestrator is gated and absent from unattended PM2; executor is plan-only"})
    except Exception as exc:
        results.append({"name": "orchestrator_manual_only", "ok": False, "output": str(exc)})

    try:
        self_audit_source = (MODULE / "self_audit.py").read_text(encoding="utf-8")
        roadmap_source = (MODULE / "roadmap.py").read_text(encoding="utf-8")
        safe_default = ('PARLAMENT_ALLOW_MUTATIONS' in self_audit_source
                        and 'roadmap.refresh()' in self_audit_source
                        and 'CFG.parent.mkdir' in roadmap_source
                        and 'STREAM.parent.mkdir' not in (MODULE / "stream.py").read_text(encoding="utf-8").split('def log', 1)[0])
        results.append({"name": "self_audit_report_only_default", "ok": safe_default,
                        "output": "self-audit computes roadmap candidates; persistence requires explicit mutation opt-in"})
    except Exception as exc:
        results.append({"name": "self_audit_report_only_default", "ok": False, "output": str(exc)})

    try:
        deployer_source = (MODULE / "deployer.py").read_text(encoding="utf-8")
        deploy_gated = ('CYBRA_ALLOW_TESTNET_DEPLOY' in deployer_source
                        and 'os.environ.get("CYBRA_ALLOW_TESTNET_DEPLOY") != "1"' in deployer_source
                        and 'and os.environ.get("CYBRA_ALLOW_TESTNET_DEPLOY") == "1"' in deployer_source)
        results.append({"name": "testnet_deployer_explicit_gate", "ok": deploy_gated,
                        "output": "testnet transaction path requires explicit opt-in independent of config"})
    except Exception as exc:
        results.append({"name": "testnet_deployer_explicit_gate", "ok": False, "output": str(exc)})

    try:
        pm_source = (ROOT / "modules" / "module_300_pm" / "supervisor.py").read_text(encoding="utf-8")
        pm_cfg = json.loads((ROOT / "config" / "pm_processes.json").read_text(encoding="utf-8"))
        pm_safe = ('CYBRA_ALLOW_PM_ACTIONS' in pm_source and 'shell=False' in pm_source
                   and 'only python3/bare bash script entrypoints are allowed' in pm_source
                   and 'shell command-string execution is prohibited' in pm_source
                   and '["bash", "-c"]' not in pm_source and '["pgrep"' not in pm_source
                   and not pm_cfg["processes"]["supervisor"].get("enabled", True)
                   and not pm_cfg["processes"]["selfheal"].get("enabled", True))
        results.append({"name": "pm_supervisor_shell_free_and_disabled",
                        "ok": pm_safe,
                        "output": "PM supervisor is shell-free, gated, and unattended self-heal/supervisor are disabled"})
    except Exception as exc:
        results.append({"name": "pm_supervisor_shell_free_and_disabled", "ok": False, "output": str(exc)})
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-tests", action="store_true", help="skip unit and syntax subprocess tests")
    parser.add_argument("--json", action="store_true", help="print the complete JSON report")
    args = parser.parse_args()

    checks = []
    for path in REQUIRED:
        checks.append({"name": f"required:{path.relative_to(ROOT)}", "ok": path.is_file(),
                       "output": "present" if path.is_file() else "missing"})

    checks.extend(safety_static_checks())
    if not args.no_tests:
        checks.append(run_check("python_compile", [sys.executable, "-m", "py_compile",
            str(MODULE / "parliament.py"), str(MODULE / "server.py"),
            str(MODULE / "health.py"), str(MODULE / "controller_gate.py"),
            str(MODULE / "actions.py"), str(MODULE / "executor.py"),
            str(MODULE / "orchestrator.py"), str(MODULE / "self_audit.py"),
            str(MODULE / "roadmap.py"), str(MODULE / "deployer.py"),
            str(MODULE / "it_audit.py")]))
        checks.append(run_check("bash_syntax", ["bash", "-n", str(MODULE / "main.sh")]))
        checks.append(run_check("watchdog_syntax", ["bash", "-n", str(MODULE / "watchdog.sh")]))
        checks.append(run_check("parliament_unit_tests", [sys.executable, "-m", "unittest",
            "discover", "-s", str(MODULE / "tests"), "-p", "test_*.py", "-v"], timeout=180))

    passed = sum(1 for item in checks if item["ok"])
    report = {
        "component": "CYBRA Parliament IT Department",
        "version": 1,
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "root": str(ROOT),
        "summary": {"passed": passed, "failed": len(checks) - passed,
                    "total": len(checks), "ok": passed == len(checks)},
        "checks": checks,
        "mode": "read-only",
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("CYBRA PARLIAMENT IT DEPARTMENT")
        for item in checks:
            print(("[PASS] " if item["ok"] else "[FAIL] ") + item["name"])
            if not item["ok"] and item.get("output"):
                print("       " + item["output"].replace("\n", "\n       "))
        print(f"RESULT: {passed}/{len(checks)} passed; report={REPORT}")
    return 0 if report["summary"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
