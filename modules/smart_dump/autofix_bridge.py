"""Opt-in integration; no automatic execution or approval."""
from .executor_bridge import capture_failure

def dispatch_failure(db_path, result, submit):
    checkpoint = capture_failure(db_path, result)
    if checkpoint is None:
        return {"status": "unsupported", "completed": False}
    if not callable(submit):
        return {"status": "blocked_pending_review", "completed": False,
                "checkpoint": checkpoint["sha256"]}
    try:
        response = submit({"task": checkpoint["task"],
                           "event": checkpoint["event"],
                           "checkpoint": checkpoint["sha256"]})
    except Exception:
        response = None
    status = ("cli_exit_ok_unverified"
              if isinstance(response, dict)
              and response.get("status") == "cli_exit_ok_unverified"
              and response.get("completed") is False
              else "dispatch_failed")
    return {"status": status, "completed": False,
            "checkpoint": checkpoint["sha256"]}
