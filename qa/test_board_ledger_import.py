"""Real CYBRA Board /ledger/export.json -> immutable local Ledger projection.

Negative checks are intentionally about identity, completeness, privacy and
independent verification. No real account, network calls or payment execution.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from qa import board_ledger_import as importer
from qa import verify_board_ledger_import as independent

ROOT = Path(__file__).resolve().parents[1]


class AuthenticatedBoardOfflineImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.board = self.root / "authenticated-export.json"
        self.destination = self.root / "ledger-snapshot"
        self.snapshot = "board-snapshot-a1"
        self.rows = [
            {"id": "order-b", "title": "PRIVATE TITLE MUST NOT BE STORED",
             "createdAt": 1800, "role": "seller", "deliveryStatus": "requested"},
            {"id": "order-a", "title": "Another private ad",
             "createdAt": 1000, "role": "buyer", "deliveryStatus": None},
        ]
        self.make_export()

    def make_export(self, **changes):
        document = {"schema": 1, "role": "all", "limit": 100,
                    "hasMore": False, "orders": self.rows}
        document.update(changes)
        self.board.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        self.pin = hashlib.sha256(self.board.read_bytes()).hexdigest()

    def import_once(self, **kwargs):
        values = dict(source=self.board, expected_sha256=self.pin,
                      snapshot_id=self.snapshot, destination=self.destination)
        values.update(kwargs)
        return importer.import_export(**values)

    def assert_no_snapshot(self):
        self.assertFalse(self.destination.exists())
        self.assertEqual(list(self.root.glob(".ledger-snapshot.stage-*")), [])

    def test_real_board_envelope_and_privacy_preserving_roundtrip(self):
        report = self.import_once()
        self.assertEqual(report["status"], "staged_offline_only")
        self.assertEqual(report["orders"], 2)
        self.assertEqual(report["live_board_sync"], "unverified")
        self.assertFalse(report["financial_posting"])
        self.assertNotIn("PRIVATE TITLE", (self.destination / "ledger.jsonl").read_text())
        self.assertNotIn("Another private ad", (self.destination / "ledger.jsonl").read_text())
        checked = independent.verify(self.board, self.destination, self.pin, self.snapshot)
        self.assertEqual(checked["status"], "verified")
        self.assertEqual(checked["order_count"], 2)
        self.assertEqual(checked["board_sync_status"], "unverified_live")
        self.assertEqual(checked["ledger_head_sha256"], report["ledger_head_sha256"])
        self.assertEqual(len((self.destination / "ledger.jsonl").read_text().splitlines()), 2)
        manifest = json.loads((self.destination / "manifest.json").read_text())
        self.assertEqual(manifest["board_sha256"], self.pin)

    def test_repeat_import_fails_closed_without_overwrite(self):
        self.import_once()
        previous = (self.destination / "ledger.jsonl").read_bytes()
        with self.assertRaises(FileExistsError):
            self.import_once()
        self.assertEqual((self.destination / "ledger.jsonl").read_bytes(), previous)

    def test_source_sha256_mismatch_detected_before_staging(self):
        old_pin = self.pin
        self.rows[0]["deliveryStatus"] = "delivered"
        self.make_export()
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            self.import_once(expected_sha256=old_pin)
        self.assert_no_snapshot()

    def test_truncated_board_export_rejected_even_if_checksum_valid(self):
        self.make_export(hasMore=True)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.import_once()
        self.assert_no_snapshot()

    def test_filtered_role_cannot_masquerade_as_complete_snapshot(self):
        self.make_export(role="buyer")
        with self.assertRaisesRegex(ValueError, "unfiltered"):
            self.import_once()
        self.assert_no_snapshot()

    def test_duplicate_order_rejected(self):
        self.rows.append(self.rows[0].copy())
        self.make_export()
        with self.assertRaisesRegex(ValueError, "duplicate Board order"):
            self.import_once()
        self.assert_no_snapshot()

    def test_ordering_mismatch_rejected(self):
        self.rows.reverse()
        self.make_export()
        with self.assertRaisesRegex(ValueError, "sequence"):
            self.import_once()
        self.assert_no_snapshot()

    def test_private_or_unexpected_field_fails_closed(self):
        self.rows[0]["buyer_email"] = "sensitive@example.invalid"
        self.make_export()
        with self.assertRaisesRegex(ValueError, "unexpected Board order fields"):
            self.import_once()
        self.assert_no_snapshot()

    def test_duplicate_json_key_rejected(self):
        self.board.write_text('{"schema":1,"schema":1,"role":"all","limit":100,"hasMore":false,"orders":[]}')
        self.pin = hashlib.sha256(self.board.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            self.import_once()
        self.assert_no_snapshot()

    def test_invalid_role_status_and_version_rejected(self):
        self.rows[0]["role"] = "owner"
        self.make_export()
        with self.assertRaisesRegex(ValueError, "participant role"):
            self.import_once()
        self.rows[0]["role"] = "seller"
        self.rows[0]["deliveryStatus"] = "PAID"
        self.make_export()
        with self.assertRaisesRegex(ValueError, "delivery status"):
            self.import_once()
        self.rows[0]["deliveryStatus"] = "requested"
        self.make_export(schema=2)
        with self.assertRaisesRegex(ValueError, "version"):
            self.import_once()
        self.assert_no_snapshot()

    def test_empty_snapshot_is_not_evidence_of_sync(self):
        self.make_export(orders=[])
        with self.assertRaisesRegex(ValueError, "1..100"):
            self.import_once()
        self.assert_no_snapshot()

    def test_independent_checker_rejects_modified_journal(self):
        self.import_once()
        journal = self.destination / "ledger.jsonl"
        raw = journal.read_text()
        journal.write_text(raw.replace("order-b", "other-b"))
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            independent.verify(self.board, self.destination, self.pin, self.snapshot)

    def test_independent_checker_rejects_correctly_rehashed_wrong_order(self):
        self.import_once()
        journal = self.destination / "ledger.jsonl"
        raw = journal.read_text().replace("order-b", "other-b")
        journal.write_text(raw)
        manifest_file = self.destination / "manifest.json"
        manifest = json.loads(manifest_file.read_text())
        manifest["ledger_sha256"] = hashlib.sha256(journal.read_bytes()).hexdigest()
        manifest_file.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "sequence/field mismatch"):
            independent.verify(self.board, self.destination, self.pin, self.snapshot)

    def test_manifest_and_source_tampering_rejected(self):
        self.import_once()
        manifest = self.destination / "manifest.json"
        manifest.write_text(manifest.read_text().replace(self.snapshot, "another-snapshot"))
        with self.assertRaisesRegex(ValueError, "manifest"):
            independent.verify(self.board, self.destination, self.pin, self.snapshot)
        self.board.write_bytes(self.board.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "changed since trusted pin"):
            independent.verify(self.board, self.destination, self.pin, self.snapshot)

    def test_mid_import_failure_never_publishes_partial_output(self):
        original = importer.Ledger.append
        calls = []
        def failing_append(ledger, kind, data):
            calls.append(1)
            if len(calls) > 1:
                raise OSError("injected power-loss-before-publish")
            return original(ledger, kind, data)
        with patch.object(importer.Ledger, "append", failing_append):
            with self.assertRaisesRegex(OSError, "power-loss"):
                self.import_once()
        self.assert_no_snapshot()
        self.assertEqual(self.import_once()["orders"], 2)

    def test_cli_with_trusted_pin_and_separate_independent_process(self):
        script = ROOT / "qa" / "board_ledger_import.py"
        verify_script = ROOT / "qa" / "verify_board_ledger_import.py"
        args = [str(self.board), self.pin, self.snapshot, str(self.destination)]
        first = subprocess.run([sys.executable, str(script), *args],
                               capture_output=True, text=True, timeout=20)
        self.assertEqual(first.returncode, 0, first.stderr)
        result = json.loads(first.stdout)
        self.assertEqual(result["status"], "staged_offline_only")
        second = subprocess.run(
            [sys.executable, str(verify_script), str(self.board),
             str(self.destination), self.pin, self.snapshot],
            capture_output=True, text=True, timeout=20)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(json.loads(second.stdout)["status"], "verified")
        self.assertNotIn("PRIVATE TITLE", first.stdout + second.stdout)

    def test_source_is_unmodified(self):
        before = self.board.read_bytes()
        self.import_once()
        self.assertEqual(before, self.board.read_bytes())
        self.assertNotEqual((self.destination / "ledger.jsonl").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
