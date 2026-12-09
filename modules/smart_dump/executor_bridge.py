"""Opt-in bridge from technical Executor failures to CYBRAFIX checkpoints."""
import hashlib
import json
import math
from .smart_dump import SmartDump, HEX

TECHNICAL_TYPES = frozenset({
    "test_basic_task", "audit_dedupe_test_task", "hash_module_test_task"
})

def capture_failure(db_path, result):
    """Store only typed metadata, never raw task data or command output.

    Returns None for unsupported records. Repeated reports of the same
    execution are idempotent; fresh reports retain separate checkpoints.
    No queue writes, command execution, or automatic approval.
    """
    if result.get("type") not in TECHNICAL_TYPES or result.get("status") != "failed":
        return None
    source = result.get("double_sha")
    execution = result.get("execution")
    timestamp = result.get("time")
    if (not isinstance(source, str) or not HEX.fullmatch(source)
            or not isinstance(execution, dict)
            or type(execution.get("returncode")) is not int
            or execution["returncode"] == 0
            or type(timestamp) not in (int, float)
            or not math.isfinite(timestamp) or timestamp <= 0):
        raise ValueError("invalid technical failure metadata")
    task = "executor-" + source
    metadata = [result["type"], source, execution["returncode"], timestamp]
    event = hashlib.sha256(json.dumps(metadata, separators=(",", ":")).encode()).hexdigest()
    dump = SmartDump(db_path)
    history = dump.history(task)
    for old in history:
        if old["event"] == event:
            return old
    attempt = history[-1]["attempt"] + 1 if history else 1
    # The checkpoint's timestamp is the ingestion time. The source failure
    # timestamp and exit code are committed by the event digest.
    return dump.record(task, event, "detected", attempt, evidence_sha=event)
