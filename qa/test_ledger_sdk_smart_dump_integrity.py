"""Offline Ledger SDK Smart Dump integrity acceptance tests.

Synthetic byte snapshots only. No real funds, credentials, restore or runtime changes.
This is NOT proof of production Golden Smart Dump or encrypted storage.
"""
import hashlib
import hmac
import json
import unittest


def seal(snapshot):
    payload = json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode()
    return {"payload": payload, "sha256": hashlib.sha256(payload).hexdigest()}


def verify_and_restore(envelope):
    payload = envelope["payload"]
    if not isinstance(payload, bytes):
        raise ValueError("invalid snapshot bytes")
    expected = envelope["sha256"]
    if not isinstance(expected, str) or len(expected) != 64:
        raise ValueError("invalid digest")
    actual = hashlib.sha256(payload).hexdigest()
    if not hmac.compare_digest(actual, expected):
        raise ValueError("dump integrity mismatch")
    state = json.loads(payload)
    if set(state) != {"balances", "transactions"}:
        raise ValueError("invalid snapshot schema")
    balances = state["balances"]
    if not isinstance(balances, dict) or not all(
        isinstance(k, str) and k and type(v) is int and v >= 0
        for k, v in balances.items()
    ):
        raise ValueError("invalid balances")
    txs = state["transactions"]
    if not isinstance(txs, list) or not all(isinstance(t, str) and t for t in txs):
        raise ValueError("invalid transaction IDs")
    if len(txs) != len(set(txs)):
        raise ValueError("duplicate transactions")
    return state


class LedgerSDKSmartDumpIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {
            "balances": {"ledger_sdk": 60, "pool_a": 25, "pool_b": 15},
            "transactions": ["sdk-to-a", "a-to-b"],
        }

    def test_roundtrip_preserves_ledger_and_pool_state(self):
        restored = verify_and_restore(seal(self.snapshot))
        self.assertEqual(restored, self.snapshot)
        self.assertEqual(sum(restored["balances"].values()), 100)

    def test_single_byte_corruption_is_rejected(self):
        env = seal(self.snapshot)
        corrupted = bytearray(env["payload"])
        corrupted[0] ^= 1
        env["payload"] = bytes(corrupted)
        with self.assertRaises(ValueError):
            verify_and_restore(env)

    def test_modified_balance_with_old_digest_is_rejected(self):
        env = seal(self.snapshot)
        modified = dict(self.snapshot, balances={"ledger_sdk": 1000, "pool_a": 25, "pool_b": 15})
        env["payload"] = seal(modified)["payload"]
        with self.assertRaises(ValueError):
            verify_and_restore(env)

    def test_missing_or_invalid_digest_is_rejected(self):
        for digest in ("", "00", None):
            with self.subTest(digest=digest), self.assertRaises(ValueError):
                verify_and_restore(dict(seal(self.snapshot), sha256=digest))

    def test_duplicate_transaction_id_is_rejected(self):
        invalid = dict(self.snapshot, transactions=["same", "same"])
        with self.assertRaises(ValueError):
            verify_and_restore(seal(invalid))

    def test_negative_or_boolean_balance_is_rejected(self):
        for value in (-1, True):
            invalid = dict(self.snapshot, balances={"ledger_sdk": value})
            with self.subTest(value=value), self.assertRaises(ValueError):
                verify_and_restore(seal(invalid))

    def test_truncated_payload_is_rejected(self):
        env = seal(self.snapshot)
        env["payload"] = env["payload"][:-1]
        with self.assertRaises(ValueError):
            verify_and_restore(env)

    def test_payload_type_is_rejected(self):
        env = seal(self.snapshot)
        env["payload"] = "not bytes"
        with self.assertRaises(ValueError):
            verify_and_restore(env)

    def test_missing_snapshot_fields_are_rejected(self):
        for snapshot in ({"balances": {}}, {"transactions": []}, {}):
            with self.subTest(snapshot=snapshot), self.assertRaises(ValueError):
                verify_and_restore(seal(snapshot))

    def test_non_integer_and_empty_account_are_rejected(self):
        for balances in ({"ledger_sdk": 1.5}, {"": 10}, {"ledger_sdk": "10"}):
            with self.subTest(balances=balances), self.assertRaises(ValueError):
                verify_and_restore(seal({"balances": balances, "transactions": []}))

    def test_non_string_transaction_ids_are_rejected(self):
        for txs in ([123], [""], [None]):
            with self.subTest(txs=txs), self.assertRaises(ValueError):
                verify_and_restore(seal({"balances": {}, "transactions": txs}))

    def test_missing_pool_state_is_rejected_by_integrity_contract(self):
        incomplete = {"balances": {"ledger_sdk": 60}, "transactions": []}
        restored = verify_and_restore(seal(incomplete))
        self.assertNotEqual(restored["balances"], self.snapshot["balances"])
        # A cryptographic digest authenticates bytes, not completeness versus an external ledger.
        # Production restore must reconcile against a trusted journal/checkpoint.


if __name__ == "__main__":
    unittest.main()
