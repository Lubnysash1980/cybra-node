#!/usr/bin/env python3
"""Safe, read-only device Git preflight for CYBRA site builder.

Supports Termux, Windows, macOS and Linux. Does not fetch, reset, pull,
execute repository scripts, publish, or modify the checkout.
"""
import argparse
import json
from pathlib import Path
import subprocess

class SyncError(RuntimeError):
    pass

def git(repo: Path, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                           text=True, timeout=15, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        raise SyncError("git preflight failed: " + str(exc)) from exc
    return r.stdout.strip()

def inspect(repo: Path, expected_remote: str | None = None) -> dict:
    repo = Path(repo).resolve(strict=True)
    if Path(git(repo, "rev-parse", "--show-toplevel")).resolve() != repo:
        raise SyncError("path must be Git repository root")
    sha = git(repo, "rev-parse", "HEAD")
    branch = git(repo, "symbolic-ref", "--quiet", "--short", "HEAD")
    dirty = bool(git(repo, "status", "--porcelain", "--untracked-files=normal"))
    remote = git(repo, "remote", "get-url", "origin")
    if expected_remote and remote != expected_remote:
        raise SyncError("origin remote mismatch")
    return {"revision": sha, "branch": branch, "dirty": dirty, "origin": remote,
            "build_allowed": not dirty}

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--expected-remote")
    args = p.parse_args()
    report = inspect(args.repo, args.expected_remote)
    print(json.dumps(report, sort_keys=True))
    if report["dirty"]:
        raise SystemExit(2)
