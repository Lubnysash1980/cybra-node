"""Isolated synthetic dump -> restore -> SHA-256 -> Board/Ledger reconciliation.

This is a test fixture archive, NOT a production Smart Dump or Golden promotion.
No network, secrets, or real financial data.
"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from qa.board_ledger_reconcile import verify, verify_restored_journal

def sha(data):
    return hashlib.sha256(data).hexdigest()

def make_fixture(root):
    source = root / "source"
    source.mkdir()
    rows = [{"order_id":"synthetic-o2","listing_id":"synthetic-l2","created_at":"2026-12-10T11:00:00Z","delivery_status":"pending"},
            {"order_id":"synthetic-o1","listing_id":"synthetic-l1","created_at":"2026-12-10T10:00:00Z","delivery_status":"sent"}]
    board = source / "board.json"
    ledger = source / "ledger.json"
    board.write_text(json.dumps(rows), encoding="utf-8")
    ledger.write_text(json.dumps(rows), encoding="utf-8")
    chain = source / "journal.jsonl"
    previous = "0" * 64
    with chain.open("w", encoding="utf-8") as out:
        for i, row in enumerate(rows, 1):
            entry = {"id":i,"timestamp":row["created_at"],"kind":"board_mapping_fixture",
                     "data":row,"previous":previous}
            canonical = json.dumps(entry,sort_keys=True,ensure_ascii=False,separators=(",",":"))
            entry["hash"] = sha(canonical.encode())
            previous = entry["hash"]
            out.write(json.dumps(entry)+"\n")
    hashes = {p.name:sha(p.read_bytes()) for p in (board,ledger,chain)}
    manifest = {"scope":"synthetic-fixtures-only","snapshot_id":"synthetic-snapshot-1",
                "sha256":hashes}
    (source/"manifest.json").write_text(json.dumps(manifest,sort_keys=True))
    return source

def restore(source, target, expected_manifest_sha):
    if target.exists():
        raise ValueError("destination exists")
    manifest_path = source/"manifest.json"
    if manifest_path.is_symlink() or sha(manifest_path.read_bytes()) != expected_manifest_sha:
        raise ValueError("manifest checksum mismatch")
    manifest = json.loads(manifest_path.read_text())
    if set(manifest) != {"scope","snapshot_id","sha256"} or manifest["scope"] != "synthetic-fixtures-only":
        raise ValueError("invalid scope")
    if set(manifest["sha256"]) != {"board.json","ledger.json","journal.jsonl"}:
        raise ValueError("invalid file set")
    blobs = {}
    for name, digest in manifest["sha256"].items():
        path = source/name
        if path.is_symlink() or not path.is_file() or sha(path.read_bytes()) != digest:
            raise ValueError("dump payload corruption: " + name)
        blobs[name] = path.read_bytes()
    target.mkdir(mode=0o700)
    for name, blob in blobs.items():
        (target/name).write_bytes(blob)
        if sha((target/name).read_bytes()) != manifest["sha256"][name]:
            raise ValueError("restored checksum mismatch")
    comparison_manifest = target/"comparison-manifest.json"
    comparison_manifest.write_text(json.dumps({
        "snapshot_id":manifest["snapshot_id"],
        "board_sha256":manifest["sha256"]["board.json"],
        "ledger_sha256":manifest["sha256"]["ledger.json"]}))
    return verify(target/"board.json",target/"ledger.json",comparison_manifest), verify_restored_journal(target/"journal.jsonl")

class SyntheticDumpRoundtrip(unittest.TestCase):
    def test_restore_reconcile_and_hash_chain(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=make_fixture(root)
            comparison, journal=restore(source,root/"restored",sha((source/"manifest.json").read_bytes()))
            self.assertTrue(comparison["verified"])
            self.assertEqual(journal["journal_count"],2)

    def test_corrupt_dump_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=make_fixture(root)
            expected=sha((source/"manifest.json").read_bytes())
            (source/"journal.jsonl").write_bytes((source/"journal.jsonl").read_bytes()+b"corruption")
            with self.assertRaisesRegex(ValueError,"corruption"):
                restore(source,root/"restored",expected)

    def test_corrupt_manifest_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=make_fixture(root)
            expected=sha((source/"manifest.json").read_bytes())
            (source/"manifest.json").write_text("{}")
            with self.assertRaisesRegex(ValueError,"manifest checksum"):
                restore(source,root/"restored",expected)

    def test_existing_destination_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=make_fixture(root); target=root/"restored"; target.mkdir()
            with self.assertRaisesRegex(ValueError,"destination exists"):
                restore(source,target,sha((source/"manifest.json").read_bytes()))

    def test_symlink_payload_rejected_without_creating_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = make_fixture(root)
            expected = sha((source / "manifest.json").read_bytes())
            payload = source / "ledger.json"
            external = root / "external-ledger.json"
            external.write_bytes(payload.read_bytes())
            payload.unlink()
            payload.symlink_to(external)
            target = root / "restored"
            with self.assertRaisesRegex(ValueError, "corruption"):
                restore(source, target, expected)
            self.assertFalse(target.exists())

    def test_corrupt_board_rejected_without_partial_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = make_fixture(root)
            expected = sha((source / "manifest.json").read_bytes())
            (source / "board.json").write_bytes(b"tampered")
            target = root / "restored"
            with self.assertRaisesRegex(ValueError, "corruption"):
                restore(source, target, expected)
            self.assertFalse(target.exists())

if __name__=="__main__":
    unittest.main()
