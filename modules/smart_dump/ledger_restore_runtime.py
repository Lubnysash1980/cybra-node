"""Executable recovery entry point paired with existing Smart Dump tests.

Only use explicitly authorized, private directories and non-sensitive files.
This runs existing regression tests, then performs a real file copy with an
independently supplied digest. It does not claim physical-media attestation.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from modules.smart_dump.ledger_runtime import copy_verified

TEST_MODULES = (
    "modules.smart_dump.test_binary_fix_recovery",
    "modules.smart_dump.test_ledger_atomic_sandbox",
    "modules.smart_dump.test_ledger_recovery_e2e",
)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    if args.snapshot.is_symlink() or args.destination.is_symlink():
        parser.error("symlinks not allowed")
    if not args.destination.parent.is_dir() or args.destination.parent.is_symlink():
        parser.error("existing private destination directory required")
    root = Path(__file__).resolve().parents[2]
    subprocess.run([sys.executable, "-m", "unittest", "-v", *TEST_MODULES],
                   cwd=root, check=True)
    result = copy_verified(args.snapshot, args.destination, args.sha256)
    print(json.dumps({"operation": "restore", "sha256": result,
                      "regressions_passed": True,
                      "physical_media_verified": False}))

if __name__ == "__main__":
    main()
