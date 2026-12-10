"""Synthetic Ledger pool, escrow and QR contract tests; not production payment tests."""
import unittest
from dataclasses import dataclass, field

@dataclass
class PoolSpec:
    balances: dict = field(default_factory=dict)
    seen: dict = field(default_factory=dict)

    def transfer(self, sender, recipient, amount, request_id):
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
            raise ValueError("positive integer minor units required")
        if not sender or not recipient or sender == recipient or not request_id:
            raise ValueError("distinct accounts and request ID required")
        operation = (sender, recipient, amount)
        if request_id in self.seen:
            if self.seen[request_id] != operation:
                raise ValueError("idempotency key reused for different transfer")
            return False
        if self.balances.get(sender, 0) < amount:
            raise ValueError("insufficient balance")
        self.balances[sender] -= amount
        self.balances[recipient] = self.balances.get(recipient, 0) + amount
        self.seen[request_id] = operation
        return True

@dataclass
class EscrowSpec:
    funded_verified: bool = False
    state: str = "pending"
    confirmations: dict = field(default_factory=dict)

    def release(self):
        if self.state != "held" or not self.funded_verified:
            raise ValueError("verified hold required")
        if not all(self.confirmations.get(k) is True for k in ("seller_proof", "buyer_confirm")):
            raise ValueError("release conditions missing")
        self.state = "released"

class PaymentContractSpecification(unittest.TestCase):
    def test_pool_transfer_conserves_funds_and_is_idempotent(self):
        p = PoolSpec({"buyer": 100, "seller": 0})
        self.assertTrue(p.transfer("buyer", "seller", 40, "tx-1"))
        self.assertFalse(p.transfer("buyer", "seller", 40, "tx-1"))
        self.assertEqual(p.balances, {"buyer": 60, "seller": 40})
        self.assertEqual(sum(p.balances.values()), 100)

    def test_pool_rejects_overdraft_and_invalid_amount(self):
        p = PoolSpec({"buyer": 10})
        for amount in (0, -1, 1.5, True, 11):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                p.transfer("buyer", "seller", amount, "tx")
        self.assertEqual(p.balances, {"buyer": 10})

    def test_pool_rejects_self_transfer_and_missing_ids(self):
        p = PoolSpec({"buyer": 100})
        for sender, recipient, request_id in (("buyer", "buyer", "a"), ("", "seller", "b"), ("buyer", "", "c"), ("buyer", "seller", "")):
            with self.subTest(sender=sender, recipient=recipient, request_id=request_id), self.assertRaises(ValueError):
                p.transfer(sender, recipient, 10, request_id)
        self.assertEqual(p.balances, {"buyer": 100})

    def test_idempotency_key_cannot_authorize_different_transfer(self):
        p = PoolSpec({"buyer": 100, "seller": 0, "other": 0})
        p.transfer("buyer", "seller", 20, "tx-1")
        for recipient, amount in (("other", 20), ("seller", 30)):
            with self.subTest(recipient=recipient, amount=amount), self.assertRaises(ValueError):
                p.transfer("buyer", recipient, amount, "tx-1")
        self.assertEqual(p.balances, {"buyer": 80, "seller": 20, "other": 0})

    def test_escrow_requires_verified_funding_and_all_conditions(self):
        e = EscrowSpec(state="held", confirmations={"seller_proof": True})
        with self.assertRaises(ValueError):
            e.release()
        e.funded_verified = True
        with self.assertRaises(ValueError):
            e.release()
        e.confirmations["buyer_confirm"] = True
        e.release()
        self.assertEqual(e.state, "released")
        with self.assertRaises(ValueError):
            e.release()

    def test_dispute_never_releases(self):
        e = EscrowSpec(True, "disputed", {"seller_proof": True, "buyer_confirm": True})
        with self.assertRaises(ValueError):
            e.release()

    def test_qr_is_not_settlement_evidence(self):
        qr_generated = True
        bank_settlement_verified = False
        self.assertFalse(qr_generated and bank_settlement_verified)


@dataclass
class SecureTransferSpec:
    """Acceptance model only: flags stand in for real TLS, signatures and authorization."""
    balances: dict = field(default_factory=dict)
    seen: dict = field(default_factory=dict)

    def send(self, source, destination, amount, request_id, *, tls_verified,
             peer_authenticated, signature_valid, authorized, destination_allowed,
             currency_match, expired=False):
        if not all((tls_verified, peer_authenticated, signature_valid, authorized,
                    destination_allowed, currency_match)) or expired:
            raise PermissionError("secure channel or transfer authorization failed")
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
            raise ValueError("invalid minor-unit amount")
        if not source or not destination or source == destination or not request_id:
            raise ValueError("invalid transfer identifiers")
        operation = (source, destination, amount)
        if request_id in self.seen:
            if self.seen[request_id] != operation:
                raise ValueError("replayed request with changed payload")
            return False
        if self.balances.get(source, 0) < amount:
            raise ValueError("insufficient balance")
        self.balances[source] -= amount
        self.balances[destination] = self.balances.get(destination, 0) + amount
        self.seen[request_id] = operation
        return True

class SecureLedgerPoolContractSpecification(unittest.TestCase):
    def setUp(self):
        self.p = SecureTransferSpec({"ledger_asd": 100, "pool_a": 0, "pool_b": 0})
        self.kw = dict(tls_verified=True, peer_authenticated=True,
                       signature_valid=True, authorized=True,
                       destination_allowed=True, currency_match=True)

    def test_asd_to_pool_conserves_funds(self):
        self.assertTrue(self.p.send("ledger_asd", "pool_a", 40, "transfer-1", **self.kw))
        self.assertEqual(self.p.balances, {"ledger_asd": 60, "pool_a": 40, "pool_b": 0})
        self.assertEqual(sum(self.p.balances.values()), 100)

    def test_pool_to_pool_conserves_funds(self):
        self.p.send("ledger_asd", "pool_a", 60, "transfer-1", **self.kw)
        self.p.send("pool_a", "pool_b", 25, "transfer-2", **self.kw)
        self.assertEqual(self.p.balances["pool_a"], 35)
        self.assertEqual(self.p.balances["pool_b"], 25)
        self.assertEqual(sum(self.p.balances.values()), 100)

    def test_channel_and_authorization_fail_closed(self):
        for field_name in ("tls_verified", "peer_authenticated", "signature_valid",
                           "authorized", "destination_allowed", "currency_match"):
            with self.subTest(field=field_name):
                flags = dict(self.kw, **{field_name: False})
                with self.assertRaises(PermissionError):
                    self.p.send("ledger_asd", "pool_a", 10, field_name, **flags)
        self.assertEqual(self.p.balances["ledger_asd"], 100)

    def test_expired_request_rejected_without_mutation(self):
        with self.assertRaises(PermissionError):
            self.p.send("ledger_asd", "pool_a", 10, "expired", expired=True, **self.kw)
        self.assertEqual(self.p.balances["pool_a"], 0)

    def test_replay_and_payload_substitution(self):
        self.p.send("ledger_asd", "pool_a", 10, "once", **self.kw)
        self.assertFalse(self.p.send("ledger_asd", "pool_a", 10, "once", **self.kw))
        with self.assertRaises(ValueError):
            self.p.send("ledger_asd", "pool_b", 10, "once", **self.kw)
        self.assertEqual(sum(self.p.balances.values()), 100)

    def test_overdraft_and_invalid_amount_fail_closed(self):
        for amount in (0, -1, True, 101):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                self.p.send("ledger_asd", "pool_a", amount, "invalid", **self.kw)
        self.assertEqual(self.p.balances["ledger_asd"], 100)

if __name__ == "__main__":
    unittest.main()
