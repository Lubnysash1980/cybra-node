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

if __name__ == "__main__":
    unittest.main()
