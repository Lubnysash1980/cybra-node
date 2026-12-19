import os
import sys
import unittest
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ledger/base"))
import finance_gates as gates
import finance_provider as provider
import finance_recon as recon
import ledger_db

class FinanceFoundationTests(unittest.TestCase):
    def test_default_and_live_block(self):
        self.assertFalse(gates.assert_sandbox_only({})["financial_posting"])
        for name in ("FINANCE_UAH_LIVE", "FINANCE_BSC_LIVE"):
            for value in ("true", "TRUE", "1", ""):
                with self.assertRaises(RuntimeError):
                    gates.assert_sandbox_only({name: value})
        with self.assertRaises(RuntimeError):
            gates.assert_live_allowed()

    def test_provider_does_not_fallback_when_live_requested(self):
        with patch.dict(os.environ, {"FINANCE_UAH_LIVE":"true"}):
            with self.assertRaises(RuntimeError):
                provider.get_provider()

    def test_zero_balance_and_idempotency_guard(self):
        with patch.dict(os.environ, {"FINANCE_UAH_LIVE":"false","FINANCE_BSC_LIVE":"false"}):
            p = provider.get_provider()
            self.addCleanup(p.close)
            for account in ("payer","recipient"):
                ledger_db.create_account(p.db, account, "UAH")
            with self.assertRaises(ValueError):
                p.create_transfer(provider.TransferReq("event","payer","recipient",1))
            self.assertEqual(ledger_db.balance(p.db,"recipient"),0)
            with self.assertRaises(NotImplementedError):
                p.statement(1,2)
            with patch.dict(os.environ, {"FINANCE_UAH_LIVE":"true"}):
                with self.assertRaises(RuntimeError):
                    p.create_transfer(provider.TransferReq("event","payer","recipient",1))

    def test_idempotent_transfer_and_hold(self):
        with patch.dict(os.environ, {"FINANCE_UAH_LIVE":"false","FINANCE_BSC_LIVE":"false"}):
            p = provider.get_provider()
            self.addCleanup(p.close)
            # Explicit synthetic seed, isolated from all actual databases.
            for account in ("fixture_reserve","payer","recipient"):
                ledger_db.create_account(p.db, account, "UAH")
            with p.db:
                p.db.execute("INSERT INTO events(event_id,digest) VALUES (?,?)", ("fixture_seed","synthetic-only"))
                p.db.executemany("INSERT INTO entries(entry_id,account_id,amount_minor,event_id) VALUES (?,?,?,?)",
                    [("seed:debit","fixture_reserve",-1000,"fixture_seed"),("seed:credit","payer",1000,"fixture_seed")])
            req = provider.TransferReq("event","payer","recipient",100)
            self.assertEqual(p.create_transfer(req)["status"],"applied")
            self.assertEqual(p.create_transfer(req)["status"],"already_applied")
            with self.assertRaises(ValueError):
                p.create_transfer(provider.TransferReq("event","payer","recipient",101))
            hold = provider.HoldReq("hold1","payer","recipient",200,int(time.time())+300)
            self.assertEqual(p.hold(hold)["status"],"held")
            self.assertEqual(p.hold(hold)["status"],"already_held")
            self.assertEqual(p.capture("hold1","payer")["status"],"released")
            self.assertEqual(p.capture("hold1","payer")["status"],"already_released")
            hold2 = provider.HoldReq("hold2","payer","recipient",50,int(time.time())+300)
            self.assertEqual(p.hold(hold2)["status"],"held")
            self.assertEqual(p.void("hold2","payer")["status"],"refunded")
            self.assertEqual(ledger_db.balance(p.db,"recipient"),300)
            self.assertEqual(ledger_db.audit(p.db)["status"],"verified")

    def test_reconcile(self):
        row = {"transaction_id":"a","amount_minor":100,"currency":"UAH","status":"settled"}
        self.assertEqual(recon.diff_statements([row],[row])["status"],"matched")
        self.assertEqual(recon.diff_statements([row],[])["missing"],["a"])
        self.assertEqual(recon.diff_statements([],[row])["extra"],["a"])
        self.assertEqual(recon.diff_statements([row],[dict(row,amount_minor=99)])["mismatched"],["a"])
        with self.assertRaises(ValueError):
            recon.diff_statements([row,row],[row])

if __name__ == "__main__":
    unittest.main()
