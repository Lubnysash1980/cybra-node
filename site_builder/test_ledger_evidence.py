import json
import tempfile
import unittest
from pathlib import Path
from site_builder.ledger_evidence import collect, finalize, publish

SHA = "abcdef1234567890abcdef1234567890abcdef12"

class LedgerEvidenceTests(unittest.TestCase):
    def test_real_runtime_and_test_required(self):
        ev = collect(SHA, rpc_check=lambda: {"state": "connected_read_only", "chain_id": 56, "block_number": 42, "funds_moved": False})
        self.assertEqual(ev["overall"], "NOT_VERIFIED")
        self.assertEqual(finalize(ev, "PASS")["overall"], "VERIFIED")
    def test_unavailable_is_not_verified(self):
        ev = collect(SHA, rpc_check=lambda: {"state": "unavailable", "reason": "no RPC", "funds_moved": False})
        self.assertEqual(finalize(ev, "PASS")["overall"], "NOT_VERIFIED")
    def test_runtime_error_fails(self):
        def broken(): raise RuntimeError("offline")
        self.assertEqual(finalize(collect(SHA, rpc_check=broken), "PASS")["overall"], "FAIL")
    def test_test_failure_blocks_runtime_success(self):
        ev = collect(SHA, rpc_check=lambda: {"state": "connected_read_only", "block_number": 1, "funds_moved": False})
        self.assertEqual(finalize(ev, "FAIL")["overall"], "FAIL")
    def test_evidence_and_site_are_consistent(self):
        ev = finalize(collect(SHA, rpc_check=lambda: {"state": "unavailable", "reason": "offline"}), "PASS")
        with tempfile.TemporaryDirectory() as tmp:
            digest = publish(ev, tmp)
            self.assertEqual(json.loads((Path(tmp)/"ledger-evidence.json").read_text())["overall"], "NOT_VERIFIED")
            self.assertIn(digest, (Path(tmp)/"index.html").read_text())
            self.assertIn(digest, (Path(tmp)/"ledger-evidence.sha256").read_text())
    def test_invalid_revision_rejected(self):
        with self.assertRaises(ValueError): collect("not-a-sha")
if __name__ == "__main__":
    unittest.main()
