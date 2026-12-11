#!/usr/bin/env python3
"""CYBRA Ledger: explicit local file backup to a user-selected device/SD/USB folder.

This operates on files, NOT balances, wallets or fiat. Destination must exist.
Never overwrites an existing file and verifies SHA-256 after copying.
"""
import argparse
import json
from pathlib import Path
from site_builder.ledger_cold_storage import store, verify

def backup_file(source: Path, destination: Path, name: str):
    source = Path(source)
    destination = Path(destination)
    if not destination.is_dir() or destination.is_symlink():
        raise ValueError("select an existing real destination directory")
    if source.is_symlink() or not source.is_file():
        raise ValueError("select a regular source file")
    if source.resolve().parent == destination.resolve():
        raise ValueError("source and destination must be separate")
    result = store(source, destination, name)
    check = verify(destination / name, result["sha256"])
    if check["status"] != "VERIFIED":
        raise IOError("backup verification failed")
    return {"operation": "local_backup", "status": "VERIFIED", "sha256": result["sha256"],
            "bytes": result["bytes"], "destination": str(destination / name),
            "physical_media_verified": False, "financial_operations_enabled": False}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True, type=Path)
    p.add_argument("--destination", required=True, type=Path)
    p.add_argument("--name", required=True)
    a = p.parse_args()
    print(json.dumps(backup_file(a.source, a.destination, a.name), ensure_ascii=False))

if __name__ == "__main__":
    main()
