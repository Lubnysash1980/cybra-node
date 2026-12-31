import importlib.util
from contextlib import closing
import concurrent.futures
import sqlite3
import subprocess
import sys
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
            with closing(ledger.connect(p)) as db:ledger.initialize(db)
            self.assertEqual(verifier.verify(p)["status"],"verified")

    def test_balances(self):
        self.assertEqual(ledger.balance(self.db,"alice"),1000)
        self.assertEqual(ledger.balance(self.db,"bob"),0)
        self.assertEqual(ledger.transfer(self.db,"bal-1","alice","bob",375),"applied")
        self.assertEqual((ledger.balance(self.db,"alice"),ledger.balance(self.db,"bob")),(625,375))
        # Known unfunded synthetic reserve is forbidden by independent verifier.
        self.assertEqual(verifier.verify(self.path)["negative_balances"],1)

    def test_sum_invariant(self):
        before = self.db.execute("SELECT COALESCE(SUM(amount_minor),0) FROM entries").fetchone()[0]
        self.assertEqual(before,0)
        ledger.transfer(self.db,"sum-1","alice","bob",300)
        after = self.db.execute("SELECT COALESCE(SUM(amount_minor),0) FROM entries").fetchone()[0]
        self.assertEqual(after,0)
        self.assertEqual(self.db.execute("SELECT SUM(amount_minor) FROM entries WHERE event_id='sum-1'").fetchone()[0],0)
        self.assertEqual(ledger.audit(self.db)["status"],"verified")
        self.assertEqual(verifier.verify(self.path)["negative_balances"],1)

    def test_atomic_transfer(self):
        # Fault injection after debit but before credit must roll back event and BOTH legs.
        self.db.execute("""
          CREATE TRIGGER fail_credit BEFORE INSERT ON entries
          WHEN NEW.entry_id='atomic-1:credit'
          BEGIN SELECT RAISE(ABORT,'injected credit failure'); END
        """)
        start = (ledger.balance(self.db,"alice"),ledger.balance(self.db,"bob"))
        with self.assertRaisesRegex(sqlite3.DatabaseError,"injected credit failure"):
            ledger.transfer(self.db,"atomic-1","alice","bob",200)
        self.assertEqual((ledger.balance(self.db,"alice"),ledger.balance(self.db,"bob")),start)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM events WHERE event_id='atomic-1'").fetchone()[0],0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM entries WHERE event_id='atomic-1'").fetchone()[0],0)
        self.db.execute("DROP TRIGGER fail_credit")
        self.assertEqual(ledger.transfer(self.db,"atomic-1","alice","bob",200),"applied")
        self.assertEqual(ledger.transfer(self.db,"atomic-1","alice","bob",200),"already_applied")
        self.assertEqual(ledger.audit(self.db)["status"],"verified")

class RiskTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'test.db'
        self.db=ledger.connect(self.path)
        self.addCleanup(self.db.close)
        ledger.initialize(self.db)
        for name in ['source','a','a2','b','CYBRA_POOL','point']:
            ledger.create_account(self.db,name,'UAH')
        for name in ('a','a2','b'):
            with self.db:
                self.db.execute("INSERT INTO events(event_id,digest) VALUES (?,?)",(name,'fixture'))
                self.db.executemany("INSERT INTO entries(entry_id,account_id,amount_minor,event_id) VALUES (?,?,?,?)",
                    [(name+'1','source',-20000000,name),(name+'2',name,20000000,name)])
        ledger.CYBRA_POINTS=frozenset({'point'})
        ledger.CUSTOMERS={'a':'one','a2':'one'}
        self.addCleanup(setattr,ledger,'CYBRA_POINTS',frozenset())
        self.addCleanup(setattr,ledger,'CUSTOMERS',{})

    def test_exact_boundaries_and_spoof(self):
        for n,risk in [(999999,'green'),(1000000,'yellow'),(4999999,'yellow'),(5000000,'red')]:
            self.assertEqual(ledger.transfer_status(self.db,'a','CYBRA_POOL',n)['risk'],risk)
        with self.assertRaisesRegex(ValueError,'RED_EXTERNAL_BLOCKED'):
            ledger.transfer(self.db,'bad','a','CYBRA_POOL',5000000)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM events WHERE event_id='bad'").fetchone()[0],0)
        self.assertEqual(ledger.balance(self.db,'a'),20000000)

    def test_linked_accounts_retry_points_and_window(self):
        ledger.transfer(self.db,'x','a','b',4999999)
        self.assertEqual(ledger.transfer(self.db,'x','a','b',4999999),'already_applied')
        ledger.transfer(self.db,'p','a','point',5000000)
        ledger.transfer(self.db,'i','b','a',50)
        with self.assertRaisesRegex(ValueError,'RED_EXTERNAL_BLOCKED'):
            ledger.transfer(self.db,'y','a2','b',1)
        with self.db:
            self.db.execute("UPDATE entries SET created_at=datetime('now','-24 hours') WHERE event_id='x'")
        self.assertEqual(ledger.transfer(self.db,'y','a2','b',1),'applied')

    def test_existing_red_only_point(self):
        ledger.transfer(self.db,'x','a','b',4000000)
        with self.db:
            self.db.execute("UPDATE entries SET amount_minor=amount_minor*2 WHERE event_id='x'")
        state=ledger.transfer_status(self.db,'a','point',1)
        self.assertEqual((state['risk'],state['blocked']),('red',False))
        ledger.transfer(self.db,'p','a','point',1)
        with self.assertRaisesRegex(ValueError,'RED_EXTERNAL_BLOCKED'):
            ledger.transfer(self.db,'outside','a','b',1)

    def test_malformed_history(self):
        ledger.transfer(self.db,'x','a','b',1)
        with self.db:
            self.db.execute("UPDATE entries SET created_at='bad' WHERE event_id='x'")
        with self.assertRaisesRegex(ValueError,'Invalid risk history'):
            ledger.transfer(self.db,'y','a','b',2)

    def test_simultaneous_requests(self):
        def attempt(n):
            with closing(ledger.connect(self.path)) as db:
                try:return ledger.transfer(db,str(n),'a','b',3000000)
                except ValueError as e:return str(e)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(attempt,[10,11]),['applied','RED_EXTERNAL_BLOCKED'])

class LedgerInitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "init.sqlite3"

    def test_first_and_repeat_start_preserves_data(self):
        with closing(ledger.connect(self.path)) as db:
            ledger.initialize(db)
            ledger.create_account(db, "alice", "UAH")
            ledger.initialize(db)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT account_id,currency FROM accounts").fetchall(), [("alice","UAH")])
        self.assertEqual(verifier.verify(self.path)["status"], "verified")

    def test_partial_schema_rejected_without_modification(self):
        with closing(ledger.connect(self.path)) as db:
            db.execute("CREATE TABLE accounts (account_id TEXT)")
            db.commit()
            before = db.execute("SELECT name,sql FROM sqlite_master ORDER BY name").fetchall()
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                ledger.initialize(db)
            self.assertEqual(db.execute("SELECT name,sql FROM sqlite_master ORDER BY name").fetchall(), before)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)
        self.assertEqual(verifier.verify(self.path)["status"], "failed")

    def test_unsupported_version_rejected(self):
        with closing(ledger.connect(self.path)) as db:
            db.execute("PRAGMA user_version = 99")
            with self.assertRaisesRegex(ValueError, "Unsupported"):
                ledger.initialize(db)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 99)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0], 0)

    def test_legacy_complete_schema_migration(self):
        with closing(ledger.connect(self.path)) as db:
            db.executescript(ledger.SCHEMA)
            ledger.create_account(db, "old", "EUR")
            ledger.initialize(db)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT account_id FROM accounts").fetchone()[0], "old")

    def test_concurrent_startup(self):
        def start(_):
            with closing(ledger.connect(self.path)) as db:
                ledger.initialize(db)
                return db.execute("PRAGMA user_version").fetchone()[0]
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as workers:
            self.assertEqual(list(workers.map(start, range(8))), [1]*8)
        self.assertEqual(verifier.verify(self.path)["status"], "verified")

    def test_missing_parent_rejected(self):
        with self.assertRaisesRegex(ValueError, "parent directory"):
            ledger.connect(self.path / "absent" / "ledger.sqlite3")
        self.assertFalse(self.path.exists())

    def test_dependency_order(self):
        statements = []
        with closing(ledger.connect(self.path)) as db:
            db.set_trace_callback(statements.append)
            ledger.initialize(db)
        ddl = [s.strip() for s in statements if s.strip().startswith("CREATE")]
        self.assertLess(next(i for i,s in enumerate(ddl) if s.startswith("CREATE TABLE IF NOT EXISTS accounts")), next(i for i,s in enumerate(ddl) if s.startswith("CREATE TABLE IF NOT EXISTS entries")))
        self.assertLess(next(i for i,s in enumerate(ddl) if s.startswith("CREATE TABLE IF NOT EXISTS entries")), next(i for i,s in enumerate(ddl) if s.startswith("CREATE INDEX")))
        self.assertEqual(verifier.verify(self.path)["status"], "verified")

    def test_missing_config(self):
        result = subprocess.run([sys.executable, str(HERE/"ledger_db.py")], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("database", result.stderr)
        self.assertFalse(self.path.exists())

    def test_init_rollback(self):
        with closing(ledger.connect(self.path)) as db:
            db.set_authorizer(lambda action,*args: sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_CREATE_INDEX and args[0] == "entries_account" else sqlite3.SQLITE_OK)
            with self.assertRaises(sqlite3.DatabaseError):
                ledger.initialize(db)
            db.set_authorizer(None)
            self.assertEqual(db.execute("SELECT name FROM sqlite_master").fetchall(), [])
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)
            ledger.initialize(db)
        self.assertEqual(verifier.verify(self.path)["status"], "verified")

    def test_restart_recovery(self):
        command = [sys.executable, str(HERE/"ledger_db.py"), str(self.path)]
        subprocess.run(command+["init"], check=True, capture_output=True)
        subprocess.run(command+["account","alice","UAH"], check=True, capture_output=True)
        subprocess.run(command+["init"], check=True, capture_output=True)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT account_id,currency FROM accounts").fetchall(), [("alice","UAH")])
        self.assertEqual(verifier.verify(self.path)["status"], "verified")

    def test_interrupted_startup(self):
        code = "import os,sys; sys.path.insert(0,sys.argv[1]); import ledger_db as l; db=l.connect(sys.argv[2]); db.set_trace_callback(lambda s: os._exit(73) if s.strip().startswith('CREATE INDEX') else None); l.initialize(db)"
        result = subprocess.run([sys.executable,"-c",code,str(HERE),str(self.path)], capture_output=True)
        self.assertEqual(result.returncode, 73)
        with closing(ledger.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT name FROM sqlite_master").fetchall(), [])
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)
            ledger.initialize(db)
        self.assertEqual(verifier.verify(self.path)["status"], "verified")

if __name__=="__main__":unittest.main()

