#!/usr/bin/env python3
"""Run local-only UAH fixture checks in separate child processes."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ledger.base.finance_deal_hold_fixture import DealHold, observe, request


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()


def sequence(lane):
    h = DealHold("TEST-order-" + lane, "TEST-invoice-" + lane, 12500)
    bound = dict(order=h.order, invoice=h.invoice, amount_minor=12500, currency="UAH")
    states = [h.state]
    h = observe(h, **bound, status="hold", revision=1)
    states.append(h.state)
    if lane == "capture_refund":
        h = request(h, "release")
        states.append(h.state)
        h = observe(h, **bound, status="success", revision=2)
        states.append(h.state)
    h = request(h, "cancel")
    states.append(h.state)
    h = observe(h, **bound, status="reversed", revision=3,
                refunded_minor=12500 if lane == "capture_refund" else None)
    states.append(h.state)
    return states


def regressions():
    p = subprocess.run([sys.executable, "-B", "-m", "unittest", "-q",
                        "qa.test_finance_deal_hold_fixture"], cwd=ROOT,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, timeout=120)
    if p.returncode:
        raise RuntimeError(p.stdout)
    executed = re.search(r"Ran ([0-9]+) tests? in ", p.stdout)
    if not executed or p.stdout.strip().splitlines()[-1] != "OK":
        raise RuntimeError("full passing test result required (skip not accepted)")
    return int(executed.group(1))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sha", required=True)
    p.add_argument("--stage", choices=("candidate", "main"), required=True)
    a = p.parse_args()
    if (not re.fullmatch(r"[a-f0-9]{40}", a.sha)
            or git("rev-parse", "--show-toplevel") != str(ROOT)
            or git("rev-parse", "HEAD") != a.sha
            or git("status", "--porcelain")):
        raise SystemExit("clean exact checkout required")
    if a.stage == "main" and git("rev-parse", "refs/remotes/origin/main") != a.sha:
        raise SystemExit("expected exact fetched origin/main")
    with ProcessPoolExecutor(max_workers=3) as executor:
        cancel = executor.submit(sequence, "cancel")
        refund = executor.submit(sequence, "capture_refund")
        tests = executor.submit(regressions)
        result = {"schema": 1, "stage": a.stage, "sha": a.sha, "scope": "offline-fixture",
                  "financial_posting": False, "provider_contacted": False,
                  "cancel": cancel.result(), "capture_refund": refund.result(), "tests": tests.result()}
    if git("rev-parse", "HEAD") != a.sha or git("status", "--porcelain"):
        raise SystemExit("checkout changed during run")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
