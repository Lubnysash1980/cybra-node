"""Offline, fail-closed reconciliation of pseudonymized Board and restored Ledger exports.

Usage: python3 qa/board_ledger_reconcile.py board.json ledger.json manifest.json
The manifest must contain sha256 hashes of both export files and snapshot_id.
Never put actual user exports into GitHub Actions or repository artifacts.
"""
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

FIELDS = ("order_id", "listing_id", "created_at", "delivery_status")

def digest(data):
    return hashlib.sha256(data).hexdigest()

def load(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("export must be a JSON array")
    for row in data:
        if not isinstance(row, dict) or set(row) != set(FIELDS):
            raise ValueError("unexpected export fields")
        if any(not isinstance(row[k], str) or not row[k] for k in FIELDS):
            raise ValueError("all fields must be nonempty strings")
    return data

def reconcile(board, ledger):
    if not board or not ledger:
        raise ValueError("empty comparison is not verification")
    bcount = Counter(r["order_id"] for r in board)
    lcount = Counter(r["order_id"] for r in ledger)
    b = {r["order_id"]: r for r in board}
    l = {r["order_id"]: r for r in ledger}
    ordering = lambda rows: sorted(rows, key=lambda r: (r["created_at"], r["order_id"]), reverse=True)
    return {
        "board_count": len(board), "ledger_count": len(ledger),
        "missing_ids": sorted(b.keys() - l.keys()),
        "unexpected_ids": sorted(l.keys() - b.keys()),
        "duplicate_ids": sorted(set(k for k,v in bcount.items() if v>1) | set(k for k,v in lcount.items() if v>1)),
        "field_mismatches": sorted(k for k in b.keys() & l.keys() if b[k] != l[k]),
        "order_matches": board == ordering(board) and ledger == ordering(ledger)
                         and [r["order_id"] for r in board] == [r["order_id"] for r in ledger],
    }

def verify(board_path, ledger_path, manifest_path):
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    if set(manifest) != {"snapshot_id", "board_sha256", "ledger_sha256"} or not manifest["snapshot_id"]:
        raise ValueError("invalid manifest")
    for path, key in ((board_path,"board_sha256"),(ledger_path,"ledger_sha256")):
        if digest(Path(path).read_bytes()) != manifest[key]:
            raise ValueError("checksum mismatch: " + key)
    result = reconcile(load(board_path), load(ledger_path))
    result["snapshot_id"] = manifest["snapshot_id"]
    result["verified"] = (result["board_count"] == result["ledger_count"] and
                          not any(result[k] for k in ("missing_ids","unexpected_ids","duplicate_ids","field_mismatches"))
                          and result["order_matches"])
    return result


def verify_restored_journal(path):
    """Validate the actual CYBRA Ledger JSONL hash-chain format offline.

    No journal data is printed or uploaded. This checks chain integrity, not
    authorization, snapshot provenance, or equivalence to Board records.
    """
    previous = "0" * 64
    count = 0
    with Path(path).open("r", encoding="utf-8") as stream:
        for count, line in enumerate(stream, 1):
            record = json.loads(line)
            required = {"id", "timestamp", "kind", "data", "previous", "hash"}
            if not isinstance(record, dict) or set(record) != required:
                raise ValueError("invalid journal schema")
            if type(record["id"]) is not int or record["id"] != count or record["previous"] != previous:
                raise ValueError("broken journal sequence")
            canonical = json.dumps({k:v for k,v in record.items() if k != "hash"},
                                   sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            expected = digest(canonical.encode("utf-8"))
            if record["hash"] != expected:
                raise ValueError("journal hash mismatch")
            previous = expected
    if not count:
        raise ValueError("empty restored journal")
    return {"journal_count": count, "journal_head_sha256": previous}

def self_test():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        b = root/"board.json"; l = root/"ledger.json"; m = root/"manifest.json"
        rows = [{"order_id":"o2","listing_id":"a2","created_at":"2026-12-10T10:00:00Z","delivery_status":"pending"},
                {"order_id":"o1","listing_id":"a1","created_at":"2026-12-09T10:00:00Z","delivery_status":"sent"}]
        def write(x,y):
            b.write_text(json.dumps(x)); l.write_text(json.dumps(y))
            m.write_text(json.dumps({"snapshot_id":"synthetic-1","board_sha256":digest(b.read_bytes()),"ledger_sha256":digest(l.read_bytes())}))
        write(rows,rows); assert verify(b,l,m)["verified"]
        write(rows,rows[:1]); assert verify(b,l,m)["missing_ids"] == ["o1"]
        write(rows,rows+[rows[0]]); assert verify(b,l,m)["duplicate_ids"] == ["o2"]
        write(rows,[dict(rows[0],delivery_status="failed"),rows[1]]); assert verify(b,l,m)["field_mismatches"] == ["o2"]
        write(rows,list(reversed(rows))); assert not verify(b,l,m)["order_matches"]
        write(rows,rows); l.write_text(l.read_text()+" ")
        try: verify(b,l,m)
        except ValueError as e: assert "checksum mismatch" in str(e)
        else: raise AssertionError("tampering accepted")
        write([],[])
        try: verify(b,l,m)
        except ValueError: pass
        else: raise AssertionError("empty exports accepted")
        journal = root/"restored.jsonl"
        previous = "0" * 64
        records = []
        for number in range(1, 3):
            item = {"id":number,"timestamp":"2026-12-10T00:00:00Z",
                    "kind":"board_mapping_fixture","data":{"synthetic":number},
                    "previous":previous}
            canonical = json.dumps(item, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            item["hash"] = digest(canonical.encode("utf-8"))
            previous = item["hash"]
            records.append(item)
        journal.write_text("".join(json.dumps(item)+"\\n" for item in records))
        assert verify_restored_journal(journal)["journal_count"] == 2
        records[1]["data"]["synthetic"] = 999
        journal.write_text("".join(json.dumps(item)+"\\n" for item in records))
        try: verify_restored_journal(journal)
        except ValueError as exc: assert "hash mismatch" in str(exc)
        else: raise AssertionError("corrupted restored journal accepted")
        journal.write_text("")
        try: verify_restored_journal(journal)
        except ValueError: pass
        else: raise AssertionError("empty journal accepted")
    print("10 synthetic reconciliation and journal checks passed")

if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "--self-test":
        self_test()
    elif len(sys.argv) == 3 and sys.argv[1] == "--verify-journal":
        try:
            print(json.dumps(verify_restored_journal(sys.argv[2])))
        except (ValueError, OSError, json.JSONDecodeError) as exc:
            print("JOURNAL REJECTED:", exc, file=sys.stderr)
            sys.exit(2)
    elif len(sys.argv) == 4:
        try:
            result = verify(*sys.argv[1:])
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
            sys.exit(0 if result["verified"] else 1)
        except (ValueError, OSError, json.JSONDecodeError) as exc:
            print("RECONCILIATION FAILED:", exc, file=sys.stderr)
            sys.exit(2)
    else:
        sys.exit("Usage: board_ledger_reconcile.py --self-test | board.json ledger.json manifest.json")
