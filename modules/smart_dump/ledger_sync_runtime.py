"""Offline, one-way Ledger synchronization of explicitly selected files.

Existing identical destination files are skipped; conflicts are never overwritten.
Use private, authorized directories and encrypted containers for sensitive data.
No deletion, network, financial operations, or physical-media attestation.
"""
import argparse
import json
from pathlib import Path
from modules.smart_dump.ledger_runtime import digest, copy_verified, record, root_path

def synchronize(source, destination, names):
    source, destination = root_path(source), root_path(destination)
    if not source.is_dir() or not destination.is_dir() or source == destination:
        raise ValueError("two distinct existing directories required")
    if len(names) != len(set(names)) or not names:
        raise ValueError("unique explicit file names required")
    plan = []
    for name in names:
        src, dst = record(source, name), record(destination, name)
        if not src.is_file() or src.is_symlink():
            raise ValueError("regular source file required")
        expected = digest(src)
        if dst.exists():
            if not dst.is_file() or digest(dst) != expected:
                raise ValueError("destination conflict: " + name)
            plan.append((src, dst, expected, True))
        else:
            plan.append((src, dst, expected, False))
    results = []
    for src, dst, expected, skip in plan:
        if skip:
            if digest(src) != expected or dst.is_symlink() or digest(dst) != expected:
                raise ValueError("file changed during synchronization")
        else:
            copy_verified(src, dst, expected)
        results.append({"name": src.name, "sha256": expected,
                        "status": "unchanged" if skip else "copied"})
    return results

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("destination")
    parser.add_argument("names", nargs="+")
    args = parser.parse_args()
    print(json.dumps({"operation": "sync",
                      "files": synchronize(args.source, args.destination, args.names),
                      "physical_media_verified": False}))

if __name__ == "__main__":
    main()
