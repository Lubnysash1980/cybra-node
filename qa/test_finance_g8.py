"""G8 emergency/recovery tests: private disposable state, no live provider."""
import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
import httpx
from cryptography.exceptions import InvalidTag
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ledger/base"))
import finance_audit as audit
import finance_control as cli
import finance_hub as hub
import finance_hub_delivery as delivery
import finance_kill_switch as kill
import finance_limits as limits
import finance_recovery as recovery
import finance_smart_dump as dump
from finance_idempotency import IdempotencyStore
from finance_monobank import MonobankProvider,InvoiceReq,ProviderError

class G8Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        env=patch.dict(os.environ,{"FINANCE_UAH_LIVE":"false","FINANCE_BSC_LIVE":"false","FINANCE_KILL_SWITCH":"0"})
        env.start(); self.addCleanup(env.stop)
        root_patch=patch("finance_kill_switch.default_root",return_value=self.root)
        root_patch.start(); self.addCleanup(root_patch.stop)
        self.control=kill.KillSwitch()
        self.risk=audit.connect(self.root/"risk-sandbox.sqlite")
        self.addCleanup(self.risk.close)
        self.store=IdempotencyStore(self.root/"idem-sandbox.sqlite")
        self.addCleanup(self.store.close)
        (self.root/"idem-sandbox.sqlite").chmod(0o600)
        self.now=int(time.time())+120
        date=datetime.fromtimestamp(self.now,timezone.utc).isoformat()
        self.row={"invoiceId":"invoice1","reference":"order1","amount":10000,"profitAmount":10000,"ccy":980,"status":"success","date":date}
        self.detail={"invoiceId":"invoice1","reference":"order1","amount":10000,"ccy":980,"status":"success","createdDate":date}
        self.rows=[self.row]
        self.calls=[]
        self.provider=MonobankProvider(self.store,httpx.MockTransport(self.handle))
        self.addCleanup(self.provider.close)
        self.req=InvoiceReq("tx1",10000,"order1","Fixture","https://example.invalid/r","https://example.invalid/h")

    def handle(self,request):
        path=request.url.path.rsplit("/",1)[-1]
        self.calls.append((request.method,path))
        if path=="create": raise httpx.ReadTimeout("fixture timeout",request=request)
        if path=="statement": return httpx.Response(200,json={"list":self.rows})
        if path=="status":
            self.assertEqual(list(request.url.params.multi_items()),[("invoiceId","invoice1")])
            return httpx.Response(200,json=self.detail)
        raise AssertionError("unexpected dispatch")

    def stop(self,**kw):
        return self.control.engage("owner","fixture incident","incident1",**kw)

    def unresolved(self):
        with self.assertRaises(ProviderError): self.provider.create_invoice(self.req)
        self.calls.clear()

    def state(self):
        return self.store.db.execute("SELECT key,state,receipt FROM mono_operations").fetchall()

    def event(self):
        with self.risk: return hub.enqueue(self.risk,"finance.idem.manual_required","create:tx1",self.now,"fixture")

    def test_marker_blocks_before_risk_and_provider(self):
        self.stop()
        with patch("finance_fraud.evaluate") as fraud,patch("finance_hub.enqueue") as emit:
            with self.assertRaises(kill.KillSwitchActive):
                limits.evaluate(self.risk,limits.RiskRequest("sandbox_default","order1",100))
            fraud.assert_not_called(); emit.assert_not_called()
        for fn in (lambda:self.provider.create_invoice(self.req),lambda:self.provider.auth(self.req),lambda:self.provider.capture("invoice1"),lambda:self.provider.void("invoice1")):
            with self.assertRaises(kill.KillSwitchActive): fn()
        self.assertEqual(self.calls,[])
        self.assertEqual(self.state(),[])
        self.assertEqual(self.risk.execute("SELECT COUNT(*) FROM risk_events").fetchone(),(0,))

    def test_env_blocks_without_marker(self):
        self.assertFalse(self.control.status()["active"])
        with patch.dict(os.environ,{"FINANCE_KILL_SWITCH":"1"}):
            with self.assertRaises(kill.KillSwitchActive): self.provider.create_invoice(self.req)
        self.assertEqual(self.calls,[])

    def test_corrupt_and_unreadable_fail_closed(self):
        self.control.path.write_text("{")
        self.control.path.chmod(0o600)
        self.assertEqual(self.control.status()["source"],"read_error")
        with self.assertRaises(kill.KillSwitchActive): self.provider.create_invoice(self.req)
        self.control.path.chmod(0o644)
        self.assertTrue(self.control.status()["active"])
        self.assertIn("kill_switch.read_error",(self.root/"control-audit.jsonl").read_text())

    def test_engage_exclusive(self):
        self.stop()
        first=self.control.path.read_bytes()
        with self.assertRaises(FileExistsError): self.control.engage("other","second","incident2")
        self.assertEqual(self.control.path.read_bytes(),first)

    def test_reads_allowed_under_stop(self):
        self.stop()
        self.assertEqual(self.provider.statement(1,2)[0]["provider_id"],"invoice1")
        self.assertEqual(self.provider.invoice_status(invoice_id="invoice1")["status"],"success")
        self.assertEqual(self.calls,[("GET","statement"),("GET","status")])

    def test_recovery_found_settled_is_proposal(self):
        self.unresolved()
        before=self.state()
        self.stop()
        plan=recovery.run(self.control,self.store.db,self.provider,now=self.now)
        self.assertEqual(plan["plan"]["proposals"][0]["classification"],"found_settled")
        self.assertEqual(self.state(),before)
        self.assertEqual(self.calls,[("GET","statement"),("GET","status")])
        with self.assertRaises(kill.KillSwitchActive): self.provider.reconcile_ambiguous_create("tx1")

    def test_recovery_missing_never_retry(self):
        self.unresolved()
        self.rows=[]
        before=self.state()
        self.stop()
        plan=recovery.run(self.control,self.store.db,self.provider,now=self.now)
        self.assertEqual(plan["plan"]["proposals"][0]["classification"],"not_in_statement")
        self.assertFalse(plan["plan"]["proposals"][0]["retry_allowed"])
        self.assertEqual(self.state(),before)
        self.assertEqual(self.calls,[("GET","statement")])

    def test_apply_review_and_clear_no_resume(self):
        self.unresolved()
        before=self.state()
        self.stop()
        plan=recovery.run(self.control,self.store.db,self.provider,now=self.now)
        calls=list(self.calls)
        with self.assertRaises(FileNotFoundError): self.control.clear("owner","review","incident1",plan["sha256"],self.store.db)
        with self.assertRaises(ValueError): recovery.apply_review(self.control,self.store.db,plan["path"],"0"*64,operator="owner",reason="review")
        result=recovery.apply_review(self.control,self.store.db,plan["path"],plan["sha256"],operator="owner",reason="review fixture")
        self.assertEqual(result["disposition"],"review_recorded_only")
        self.assertEqual(self.state(),before)
        self.assertEqual(self.calls,calls)
        cleared=self.control.clear("owner","review complete","incident1",plan["sha256"],self.store.db)
        self.assertFalse(cleared["active"])
        self.assertFalse(cleared["auto_resume"])
        self.assertEqual(self.state(),before)

    def test_stop_before_sealed_dump_restore(self):
        key=self.root/"snapshot.key"
        key.write_bytes(os.urandom(32)); key.chmod(0o600)
        archive=self.root/"snapshot.json"
        self.unresolved()
        def snapshot():
            self.assertTrue(self.control.status()["active"])
            return dump.create_snapshot(archive,key,self.store.db,self.risk)
        self.assertEqual(self.stop(snapshot=snapshot)["snapshot"],"callback_completed")
        self.assertTrue(dump.verify_snapshot(archive,key)["verified"])
        restored=self.root/"isolated-restore"
        self.assertFalse(dump.restore_isolated(archive,key,restored)["activated"])
        with contextlib.closing(sqlite3.connect(restored/"idem.sqlite")) as db:
            self.assertEqual(db.execute("SELECT key,state,receipt FROM mono_operations").fetchall(),self.state())
        bad=self.root/"bad.json"
        obj=json.loads(archive.read_text())
        import base64
        raw=bytearray(base64.b64decode(obj["ciphertext"])); raw[0]^=1
        obj["ciphertext"]=base64.b64encode(raw).decode()
        bad.write_text(json.dumps(obj)); bad.chmod(0o600)
        with self.assertRaises(InvalidTag): dump.verify_snapshot(bad,key)
        other=self.root/"second"; other.mkdir(mode=0o700)
        second=kill.KillSwitch(other)
        def fail(): raise OSError("fixture")
        self.assertEqual(second.engage("owner","fixture","incident2",snapshot=fail)["snapshot"],"failed")
        self.assertTrue(second.status()["active"])

    def test_hub_ack_durable_local_inbox(self):
        eid=self.event()
        inbox=delivery.LocalInbox(self.root/"inbox")
        events=[]
        def sink(e):
            events.append(e)
            return inbox(e)
        self.assertEqual(delivery.deliver_pending(self.risk,sink,pause=lambda _:None),{"delivered":1,"dlq":0})
        self.assertEqual(len(events),1)
        self.assertEqual(inbox(events[0]),{"acked":True,"event_id":eid})
        self.assertEqual(json.loads((inbox.root/(eid+".json")).read_text()),events[0])
        self.assertEqual(self.risk.execute("SELECT delivered FROM risk_events").fetchone(),(1,))

    def test_hub_three_timeouts_dlq(self):
        eid=self.event()
        calls=[]; pauses=[]
        def sink(e):
            calls.append(e["event_id"]); raise TimeoutError()
        self.assertEqual(delivery.deliver_pending(self.risk,sink,pause=pauses.append),{"delivered":0,"dlq":1})
        self.assertEqual(calls,[eid]*3)
        self.assertEqual(pauses,[1,2])
        self.assertEqual(delivery.list_dlq(self.risk)[0]["attempts"],3)
        self.assertEqual(self.risk.execute("SELECT delivered FROM risk_events").fetchone(),(0,))
        self.assertEqual(delivery.deliver_pending(self.risk,sink,pause=pauses.append),{"delivered":0,"dlq":0})
        self.assertEqual(len(calls),3)

    def test_dlq_cli_wrong_ack_visible(self):
        eid=self.event()
        delivery.deliver_pending(self.risk,lambda e:{"acked":True,"event_id":"wrong"},pause=lambda _:None)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            result=cli.main(["dlq-list","--operator","owner","--reason","fixture check"])
        self.assertEqual(result["events"][0]["event_id"],eid)
        self.assertEqual(json.loads(out.getvalue())["events"][0]["attempts"],3)
        self.assertIn("hub.dlq_list",(self.root/"control-audit.jsonl").read_text())

if __name__=="__main__": unittest.main()
