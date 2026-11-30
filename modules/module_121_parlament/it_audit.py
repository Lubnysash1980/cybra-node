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
            str(MODULE / "actions.py"),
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
