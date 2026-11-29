#!/usr/bin/env python3
"""Read-only audit of repository gitlinks and their .gitmodules remotes."""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path


def run_git(argv: list[str]) -> tuple[int, str, str]:
    try:
        result = subprocess.run(["git", *argv], capture_output=True, text=True,
                                shell=False, timeout=30)
        return result.returncode, result.stdout, result.stderr
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, "", type(exc).__name__


def parse_gitlinks(raw: str) -> list[dict]:
    items = []
    for line in raw.splitlines():
        if "\t" not in line:
            continue
        meta, path = line.split("\t", 1)
        fields = meta.split()
        if len(fields) == 3 and fields[0] == "160000" and fields[1] == "commit":
            items.append({"path": path, "sha": fields[2]})
    return items


def parse_submodule_config(raw: str) -> dict[str, dict]:
    modules: dict[str, dict] = {}
    for line in raw.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
        else:
            parts = line.split(None, 1)
            if len(parts) != 2:
                continue
            key, value = parts
        prefix = "submodule."
        if not key.startswith(prefix):
            continue
        rest = key[len(prefix):]
        if rest.endswith(".path"):
            name = rest[:-5]
            modules.setdefault(name, {})["path"] = value
        elif rest.endswith(".url"):
            name = rest[:-4]
            modules.setdefault(name, {})["url"] = value
    return modules


def audit() -> dict:
    rc, tree, err = run_git(["ls-tree", "-r", "HEAD"])
    if rc:
        return {"schema": "cybra.submodule-audit.v1", "ok": False, "error": err or tree}
    gitlinks = parse_gitlinks(tree)
    config_path = Path(".gitmodules")
    if config_path.is_file():
        rc, config, err = run_git(["config", "-f", ".gitmodules", "--list"])
        if rc:
            return {"schema": "cybra.submodule-audit.v1", "ok": False,
                    "error": err or config}
        modules = parse_submodule_config(config)
    else:
        modules = {}
    by_path = {item.get("path"): (name, item) for name, item in modules.items()
               if item.get("path")}
    results = []
    for link in gitlinks:
        configured = by_path.get(link["path"])
        name, metadata = configured if configured else (None, {})
        url = metadata.get("url")
        results.append({**link, "submodule": name, "url": url,
                        "status": "configured" if url else "missing_url"})
    unresolved = [item for item in results if item["status"] != "configured"]
    return {"schema": "cybra.submodule-audit.v1", "ok": not unresolved,
            "gitlink_count": len(results),
            "configured_count": len(results) - len(unresolved),
            "unresolved_count": len(unresolved), "items": results}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true",
                        help="exit non-zero if any gitlink lacks a .gitmodules URL")
    args = parser.parse_args()
    report = audit()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report.get("ok") and report.get("error"):
        return 2
    return 1 if args.strict and not report["ok"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
