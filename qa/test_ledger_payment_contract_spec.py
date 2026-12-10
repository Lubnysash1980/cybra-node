"""Isolated acceptance SPECIFICATION for Ledger Pool/escrow/QR; not production integration tests."""
import unittest
from dataclasses import dataclass, field

@dataclass
class PoolSpec:
    balances: dict = field(default_factory=dict)
    seen: set = field(default_factory=set)

    def transfer(self, sender, recipient, amount, request_id):
        if not isinstance(amount, int) or amount <= 0:
            raise ValueError("positive integer minor units required")
        if request_id in self.seen:
            return False
        if self.balances.get(sender, 0) < amount:
            raise ValueError("insufficient balance")
        self.balances[sender] -= amount
        self.balances[recipient] = self.balances.get(recipient, 0) + amount
        self.seen.add(request_id)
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
        for amount in (0, -1, 1.5, 11):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                p.transfer("buyer", "seller", amount, "tx")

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
        paid = qr_generated and bank_settlement_verified
        self.assertFalse(paid)

if __name__ == "__main__":
    unittest.main()
