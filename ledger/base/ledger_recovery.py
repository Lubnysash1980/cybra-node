#!/usr/bin/env python3
"""CYBRA Ledger offline recovery rehearsal with original NEURO and Binary Fix.

Only restores a trusted, externally pinned SQLite snapshot into a NEW isolated
candidate path. Never mutates observed damage, the snapshot, a live ledger,
source code, or an existing destination; never approves/deploys a patch.
"""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from modules.module_500_neuro.evo_cycle import classify_recovery
from modules.smart_dump.binary_fix_recovery import verify_recovery
from modules.smart_dump.smart_dump import SmartDump

import ledger_storage
import verify_ledger_contracts
import verify_ledger_db
import verify_ledger_storage


def _same(a, b):
    return Path(a).resolve() == Path(b).resolve()


def _digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


CONTRACT_TABLES = frozenset(("escrow_holds", "bank_mock_payments", "qr_intents"))


def _verify_contract_snapshot(path):
    """Independent contract checks for opt-in extensions; fail on partial schema.

    Base-only v1 ledgers remain supported. A populated extended ledger must
    pass the original independent sandbox contract verifier as well as base.
    """
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro",
                                 uri=True)) as db:
        present = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")} & CONTRACT_TABLES
    if not present:
        return "base_only"
    if present != CONTRACT_TABLES:
        raise ValueError("incomplete Ledger contract extension in snapshot")
    result = verify_ledger_contracts.verify(path)
    if result.get("status") != "verified" or result.get("negative_balances") != 0:
        raise ValueError("independent Escrow/Bank Sandbox/QR integrity failed")
    return result["scope"]


def rehearse(trusted_snapshot, expected_sha256, observed_failure, destination,
             checkpoint_db, task_id="LEDGER-RECOVERY", attempt=1):
    """Validate a pre-pinned backup, independently restore, and journal proofs."""
    source = Path(trusted_snapshot)
    damaged = Path(observed_failure)
    restored = Path(destination)
    checkpoint = Path(checkpoint_db)
    files = (source, damaged, restored, checkpoint)
    if len({p.resolve() for p in files}) != len(files):
        raise ValueError("snapshot, damaged input, destination and journal must be distinct")
    # A journal opened by SQLite must never alias either recovery input.
    if checkpoint.is_symlink() or (checkpoint.exists() and
            (not checkpoint.is_file() or checkpoint.stat().st_nlink != 1)):
        raise ValueError("checkpoint must be a regular file with one link")
    if restored.exists() or restored.is_symlink():
        raise FileExistsError("isolated recovery destination already exists")
    if not source.is_file() or source.is_symlink() or not damaged.is_file() or damaged.is_symlink():
        raise ValueError("snapshot and observed failure must be regular, non-symlink files")
    if not isinstance(expected_sha256, str) or len(expected_sha256) != 64 or any(
            c not in "0123456789abcdef" for c in expected_sha256):
        raise ValueError("externally pinned SHA-256 required")
    if type(attempt) is not int or attempt < 1:
        raise ValueError("invalid recovery attempt")
    if not restored.parent.is_dir() or not checkpoint.parent.is_dir():
        raise FileNotFoundError("recovery parent does not exist")
    # Verify before writing a checkpoint; do not use a checksum computed from
    # untrusted input as its own trust anchor.
    if _digest(source) != expected_sha256:
        raise ValueError("trusted snapshot checksum mismatch")
    if _digest(damaged) == expected_sha256:
        raise ValueError("observed file equals trusted baseline; no recovery needed")
    original_storage = verify_ledger_storage.verify(source)
    if original_storage["status"] != "verified" or original_storage["sha256"] != expected_sha256:
        raise ValueError("trusted snapshot failed independent SQLite verification")
    original_base = verify_ledger_db.verify(source)
    if original_base["status"] != "verified":
        raise ValueError("snapshot failed independent Ledger validation")
    source_contract_scope = _verify_contract_snapshot(source)

    classification = classify_recovery([{
        "_task_id": task_id, "status": "failed", "attempts": attempt - 1
    }])
    if len(classification) != 1 or classification[0]["category"] != "neuro_repair_candidate":
        raise ValueError("original NEURO did not permit a repair candidate")
    # Restrict task IDs and maintain a tamper-evident append-only failure log.
    journal = SmartDump(checkpoint)
    journal.record(task_id, f"detect-{attempt}", "detected", attempt,
                   evidence_sha=_digest(damaged))
    journal.record(task_id, f"repro-{attempt}", "reproduced", attempt,
                   evidence_sha=expected_sha256)

    published = False
    try:
        # Existing Ledger storage implementation publishes a new candidate only.
        storage_report = ledger_storage.restore(source, restored)
        published = True
        # Re-hash the actual restored bytes, not just the storage method's
        # returned metadata: the candidate could change after publication.
        if storage_report["sha256"] != expected_sha256 or _digest(restored) != expected_sha256:
            raise ValueError("restored candidate digest mismatches trusted pin")
        checked_storage = verify_ledger_storage.verify(restored)
        checked_base = verify_ledger_db.verify(restored)
        restored_contract_scope = _verify_contract_snapshot(restored)
        checks = [checked_storage.get("status") == "verified",
                  checked_storage.get("sha256") == expected_sha256,
                  checked_base.get("status") == "verified",
                  restored_contract_scope == source_contract_scope]
        # Reuse the existing licensed Binary Fix gate, not a replacement or mock.
        binary = verify_recovery(source, restored, expected_sha256,
                                 checks, [f"restore-{attempt}", f"verify-{attempt}"])
        if binary.status != "verified_sandbox_only":
            raise ValueError("Binary Fix did not verify isolated recovery")
        if (restored.is_symlink() or restored.stat().st_nlink != 1 or
                _digest(restored) != expected_sha256 or _digest(source) != expected_sha256):
            raise ValueError("candidate or snapshot changed during Binary Fix")
        journal.record(task_id, f"candidate-{attempt}", "candidate_verified", attempt,
                       evidence_sha=expected_sha256, passed=len(checks), total=len(checks))
        journal.record(task_id, f"staged-{attempt}", "staged", attempt,
                       evidence_sha=expected_sha256)
        return {"status": "staged_sandbox_only", "task": task_id,
                "neuro": classification[0]["category"],
                "binary_fix": binary.status, "sha256": expected_sha256,
                "contract_scope": restored_contract_scope,
                "independent_checks_passed": len(checks),
                "independent_checks_total": len(checks),
                "candidate": str(restored),
                "automatic_live_replace": False, "approval": "required"}
    except BaseException:
        if published:
            restored.unlink(missing_ok=True)
        journal.record(task_id, f"rolledback-{attempt}", "rolled_back", attempt)
        raise


def main():
    p = argparse.ArgumentParser(description="Fail-closed local SQLite backup recovery rehearsal")
    p.add_argument("trusted_snapshot")
    p.add_argument("expected_sha256")
    p.add_argument("observed_failure")
    p.add_argument("destination")
    p.add_argument("checkpoint_db")
    p.add_argument("--task-id", default="LEDGER-RECOVERY")
    p.add_argument("--attempt", type=int, default=1)
    args = p.parse_args()
    try:
        report = rehearse(args.trusted_snapshot, args.expected_sha256,
                          args.observed_failure, args.destination,
                          args.checkpoint_db, args.task_id, args.attempt)
        print(json.dumps(report, sort_keys=True))
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
