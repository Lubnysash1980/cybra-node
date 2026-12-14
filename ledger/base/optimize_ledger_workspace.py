#!/usr/bin/env python3
"""Read-only Ledger workspace optimizer: independent checks without idle waits.

Does not delete files, alter databases, merge branches, or run financial operations.
"""
import argparse
import concurrent.futures
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TASKS = {
    "base-tests": [sys.executable, "-m", "unittest", "discover", "-s", str(ROOT / "ledger/base"), "-p", "test_ledger_db.py"],
    "multiprocessing": [sys.executable, str(ROOT / "ledger/base/test_ledger_multiprocessing.py")],
    "mapping": [sys.executable, str(ROOT / "ledger/base/sync_ledger_mapping.py")],
}

def run(name, command, timeout):
    started = time.monotonic()
    try:
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=timeout, check=False)
        return {"task": name, "status": "passed" if result.returncode == 0 else "failed",
                "exit_code": result.returncode, "seconds": round(time.monotonic() - started, 2),
                "output_tail": (result.stdout + "\n" + result.stderr)[-1500:]}
    except subprocess.TimeoutExpired:
        return {"task": name, "status": "timeout", "seconds": round(time.monotonic() - started, 2)}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()
    if not 1 <= args.workers <= 3 or not 10 <= args.timeout <= 900:
        parser.error("workers must be 1..3 and timeout 10..900 seconds")
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(run, name, command, args.timeout): name for name, command in TASKS.items()}
        results = [future.result() for future in concurrent.futures.as_completed(futures)]
    results.sort(key=lambda item: item["task"])
    ok = all(item["status"] == "passed" for item in results)
    print(json.dumps({"status": "passed" if ok else "failed", "parallel_workers": args.workers, "checks": results}, ensure_ascii=False))
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
