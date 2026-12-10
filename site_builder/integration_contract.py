"""Fail-closed integration contract for CYBRA site modules.

This is an offline evidence validator, not a live Ledger or GitHub API client.
"""
import re

MODULES = ("ledger", "hub")
STATES = ("unavailable", "passed", "failed")
SHA_PATTERN = re.compile(r"^[0-9a-fA-F]{40}$")

def integration_status(module, *, revision, evidence=None):
    if module not in MODULES:
        raise ValueError("unsupported CYBRA module")
    if not isinstance(revision, str) or not SHA_PATTERN.fullmatch(revision):
        raise ValueError("revision must be a full git commit SHA")
    if evidence is None:
        return {"module": module, "revision": revision, "state": "unavailable",
                "operational": False, "reason": "No verified integration evidence"}
    if not isinstance(evidence, dict):
        raise ValueError("evidence must be an object")
    if set(evidence) != {"module", "revision", "state", "tests_passed", "source"}:
        raise ValueError("unexpected or missing evidence fields")
    if evidence["module"] != module or evidence["revision"] != revision:
        raise ValueError("evidence identity mismatch")
    state = evidence["state"]
    if state not in STATES or type(evidence["tests_passed"]) is not bool:
        raise ValueError("invalid evidence status")
    source = evidence["source"]
    if not isinstance(source, str) or not source.strip() or len(source) > 256:
        raise ValueError("invalid evidence source")
    operational = state == "passed" and evidence["tests_passed"]
    return {"module": module, "revision": revision, "state": state,
            "operational": operational,
            "reason": "Evidence supplied (offline; live connectivity not verified)" if operational
                      else "Integration not verified"}
