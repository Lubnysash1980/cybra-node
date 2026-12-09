"""CI receipt for synthetic Golden candidates, not live data or promotion."""
import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from modules.cybra_ledger.journal import Ledger
from modules.smart_dump.golden_fixture_dump import create_fixture_dump, restore_fixture_dump, sha256
from modules.smart_dump.smart_dump import SmartDump

ORDER = {"order_id": "ci-fixture-1", "status": "delivered"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["build", "restore"])
    parser.add_argument("artifact", type=Path)
    parser.add_argument("--expected")
    args = parser.parse_args()
    with TemporaryDirectory() as path:
        root = Path(path)
        if args.phase == "build":
            ledger = Ledger(root / "source.jsonl")
            ledger.append("board_order", ORDER)
            dump = SmartDump(root / "source.sqlite")
            dump.record("ci-fixture", "first", "detected", 1)
            create_fixture_dump(ledger.path, dump.path, args.artifact)
            digest = sha256(args.artifact / "manifest.json")
            print(digest)
            return
        if not args.expected:
            parser.error("--expected is required for restore")
        dest = restore_fixture_dump(args.artifact, root / "restore", args.expected)
        journal = Ledger(dest / "ledger.jsonl")
        records = journal.verify()
        if len(records) != 1:
            raise ValueError("unexpected Ledger history")
        record = records[0]
        if record.get("data") != ORDER:
            raise ValueError("unexpected Ledger fixture")
        dump = SmartDump(dest / "checkpoints.sqlite")
        if len(dump.history("ci-fixture")) != 1:
            raise ValueError("unexpected checkpoint history")
        with closing(sqlite3.connect(dest / "checkpoints.sqlite")) as db:
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("SQLite integrity check failed")
        print(json.dumps({"status": "PASS", "scope": "synthetic-fixtures-only",
                          "manifest_sha256": args.expected, "ledger_records": 1,
                          "checkpoints": 1, "sqlite_integrity": "ok"}, sort_keys=True))


if __name__ == "__main__":
    main()
