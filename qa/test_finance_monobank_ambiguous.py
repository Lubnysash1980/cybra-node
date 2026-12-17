"""Mock-only ambiguous create tests: no money, no provider credential."""
import os
import sys
import time
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ledger/base"))
from finance_idempotency import IdempotencyStore, UncertainOperation
from finance_monobank import MonobankProvider, InvoiceReq, ProviderError

class AmbiguousTests(unittest.TestCase):
    def setUp(self):
        env=patch.dict(os.environ,{"FINANCE_UAH_LIVE":"false","FINANCE_BSC_LIVE":"false"})
        env.start()
        self.addCleanup(env.stop)
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dbpath=Path(tmp.name)/"idem.sqlite"
        self.store=IdempotencyStore(self.dbpath)
        self.addCleanup(self.store.close)
        self.calls=[]
        self.now=int(time.time())+120
        self.date=datetime.fromtimestamp(self.now,timezone.utc).isoformat()
        self.row={"invoiceId":"invoice1","amount":10000,"profitAmount":10000,"ccy":980,
                  "status":"success","reference":"order1","date":self.date}
        self.rows=[self.row]
        self.detail={"invoiceId":"invoice1","amount":10000,"ccy":980,"status":"success",
                     "reference":"order1","createdDate":self.date}
        self.provider=MonobankProvider(self.store,httpx.MockTransport(self.handle))
        self.addCleanup(self.provider.close)
        self.req=InvoiceReq("tx1",10000,"order1","Fixture","https://example.invalid/return","https://example.invalid/hook")

    def handle(self,request):
        route=request.url.path.rsplit("/",1)[-1]
        self.calls.append((request.method,route))
        if route=="create":
            raise httpx.ReadTimeout("response lost",request=request)
        if route=="statement":
            return httpx.Response(200,json={"list":self.rows})
        if route=="status":
            return httpx.Response(200,json=self.detail)
        raise AssertionError("unexpected dispatch")

    def lose_response(self):
        with self.assertRaises(ProviderError):
            self.provider.create_invoice(self.req)

    def assert_no_second_create(self):
        with self.assertRaises(UncertainOperation):
            self.provider.create_invoice(self.req)
        self.assertEqual(self.calls.count(("POST","create")),1)

    def test_match_recovered_cached(self):
        self.lose_response()
        result=self.provider.reconcile_ambiguous_create("tx1",now=self.now)
        self.assertTrue(result["recovered"])
        self.assertFalse(result["financial_posting"])
        self.assertEqual(result["provider_id"],"invoice1")
        self.assertEqual(self.provider.create_invoice(self.req),result)
        self.assertEqual(self.calls,[("POST","create"),("GET","statement"),("GET","status")])

    def test_absence_remains_ambiguous(self):
        self.lose_response()
        self.rows=[]
        with self.assertRaises(UncertainOperation):
            self.provider.reconcile_ambiguous_create("tx1",now=self.now)
        self.assert_no_second_create()
        other=InvoiceReq("tx2",10000,"order1","Fixture",self.req.redirect_url,self.req.webhook_url)
        with self.assertRaises(ValueError):
            self.provider.create_invoice(other)
        self.assertEqual(self.calls,[("POST","create"),("GET","statement")])

    def test_duplicate_reference_remains_ambiguous(self):
        self.lose_response()
        self.rows.append(dict(self.row,invoiceId="invoice2"))
        with self.assertRaises(UncertainOperation):
            self.provider.reconcile_ambiguous_create("tx1",now=self.now)
        self.assert_no_second_create()
        self.assertNotIn(("GET","status"),self.calls)

    def test_wrong_amount(self):
        self.lose_response()
        self.rows=[dict(self.row,amount=999)]
        with self.assertRaises(UncertainOperation):
            self.provider.reconcile_ambiguous_create("tx1",now=self.now)
        self.assert_no_second_create()

    def test_wrong_status_reference(self):
        self.lose_response()
        self.detail["reference"]="different"
        with self.assertRaises(UncertainOperation):
            self.provider.reconcile_ambiguous_create("tx1",now=self.now)
        self.assert_no_second_create()

    def test_wrong_creation_time(self):
        self.lose_response()
        self.detail["createdDate"]="2000-01-01T00:00:00Z"
        with self.assertRaises(UncertainOperation):
            self.provider.reconcile_ambiguous_create("tx1",now=self.now)
        self.assert_no_second_create()

    def test_pending_in_flight_no_statement(self):
        payload={"merchantPaymInfo":{"reference":"order1"},"amount":10000,"ccy":980}
        def in_flight():
            with self.assertRaises(UncertainOperation):
                self.provider.reconcile_ambiguous_create("tx1",now=self.now)
            raise RuntimeError("interrupted")
        with self.assertRaises(RuntimeError):
            self.store.get_or_create("create:tx1",payload,in_flight)
        self.assertEqual(self.calls,[])

    def test_ambiguous_persists_after_reopen(self):
        self.lose_response()
        other=IdempotencyStore(self.dbpath)
        self.addCleanup(other.close)
        p=MonobankProvider(other,httpx.MockTransport(self.handle))
        self.addCleanup(p.close)
        with self.assertRaises(UncertainOperation):
            p.create_invoice(self.req)
        self.assertEqual(self.calls,[("POST","create")])
        result=p.reconcile_ambiguous_create("tx1",now=self.now)
        self.assertEqual(result["provider_id"],"invoice1")

if __name__=="__main__":
    unittest.main()
