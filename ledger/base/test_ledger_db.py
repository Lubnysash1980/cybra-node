import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
def load(name):
    spec=importlib.util.spec_from_file_location(name,HERE/(name+".py"))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
ledger=load("ledger_db")
verifier=load("verify_ledger_db")

class LedgerBaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/"ledger.sqlite3"
        self.db=ledger.connect(self.path)
        ledger.initialize(self.db)
        for account in ("reserve","alice","bob"):
            ledger.create_account(self.db,account,"CYBRA")
        # Fixture only: balanced initial allocation is not a production mint/deposit API.
        with self.db:
            self.db.execute("INSERT INTO events(event_id,digest) VALUES ('fixture','fixture')")
            self.db.executemany("INSERT INTO entries(entry_id,account_id,amount_minor,event_id) VALUES (?,?,?,'fixture')",[
                ("fixture:debit","reserve",-1000),("fixture:credit","alice",1000)])
        # Reset negative reserve fixture to zero via another balanced fixture allocation.
        # Negative balance is intentionally detectable by independent verifier.
    def tearDown(self):
        self.db.close();self.tmp.cleanup()
    def test_transfer_is_atomic_and_idempotent(self):
        self.assertEqual(ledger.transfer(self.db,"t1","alice","bob",250),"applied")
        self.assertEqual(ledger.transfer(self.db,"t1","alice","bob",250),"already_applied")
        self.assertEqual(ledger.balance(self.db,"alice"),750)
        self.assertEqual(ledger.balance(self.db,"bob"),250)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM entries WHERE event_id='t1'").fetchone()[0],2)
        with self.assertRaisesRegex(ValueError,"Conflicting"):
            ledger.transfer(self.db,"t1","alice","bob",300)
        with self.assertRaisesRegex(ValueError,"Insufficient"):
            ledger.transfer(self.db,"t2","alice","bob",2000)
    def test_currency_and_input_validation(self):
        ledger.create_account(self.db,"usd","USD")
        with self.assertRaisesRegex(ValueError,"currencies"):
            ledger.transfer(self.db,"cross","alice","usd",1)
        for amount in (0,-1,1.2,True):
            with self.assertRaises(ValueError):
                ledger.transfer(self.db,"bad","alice","bob",amount)
    def test_verifier_detects_invalid_balance_and_corruption(self):
        self.assertEqual(verifier.verify(self.path)["status"],"failed")
        self.assertEqual(verifier.verify(self.path)["negative_balances"],1)
        self.db.execute("DELETE FROM entries WHERE entry_id='fixture:debit'")
        self.db.commit()
        self.assertGreater(verifier.verify(self.path)["invalid_pairs"],0)
    def test_clean_empty_database(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"empty.sqlite3"
            with ledger.connect(p) as db:ledger.initialize(db)
            self.assertEqual(verifier.verify(p)["status"],"verified")

if __name__=="__main__":unittest.main()
