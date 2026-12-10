"""CYBRAFIX Binary Smart Dump: fail-closed, sandbox-only recovery gate.

This module verifies a *candidate* recovery in an isolated directory. It never
modifies the source, executes commands, touches PM2, or performs a deployment.
"""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import json

@dataclass(frozen=True)
class RecoveryReport:
    status: str
    baseline_sha256: str
    candidate_sha256: str
    tests_passed: int
    tests_total: int
    sync_events: int

def _digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def verify_recovery(baseline, candidate, expected_sha256, test_results, sync_events):
    """Accept only identical verified artifacts, all-green tests and unique sync IDs."""
    if not isinstance(expected_sha256, str) or len(expected_sha256) != 64:
        raise ValueError("invalid trusted SHA-256")
    if any(ch not in "0123456789abcdef" for ch in expected_sha256):
        raise ValueError("invalid trusted SHA-256")
    baseline_sha = _digest(baseline)
    if baseline_sha != expected_sha256:
        raise ValueError("baseline integrity failure")
    candidate_sha = _digest(candidate)
    if candidate_sha != baseline_sha:
        raise ValueError("candidate differs from trusted baseline")
    if not isinstance(test_results, (list, tuple)) or not test_results:
        raise ValueError("missing regression tests")
    if any(type(result) is not bool or not result for result in test_results):
        raise ValueError("regression tests not all green")
    if not isinstance(sync_events, (list, tuple)) or any(
        not isinstance(event, str) or not event for event in sync_events
    ) or len(set(sync_events)) != len(sync_events):
        raise ValueError("duplicate or invalid sync event")
    return RecoveryReport("verified_sandbox_only", baseline_sha, candidate_sha,
                          len(test_results), len(test_results), len(sync_events))
