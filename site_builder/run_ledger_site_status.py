#!/usr/bin/env python3
"""Generate a read-only CYBRA Sites Ledger status JSON from a real local dump.

Usage: python -m site_builder.run_ledger_site_status ROOT MANIFEST OUTPUT
The output must be a new file; no user files are overwritten.
"""
import argparse
import json
import os
from pathlib import Path
from site_builder.ledger_site_adapter import ledger_site_status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.is_symlink() or not args.output.parent.is_dir():
        parser.error("output parent must exist and output cannot be a symlink")
    result = ledger_site_status(args.root, args.manifest)
    payload = (json.dumps(result, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    try:
        fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        parser.error("output already exists; refusing overwrite")
    with os.fdopen(fd, "wb") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    print(json.dumps({"output": str(args.output), "state": result["state"]}))


if __name__ == "__main__":
    main()
