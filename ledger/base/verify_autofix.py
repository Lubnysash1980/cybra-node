#!/usr/bin/env python3
"""Verify original repair interfaces; never claim live repair from a fixture."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from modules.module_500_neuro.evo_cycle import classify_recovery
from modules.smart_dump.binary_fix_recovery import verify_recovery
from modules.smart_dump.smart_dump import SmartDump

def main():
    queue = classify_recovery([{"_task_id": "LEDGER-AUTOFIX", "status": "failed", "attempts": 0}])
    if len(queue) != 1 or queue[0]["category"] != "neuro_repair_candidate":
        raise RuntimeError("NEURO classification failed")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        baseline, candidate = root / "baseline", root / "candidate"
        baseline.write_bytes(b"isolated ledger recovery fixture")
        digest = hashlib.sha256(baseline.read_bytes()).hexdigest()
        candidate.write_bytes(b"corrupt")
        try:
            verify_recovery(baseline, candidate, digest, [True], ["restore"])
        except ValueError as exc:
            if "candidate differs" not in str(exc):
                raise
        else:
            raise RuntimeError("Corruption accepted")
        dump = SmartDump(root / "journal.sqlite")
        dump.record("LEDGER-AUTOFIX", "detected", "detected", 1)
        # Fixture restoration only: the original verifier does not restore files.
        candidate.write_bytes(baseline.read_bytes())
        suite = unittest.defaultTestLoader.loadTestsFromName(
            "modules.smart_dump.test_ledger_recovery_e2e")
        result = unittest.TextTestRunner(stream=sys.stderr).run(suite)
        if not result.wasSuccessful() or not result.testsRun:
            raise RuntimeError("Recovery regression failed")
        report = verify_recovery(baseline, candidate, digest,
                                 [result.wasSuccessful()], ["restore"])
        if hashlib.sha256(candidate.read_bytes()).hexdigest() != digest:
            raise RuntimeError("Independent hash mismatch")
        print(json.dumps({"status": report.status, "scope": "fixture_only",
                          "neuro": queue[0]["category"], "live_repair": "blocked",
                          "regression_tests": result.testsRun}))

if __name__ == "__main__":
    main()
