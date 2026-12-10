"""Ledger evidence runner: execute actual read-only RPC and publish fail-closed evidence."""
import argparse
import hashlib
import html
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from site_builder.ledger_live_rpc import check_configured_rpc

def collect(revision, *, rpc_check=check_configured_rpc):
    if len(revision) < 7 or any(c not in "0123456789abcdef" for c in revision.lower()):
        raise ValueError("revision must be git SHA")
    try:
        result = rpc_check()
        state = "VERIFIED" if result.get("state") == "connected_read_only" else "NOT_VERIFIED"
        if state == "VERIFIED" and (result.get("funds_moved") is not False or not isinstance(result.get("block_number"), int)):
            raise ValueError("invalid read-only evidence")
        reason = result.get("reason", "") if state != "VERIFIED" else ""
        details = {k: result[k] for k in ("chain_id", "block_number", "funds_moved") if k in result}
    except Exception as exc:
        state, reason, details = "FAIL", type(exc).__name__ + ": " + str(exc), {}
    return {"schema": 1, "scenario": "ledger_rpc_read_only", "revision": revision,
            "utc": datetime.now(timezone.utc).isoformat(), "runtime": state,
            "reason": reason, "details": details, "unit_tests": "NOT_RUN",
            "overall": "NOT_VERIFIED" if state == "VERIFIED" else state}

def run_tests():
    result = subprocess.run(["python", "-m", "unittest", "site_builder.test_ledger_live_rpc", "-v"],
                            capture_output=True, text=True, timeout=90)
    return "PASS" if result.returncode == 0 else "FAIL", result.stdout + result.stderr

def finalize(evidence, test_status):
    evidence["unit_tests"] = test_status
    evidence["overall"] = ("VERIFIED" if evidence["runtime"] == "VERIFIED" and test_status == "PASS"
                           else "FAIL" if "FAIL" in (evidence["runtime"], test_status)
                           else "NOT_VERIFIED")
    return evidence

def publish(evidence, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    data = json.dumps(evidence, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    (output / "ledger-evidence.json").write_text(data, encoding="utf-8")
    digest = hashlib.sha256(data.encode()).hexdigest()
    (output / "ledger-evidence.sha256").write_text(digest + "  ledger-evidence.json\n", encoding="ascii")
    fields = "".join("<tr><th>" + html.escape(str(k)) + "</th><td>" + html.escape(str(v)) + "</td></tr>"
                     for k, v in evidence.items() if k != "details")
    page = ('<!doctype html><html lang="uk"><meta charset="utf-8"><title>CYBRA Ledger evidence</title>'
            '<h1>CYBRA Ledger — доказовість</h1><table>' + fields + '</table>'
            '<p>VERIFIED означає успіх тесту й реального read-only RPC. Не підтверджує переказ коштів.</p>'
            '<p>SHA-256: ' + digest + '</p></html>')
    (output / "index.html").write_text(page, encoding="utf-8")
    return digest

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    evidence = collect(args.revision)
    try:
        status, logs = run_tests()
    except Exception as exc:
        status, logs = "FAIL", repr(exc)
    finalize(evidence, status)
    digest = publish(evidence, args.output)
    (Path(args.output) / "tests.log").write_text(logs, encoding="utf-8")
    print(json.dumps({"overall": evidence["overall"], "sha256": digest}))
    raise SystemExit(1 if evidence["overall"] == "FAIL" else 0)

if __name__ == "__main__":
    main()
