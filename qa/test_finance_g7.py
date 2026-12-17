"""G7 mock risk controls; no real payment, no live HUB delivery."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ledger/base"))
import finance_audit as audit
import finance_limits as limits
import finance_hub as hub
import finance_operator as operator
from finance_idempotency import IdempotencyStore

class G7Tests(unittest.TestCase):
    def setUp(self):
        env=patch.dict(os.environ,{"FINANCE_UAH_LIVE":"false","FINANCE_BSC_LIVE":"false"})
        env.start()
        self.addCleanup(env.stop)
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name).resolve()
        self.db=audit.connect(self.folder/"risk-sandbox.sqlite")
        self.addCleanup(self.db.close)
        self.now=2000000000
        self.account="sandbox_default"
        with self.db:
            self.db.execute("INSERT INTO risk_accounts VALUES (?,?,0)",(self.account,self.now-60*86400))
            self.db.execute("INSERT INTO risk_limits VALUES (?,1000,5000,10000,10,20)",(self.account,))
            self.db.executemany("INSERT INTO risk_rules VALUES (?,?,?)",[
                ("BLACKLIST",1,"{}"),("NEW_ACCOUNT_LARGE",0,"{}"),
                ("VELOCITY_BURST",0,"{}"),("AMOUNT_DEVIATION",0,"{}")])
    def req(self,ref="order1",amount=100,account=None):
        return limits.RiskRequest(account or self.account,ref,amount)
    def evaluate(self,ref="order1",amount=100,account=None,now=None):
        return limits.evaluate(self.db,self.req(ref,amount,account),now=self.now if now is None else now)
    def rule(self,code,params):
        with self.db:
            self.db.execute("UPDATE risk_rules SET enabled=1,params=? WHERE code=?",(json.dumps(params),code))
    def event(self,kind="finance.idem.manual_required",subject="create:tx1"):
        with self.db: return hub.enqueue(self.db,kind,subject,self.now,"fixture")

    def test_amount_and_config_change(self):
        self.assertEqual(self.evaluate(amount=1001)["rule_code"],"AMOUNT_LIMIT")
        with self.db: self.db.execute("UPDATE risk_limits SET max_amount=2000")
        a=self.evaluate("order2",1001)
        self.assertEqual(a["decision"],"allow")
        self.assertFalse(a["dispatch_allowed"])
        self.assertEqual(self.evaluate("order2",1001)["rule_code"],"REPLAY_BLOCKED")
        self.assertEqual(self.evaluate("order2",1002)["rule_code"],"REFERENCE_CONFLICT")
    def test_daily_monthly(self):
        with self.db: self.db.execute("UPDATE risk_limits SET daily_amount=150,monthly_amount=250")
        self.assertEqual(self.evaluate(amount=100)["decision"],"allow")
        self.assertEqual(self.evaluate("order2",100)["rule_code"],"DAILY_LIMIT")
        self.assertEqual(self.evaluate("order3",150,now=self.now+86401)["decision"],"allow")
        self.assertEqual(self.evaluate("order4",1,now=self.now+2*86401)["rule_code"],"MONTHLY_LIMIT")
    def test_velocity(self):
        with self.db: self.db.execute("UPDATE risk_limits SET hourly_ops=1")
        self.assertEqual(self.evaluate()["decision"],"allow")
        self.assertEqual(self.evaluate("order2")["rule_code"],"VELOCITY_LIMIT")
        self.assertEqual(self.evaluate("order3",now=self.now+3601)["decision"],"allow")
    def test_no_limits(self):
        self.assertEqual(self.evaluate(account="unknown")["rule_code"],"NO_LIMITS_CONFIGURED")
        self.assertEqual(self.db.execute("SELECT decision FROM risk_audit").fetchone(),("deny",))
    def test_engine_error(self):
        with patch("finance_fraud.evaluate",side_effect=RuntimeError("private")):
            result=self.evaluate()
        self.assertEqual(result["rule_code"],"ENGINE_ERROR")
        self.assertFalse(result["dispatch_allowed"])
        self.assertEqual(self.db.execute("SELECT rule_code FROM risk_audit").fetchone(),("ENGINE_ERROR",))
        with self.db: self.db.execute("UPDATE risk_limits SET max_amount=0")
        self.assertEqual(self.evaluate("order2")["rule_code"],"ENGINE_ERROR")
        with patch.dict(os.environ,{"FINANCE_UAH_LIVE":"true"}):
            with self.assertRaises(RuntimeError): self.evaluate("order3")
    def test_blacklist(self):
        with self.db: self.db.execute("INSERT INTO risk_blacklist VALUES (?)",(self.account,))
        self.assertEqual(self.evaluate()["rule_code"],"BLACKLIST")
        self.assertEqual(self.db.execute("SELECT kind FROM risk_events").fetchone(),("finance.fraud.blocked",))
    def test_new_account_large(self):
        with self.db: self.db.execute("UPDATE risk_accounts SET created=?",(self.now-100,))
        self.rule("NEW_ACCOUNT_LARGE",{"age_days":7,"threshold_kop":500})
        self.assertEqual(self.evaluate(amount=501)["decision"],"escalate")
    def test_velocity_burst(self):
        self.rule("VELOCITY_BURST",{"n":2,"window_min":10})
        self.assertEqual(self.evaluate()["decision"],"allow")
        self.assertEqual(self.evaluate("order2")["rule_code"],"VELOCITY_BURST")
    def test_disabled_rule_and_amount_deviation(self):
        for i in range(5): self.assertEqual(self.evaluate("seed"+str(i),10)["decision"],"allow")
        self.rule("AMOUNT_DEVIATION",{"multiplier":10,"min_samples":5})
        self.assertEqual(self.evaluate("large",101)["rule_code"],"AMOUNT_DEVIATION")
        with self.db: self.db.execute("UPDATE risk_rules SET enabled=0 WHERE code='AMOUNT_DEVIATION'")
        self.assertEqual(self.evaluate("large2",101)["decision"],"allow")
    def test_audit_append_and_atomic_decision(self):
        self.assertEqual(self.evaluate()["decision"],"allow")
        row=self.db.execute("SELECT op,decision,subject FROM risk_audit").fetchone()
        self.assertEqual(row,("risk.check","allow","order1"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM risk_intents").fetchone(),(1,))
        with patch("finance_audit.append",side_effect=sqlite3.OperationalError("audit unavailable")):
            with self.assertRaises(sqlite3.OperationalError): self.evaluate("order2")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM risk_intents").fetchone(),(1,))
    def test_audit_mutations_denied(self):
        self.evaluate()
        for sql in ("UPDATE risk_audit SET decision='deny'","DELETE FROM risk_audit",
                    "INSERT OR REPLACE INTO risk_audit(id,ts,op,subject,decision,rule_code,payload_json) VALUES(1,1,'x','x','deny','x','{}')"):
            with self.subTest(sql=sql):
                with self.assertRaises(sqlite3.IntegrityError):
                    with self.db: self.db.execute(sql)
        self.assertEqual(self.db.execute("SELECT decision FROM risk_audit").fetchone(),("allow",))
    def test_hub_import_and_ack(self):
        store=IdempotencyStore(self.folder/"fixture-idem.sqlite")
        self.addCleanup(store.close)
        def lose(): raise RuntimeError("fixture timeout")
        with self.assertRaises(RuntimeError): store.get_or_create("tx1",{"fixture":True},lose)
        created=store.db.execute("SELECT created FROM mono_operations").fetchone()[0]
        store.escalate_unresolved(now=created+259200)
        hub.import_idem_escalations(self.db,store)
        hub.import_idem_escalations(self.db,store)
        events=[]
        self.assertEqual(hub.deliver(self.db,lambda e: events.append(e) or True),2)
        self.assertEqual({e["kind"] for e in events},{"finance.idem.review_required","finance.idem.manual_required"})
        self.assertEqual(hub.deliver(self.db,lambda e: self.fail("duplicate delivery")),0)
    def test_hub_severity_missing_ack(self):
        self.event()
        self.event("finance.limit.exceeded","order2")
        self.event("finance.fraud.blocked","order3")
        seen=[]
        with self.assertRaises(RuntimeError): hub.deliver(self.db,lambda e: seen.append(e) or False)
        again=[]
        self.assertEqual(hub.deliver(self.db,lambda e: again.append(e) or True),3)
        self.assertEqual(seen[0]["event_id"],again[0]["event_id"])
        self.assertEqual({e["kind"]:e["severity"] for e in again},{"finance.idem.manual_required":"critical","finance.limit.exceeded":"info","finance.fraud.blocked":"warn"})
    def test_operator_approve_is_review_only(self):
        self.event()
        result=operator.action(self.db,"approve","create:tx1",operator_id="owner",reason="fixture review",now=self.now)
        self.assertEqual(result["disposition"],"reviewed")
        self.assertFalse(result["retry_allowed"])
        self.assertEqual(self.db.execute("SELECT operator_id,reason FROM risk_audit").fetchone(),("owner","fixture review"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM risk_intents").fetchone(),(0,))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM risk_events WHERE kind='finance.idem.manual_required'").fetchone(),(1,))
    def test_operator_force_retry_blocked_and_reason(self):
        self.event()
        with self.assertRaises(ValueError): operator.action(self.db,"force-retry","create:tx1",operator_id="owner",reason=" ")
        result=operator.action(self.db,"force-retry","create:tx1",operator_id="owner",reason="fixture only",now=self.now)
        self.assertFalse(result["retry_allowed"])
        self.assertEqual(result["status"],"blocked_pending_verified_psp_resolution")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM risk_events WHERE kind='finance.idem.manual_required'").fetchone(),(1,))
        self.assertEqual(self.db.execute("SELECT decision FROM risk_audit").fetchone(),("deny",))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM risk_intents").fetchone(),(0,))

if __name__=="__main__": unittest.main()
