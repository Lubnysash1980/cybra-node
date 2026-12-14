#!/usr/bin/env python3
"""One cross-platform Ledger integration entrypoint. No real payments or device access."""
import hashlib
import json
import platform
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from contextlib import closing

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "ledger" / "base"
FILES = {
    "test": BASE / "test_ledger_db.py",
    "real": BASE / "ledger_db.py",
    "verifier": BASE / "verify_ledger_db.py",
    "mapping": BASE / "sync_ledger_mapping.py",
}
def run(*args):
    return subprocess.run([sys.executable, *map(str, args)], cwd=ROOT,
                          check=True, text=True, capture_output=True)
def assert_status(proc, expected):
    output = json.loads(proc.stdout.strip().splitlines()[-1])
    if output.get("status") != expected:
        raise RuntimeError(f"Expected {expected}, got {output}")
    return output

def main():
    for name, path in FILES.items():
        if not path.is_file():
            raise RuntimeError(f"Missing {name}: {path.relative_to(ROOT)}")
    # The same source mapping and tests must pass on each supported host.
    run(FILES["mapping"])
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "ledger.sqlite3"
        real = FILES["real"]
        assert_status(run(real, db, "init"), "initialized")
        for account in ("alice", "bob"):
            assert_status(run(real, db, "account", account, "UAH"), "created")
        assert_status(run(real, db, "audit"), "verified")
        assert_status(run(FILES["verifier"], db), "verified")
        # WAL-safe SQLite backup, then verify the isolated snapshot.
        backup = Path(tmp) / "snapshot.sqlite3"
        with closing(sqlite3.connect(db)) as src, closing(sqlite3.connect(backup)) as dst:
            src.backup(dst)
        assert_status(run(FILES["verifier"], backup), "verified")
        with closing(sqlite3.connect(backup)) as check:
            if check.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("Snapshot integrity failed")
            if check.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("Snapshot foreign key check failed")
        print(json.dumps({
            "status": "verified", "platform": platform.system(),
            "python": platform.python_version(),
            "source_paths": {k: str(v.relative_to(ROOT)) for k, v in FILES.items()},
            "snapshot_sha256": hashlib.sha256(backup.read_bytes()).hexdigest(),
            "layers": ["mapping", "test", "real", "verifier", "snapshot", "integrity"],
        }, sort_keys=True))
if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError,
            sqlite3.Error, json.JSONDecodeError) as exc:
        if isinstance(exc, subprocess.CalledProcessError):
            print(exc.stdout or "", file=sys.stderr)
            print(exc.stderr or "", file=sys.stderr)
        print(f"Ledger integration FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
