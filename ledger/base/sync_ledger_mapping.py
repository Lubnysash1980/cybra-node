#!/usr/bin/env python3
"""Read the Ledger path inventory and execute its mandatory base checks."""
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "ledger" / "base"
MAPPING = BASE / "LEDGER_MAPPING.md"
# A fixed minimum contract prevents silently removing mandatory layers.
ROLES = {1: "Tests", 2: "Real", 3: "Independent verification",
         4: "Integrity + synchronization", 5: "CI for PR and main",
         6: "Multiprocessing test", 7: "Multiprocessing verifier"}

def read_mapping(raw):
    rows = {}
    seen = set()
    for line in raw.decode("utf-8").splitlines():
        if not re.match(r"^\|\s*\d", line):
            continue
        match = re.fullmatch(r"\|\s*(\d+)\. ([^|]+?)\s*\|\s*`([^ `|]+)`\s*\|[^|]+\|", line)
        if not match:
            raise RuntimeError("Malformed mapping row: " + line)
        number, role, relative = match.groups()
        number = int(number)
        path = ROOT / relative
        if number in rows or relative in seen or ROLES.get(number) != role.strip():
            raise RuntimeError("Duplicate or unknown mapping layer: " + line)
        if Path(relative).is_absolute() or not path.resolve().is_relative_to(ROOT) or not path.is_file():
            raise RuntimeError("Missing or unsafe mapping target: " + relative)
        rows[number] = path
        seen.add(relative)
    if set(rows) != set(ROLES):
        raise RuntimeError("Missing mandatory mapping layers: " + str(sorted(set(ROLES)-set(rows))))
    if rows[4].resolve() != Path(__file__).resolve():
        raise RuntimeError("Mapping gate path mismatch")
    return rows

def run(*args):
    subprocess.run([sys.executable, *map(str, args)], cwd=ROOT, check=True)

def main():
    raw = MAPPING.read_bytes()
    rows = read_mapping(raw)
    # The multiprocessing test resolves its real and verifier scripts by filename.
    # Fail if the inventory diverges from those existing contracts.
    if rows[2] != BASE / "ledger_db.py" or rows[3] != BASE / "verify_ledger_db.py" or rows[7] != BASE / "verify_ledger_multiprocessing.py":
        raise RuntimeError("Mapped multiprocessing dependencies do not match its runtime contract")
    run("-m", "unittest", "discover", "-s", rows[1].parent, "-p", rows[1].name, "-v")
    with tempfile.TemporaryDirectory() as temp:
        db = Path(temp) / "ledger.sqlite3"
        run(rows[2], db, "init")
        run(rows[2], db, "account", "alice", "UAH")
        run(rows[2], db, "account", "bob", "UAH")
        run(rows[2], db, "audit")
        run(rows[3], db)
        with closing(sqlite3.connect(db.as_uri()+"?mode=ro", uri=True)) as connection:
            if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("SQLite integrity failed")
            if connection.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("Foreign key integrity failed")
        digest = hashlib.sha256(db.read_bytes()).hexdigest()
    run(rows[6])
    if MAPPING.read_bytes() != raw:
        raise RuntimeError("Mapping changed during execution")
    print(json.dumps({"status": "verified", "scope": "base_gate_only",
        "mapping_sha256": hashlib.sha256(raw).hexdigest(),
        "mapping": {str(k): str(v.relative_to(ROOT)) for k,v in rows.items()},
        "database_sha256": digest,
        "layers": ["test", "real", "independent", "integrity", "multiprocessing"]}))

if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        print(f"Ledger mapping gate FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
