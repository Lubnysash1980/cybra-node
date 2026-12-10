"""Convert a supplied GitHub Actions runs snapshot into fail-closed CYBRA status.

No network calls. The caller must supply verified GitHub API data and the
expected revision; missing/stale/in-progress checks never become green.
"""
from site_builder.release_status import summarize

REQUIRED = {"Node.js CI", "CYBRA Site Builder", "CYBRA Release Status"}

def from_actions(runs, expected_sha, integrity="unavailable", publish="unavailable"):
    if not isinstance(runs, list) or not isinstance(expected_sha, str) or len(expected_sha) != 40:
        raise ValueError("invalid actions snapshot or revision")
    by_name = {}
    for run in runs:
        if not isinstance(run, dict):
            raise ValueError("invalid run")
        if run.get("head_sha") != expected_sha or run.get("event") not in ("push", "pull_request"):
            continue
        name = run.get("name")
        if name not in REQUIRED:
            continue
        if name in by_name:
            # Duplicate results for a check are ambiguous without a trusted ordering.
            by_name[name] = "failed"
            continue
        by_name[name] = ("passed" if run.get("status") == "completed"
                         and run.get("conclusion") == "success" else "failed")
    build = "passed" if all(by_name.get(name) == "passed" for name in REQUIRED) else "failed"
    sync = "passed" if build == "passed" else "unavailable"
    return summarize(build, sync, integrity, publish)
