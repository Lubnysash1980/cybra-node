"""Fail-closed Git update planner for CYBRA devices.

No mutation unless --apply is explicitly passed. Fast-forward only; never
force-reset, clean, stash, merge, or execute downloaded code.
"""
import argparse
import json
from pathlib import Path
from site_builder.device_sync import git, inspect, SyncError

def plan(repo: Path, expected_remote: str) -> dict:
    state = inspect(repo, expected_remote)
    if state["dirty"]:
        raise SyncError("working tree has changes; update refused")
    if state["branch"] != "main":
        raise SyncError("only main can be updated")
    upstream = git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}")
    if upstream != "origin/main":
        raise SyncError("upstream must be origin/main")
    return state

def update(repo: Path, expected_remote: str, apply: bool = False) -> dict:
    state = plan(repo, expected_remote)
    if not apply:
        return {"status": "dry-run", **state}
    # Re-check immediately before the only permitted mutation.
    plan(repo, expected_remote)
    git(repo, "fetch", "--no-tags", "--prune", "origin", "main")
    # Refuse diverged history rather than merging.
    local = git(repo, "rev-parse", "HEAD")
    remote = git(repo, "rev-parse", "refs/remotes/origin/main")
    base = git(repo, "merge-base", local, remote)
    if base != local:
        raise SyncError("non-fast-forward update refused")
    git(repo, "merge", "--ff-only", remote)
    return {"status": "updated", "before": local, "after": git(repo, "rev-parse", "HEAD")}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--expected-remote", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(update(args.repo, args.expected_remote, args.apply), sort_keys=True))

if __name__ == "__main__":
    main()
