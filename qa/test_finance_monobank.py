import base64
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ledger/base"))
from finance_idempotency import IdempotencyStore, UncertainOperation
from finance_monobank import MonobankProvider, InvoiceReq, ProviderError

class MonoTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store=IdempotencyStore(Path(self.temp.name)/"idem.sqlite")
        self.addCleanup(self.store.close)
        self.env=patch.dict(os.environ,{"FINANCE_UAH_LIVE":"false","FINANCE_BSC_LIVE":"false"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.calls=[]
        self.key=ec.generate_private_key(ec.SECP256R1())
        pub=base64.b64encode(self.key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
        self.p=MonobankProvider(self.store,httpx.MockTransport(self.handle),pub)
        self.addCleanup(self.p.close)
        self.req=InvoiceReq("tx1",10000,"order1","Fixture","https://example.invalid/return","https://example.invalid/hook")
        self.fail=None
        self.duplicate=False

    def handle(self,r):
        self.calls.append(r)
        self.assertEqual(r.headers["X-Token"],"CYBRA_MOCK_ONLY")
        self.assertEqual(r.url.host,"api.monobank.ua")
        if self.fail=="timeout":
            raise httpx.ReadTimeout("mock timeout",request=r)
        if self.fail:
            return httpx.Response(self.fail,json={"secret":"must not leak"})
        path=r.url.path.rsplit("/",1)[-1]
        if path=="create":
            return httpx.Response(200,json={"invoiceId":"invoice1","pageUrl":"https://example.invalid/pay"})
        if path=="status":
            return httpx.Response(200,json={"invoiceId":"invoice1","status":"hold"})
        if path in ("finalize","cancel"):
            self.assertEqual(json.loads(r.content)["invoiceId"],"invoice1")
            return httpx.Response(200,json={})
        if path=="statement":
            row={"invoiceId":"invoice1","amount":100,"profitAmount":100,"ccy":980,"status":"success","date":"2026-12-17T12:00:00Z"}
            rows=[row,dict(row,amount=99)] if self.duplicate else [row]
            return httpx.Response(200,json={"list":rows})
        raise AssertionError("unexpected route")

    def test_create_replay_and_conflict(self):
        a=self.p.create_invoice(self.req)
        self.assertEqual(a,self.p.create_invoice(self.req))
        self.assertEqual(len(self.calls),1)
        self.assertEqual(json.loads(self.calls[0].content)["ccy"],980)
        with self.assertRaises(ValueError):
            self.p.create_invoice(InvoiceReq("tx1",999,"order1","Fixture",self.req.redirect_url,self.req.webhook_url))

    def test_duplicate_invoice_id(self):
        self.p.create_invoice(self.req)
        other=InvoiceReq("tx2",10000,"order2","Fixture",self.req.redirect_url,self.req.webhook_url)
        with self.assertRaises(UncertainOperation):
            self.p.create_invoice(other)
        with self.assertRaises(UncertainOperation):
            self.p.create_invoice(other)
        self.assertEqual(len(self.calls),2)

    def test_pending_reservation_survives_reopen(self):
        import sqlite3
        dbpath=Path(self.temp.name)/"idem.sqlite"
        def interrupted():
            second=IdempotencyStore(dbpath)
            try:
                with self.assertRaises(UncertainOperation):
                    second.get_or_create("other",{"a":1},lambda: (_ for _ in ()).throw(AssertionError("duplicate dispatch")))
            finally:
                second.close()
            raise RuntimeError("interrupted")
        with self.assertRaises(RuntimeError):
            self.store.get_or_create("other",{"a":1},interrupted)
        with self.assertRaises(UncertainOperation):
            self.store.get_or_create("other",{"a":1},lambda: {})

    def test_hold_capture_cancel(self):
        self.assertEqual(self.p.hold(self.req)["status"],"created")
        self.assertEqual(json.loads(self.calls[0].content)["paymentType"],"hold")
        self.assertEqual(self.p.capture("invoice1")["status"],"capture_requested")
        self.assertEqual(self.p.void("invoice1")["status"],"cancel_requested")
        self.assertEqual(len(self.calls),5)

    def test_timeout_no_retry(self):
        self.fail="timeout"
        with self.assertRaises(ProviderError):
            self.p.create_invoice(self.req)
        self.fail=None
        with self.assertRaises(UncertainOperation):
            self.p.create_invoice(self.req)
        self.assertEqual(len(self.calls),1)

    def test_http_error_redacted(self):
        self.fail=403
        with self.assertRaisesRegex(ProviderError,"^provider HTTP 403$"):
            self.p.create_invoice(self.req)
        with self.assertRaises(UncertainOperation):
            self.p.create_invoice(self.req)

    def test_http_500_no_retry(self):
        self.fail=500
        with self.assertRaisesRegex(ProviderError,"^provider HTTP 500$"):
            self.p.create_invoice(self.req)
        self.fail=None
        with self.assertRaises(UncertainOperation):
            self.p.create_invoice(self.req)
        self.assertEqual(len(self.calls),1)

    def test_statement_chunks_and_duplicate(self):
        self.assertEqual(len(self.p.statement(0,32*86400)),1)
        self.assertEqual(len(self.calls),2)
        self.assertEqual(self.calls[0].url.params["to"],str(31*86400))
        self.duplicate=True
        with self.assertRaises(ProviderError):
            self.p.statement(0,1)

    def test_statement_rejects_malformed_rows(self):
        valid={"invoiceId":"invoice1","amount":100,"profitAmount":100,"ccy":980,
               "status":"success","date":"2026-12-17T12:00:00Z"}
        cases=[None, {}, dict(valid,ccy=980.0), dict(valid,date="bad"),
               dict(valid,amount=True), dict(valid,profitAmount=True),
               dict(valid,reference=[])]
        for row in cases:
            with self.subTest(row=row):
                with patch.object(self.p,"_req",return_value={"list":[row]}):
                    with self.assertRaises(ProviderError):
                        self.p.statement(0,1)

    def test_webhook_signature(self):
        body=b'{"invoiceId":"invoice1","status":"success"}'
        sig=base64.b64encode(self.key.sign(body,ec.ECDSA(hashes.SHA256()))).decode()
        self.assertTrue(self.p.verify_webhook(body,sig))
        self.assertFalse(self.p.verify_webhook(body+b" ",sig))
        self.assertFalse(self.p.verify_webhook(body,"!bad!"))

    def test_live_and_transfer_blocked(self):
        with self.assertRaises(ProviderError):
            self.p.create_transfer(self.req)
        with self.assertRaises(ProviderError):
            MonobankProvider(self.store,httpx.HTTPTransport())
        with patch.dict(os.environ,{"FINANCE_UAH_LIVE":"true"}):
            with self.assertRaises(RuntimeError):
                self.p.create_invoice(self.req)
        self.assertEqual(len(self.calls),0)

if __name__=="__main__":
    unittest.main()
