#!/usr/bin/env python3
"""V95 synthetic pool-only Fix rehearsal with exact existing MIT Binary Fix gate.
Never reads owner journals, credentials, wallets, exchange account or live paths.
"""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PINS = {
    "modules/module_500_neuro/evo_cycle.py": "cf24f63ca58cfdd2d2210ac61915ac130bcbb64b",
    "modules/smart_dump/binary_fix_recovery.py": "31958fa2c30fd4f18983d54621bfc6dc7c49f574",
    "modules/smart_dump/smart_dump.py": "959f6d1ad19a00922cf73e049e96936d9bc78fc6",
    "modules/smart_dump/LICENSE": "d03f42e34c5fdb5c1db8bd5153c3e678ece29b37",
}
FIXTURE_SHA = "e218d6704e51fa0e07f20c6d4d4a12eb007aa5b9c3016dd2ab5dace22ae36b35"

def git_blob_sha(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()

def digest(data):
    return hashlib.sha256(data).hexdigest()

def check_pins():
    for rel, pin in PINS.items():
        p = ROOT / rel
        if p.is_symlink() or not p.is_file() or git_blob_sha(p.read_bytes()) != pin:
            raise ValueError("ORIGINAL_FIX_PIN_MISMATCH")

def run_node(script, *args, home):
    result = subprocess.run(
        ["node", str(HERE / script), *(str(a) for a in args)],
        cwd=home, env={"PATH": os.environ.get("PATH", ""), "HOME": str(home)},
        capture_output=True, timeout=30, check=False, shell=False)
    if result.returncode != 0 or len(result.stdout) > 2_000_000:
        raise ValueError("NODE_FIXTURE_FAILED")
    return result.stdout

def main():
    if len(sys.argv) != 1:
        raise ValueError("FIXTURE_ONLY_NO_USER_PATH")
    check_pins()
    sys.path.insert(0, str(ROOT))
    from modules.module_500_neuro.evo_cycle import classify_recovery
    from modules.smart_dump.binary_fix_recovery import verify_recovery
    from modules.smart_dump.smart_dump import SmartDump

    with tempfile.TemporaryDirectory(prefix="cybra-v95-fix-") as d:
        root = Path(d)
        baseline = root / "trusted-fixture.json"
        damaged = root / "damaged-fixture.json"
        recovered = root / "restored-candidate.json"
        fixture = run_node("fixture.mjs", home=root)
        if digest(fixture) != FIXTURE_SHA:
            raise ValueError("FIXTURE_PIN_MISMATCH")
        baseline.write_bytes(fixture)
        damaged.write_bytes(b'{"scope":"TEST_ONLY","corrupt":true}\n')
        category = classify_recovery([{"_task_id": "POOL-V95", "status":"failed", "attempts":0}])
        if len(category) != 1 or category[0]["category"] != "neuro_repair_candidate":
            raise ValueError("NEURO_REJECTED")
        # Original verifier must actually reject corruption.
        try:
            verify_recovery(baseline, damaged, FIXTURE_SHA, [True], ["restore"])
        except ValueError as exc:
            if "candidate differs" not in str(exc):
                raise
        else:
            raise ValueError("CORRUPTION_ACCEPTED")
        checkpoint = SmartDump(root / "checkpoint.sqlite")
        checkpoint.record("POOL-V95", "detect", "detected", 1, evidence_sha=digest(damaged.read_bytes()))
        checkpoint.record("POOL-V95", "reproduce", "reproduced", 1, evidence_sha=FIXTURE_SHA)
        # Only create a new scratch copy; never overwrite source or damage.
        with recovered.open("xb") as out:
            out.write(baseline.read_bytes())
        verified = json.loads(run_node("verify.mjs", recovered, home=root))
        checks = [
            verified.get("verification") == "LOCAL_READ_ONLY",
            verified.get("state", {}).get("realizedNetMinor") == 10161,
            verified.get("state", {}).get("botPoolMinor") == 1000,
            verified.get("state", {}).get("ledgerPoolMinor") == 4141,
            verified.get("financial_posting") is False and verified.get("live_order") is False,
            baseline.read_bytes() == fixture and damaged.read_bytes() != fixture,
        ]
        report = verify_recovery(baseline, recovered, FIXTURE_SHA, checks, ["restore","verify"])
        if report.status != "verified_sandbox_only" or digest(recovered.read_bytes()) != FIXTURE_SHA:
            raise ValueError("ORIGINAL_FIX_REJECTED")
        checkpoint.record("POOL-V95","verified","candidate_verified",1,evidence_sha=FIXTURE_SHA,passed=len(checks),total=len(checks))
        checkpoint.record("POOL-V95","staged","staged",1,evidence_sha=FIXTURE_SHA)
        history = checkpoint.history("POOL-V95")
        if len(history) != 4 or history[-1]["state"] != "staged":
            raise ValueError("SMART_DUMP_JOURNAL")
        print(json.dumps({"status": report.status, "scope": "SYNTHETIC_POOL_FIXTURE",
                          "neuro": category[0]["category"], "candidate_sha256": FIXTURE_SHA,
                          "checks": len(checks), "checkpoint_events": len(history),
                          "original_pins": PINS, "automatic_live_replace":False,
                          "source_patch":False,"financial_posting":False,
                          "live_order":False,"production_ready":False}, sort_keys=True))

if __name__=="__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError):
        print(json.dumps({"status":"BLOCKED", "reason":"FIXTURE_OR_ORIGINAL_PIN_FAILED",
                          "financial_posting":False,"live_order":False}))
        raise SystemExit(2)

