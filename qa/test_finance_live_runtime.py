"""Synthetic keys, private temporary files, fake HTTPS connections only."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ledger/base"))
import finance_live_controller as live
import finance_live_deployment as dep
import finance_runtime as runtime
import finance_monobank_live as bank
import finance_transaction_guard as tx
import finance_kill_switch as kill

class Response:
    status=200
    def __init__(self,data):self.data=data
    def getheader(self,name,default):return "application/json"
    def read(self,n):return live._canonical(self.data)[:n]

class LiveRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"state";self.root.mkdir(mode=0o700)
        self.cfg=Path(self.tmp.name)/"cfg";self.cfg.mkdir(mode=0o700)
        self.d=self.cfg/"deployment";self.d.mkdir(mode=0o700)
        self.now=1800000000;self.requests=[];self.merchant="fixture-merchant";self.response={"invoiceId":"fixture-invoice","pageUrl":"https://pay.mbnk.biz/test"}
        self.fail=False
        self.anchor,self.verifier,self.owner,self.signer=[Ed25519PrivateKey.generate() for i in range(4)]
        for target,value in (("finance_kill_switch.default_root",lambda:self.root),("finance_live_deployment.config_root",lambda:self.cfg),
                ("finance_live_controller.APPROVED_RELEASE",None),("finance_gates.LIVE_ADAPTER_IMPLEMENTED",False),
                ("finance_live_controller.time.time",lambda:self.now),("finance_monobank_live._connection",self.connection)):
            p=patch(target,value);p.start();self.addCleanup(p.stop)
        p=patch.dict(os.environ,{"FINANCE_UAH_LIVE":"false","FINANCE_BSC_LIVE":"false","FINANCE_KILL_SWITCH":"0","FINANCE_ENV":"sandbox"})
        p.start();self.addCleanup(p.stop)
        self.mode("LIVE");self.provision()

    def write(self,p,raw):p.write_bytes(raw);p.chmod(0o600)
    def doc(self,p,obj):self.write(p,live._canonical(obj))
    def digest(self,v):return hashlib.sha256(v).hexdigest()
    def envelope(self,p,key,domain):return live._canonical({"payload":p,"signature":key.sign(domain+b"\0"+live._canonical(p)).hex()})
    def mode(self,m):self.doc(self.cfg/"payments.json",{"schema":1,"mode":m,"provider":dep.PROVIDER})
    def provision(self):
        self.write(self.d/"deployment-root.pub",self.anchor.public_key().public_bytes_raw())
        self.write(self.d/"monobank.token",b"fixture-not-real")
        sha="a"*40
        records={"parliament-receipt.json":{"head":sha,"mode":"review-only","all_judges_approve":True,"executed_proposal":False,"rollback":False,"financial_posting":False,"production_ready":False},
            "neuro-recovery.json":{"head":sha,"status":"verified_sandbox_only","scope":"fixture_only","live_repair":"blocked","regression_tests":4},
            "ci-receipt.json":{"head":sha,"required_checks_enforced":True,"all_required_checks_passed":True,"independent_review_approved":True}}
        for n,obj in records.items():self.doc(self.d/n,obj)
        self.payload=dict(schema=1,rail="UAH",provider=dep.PROVIDER,release_sha=sha,
            merchant_binding_sha256=self.digest(self.merchant.encode()),
            verifier_key=self.verifier.public_key().public_bytes_raw().hex(),owner_key=self.owner.public_key().public_bytes_raw().hex(),
            transaction_key=self.signer.public_key().public_bytes_raw().hex(),reservation_store_id="d"*64,
            operations=["invoice","hold"],source_sha256=dep._source_hashes(),
            artifacts_sha256={n:self.digest((self.d/n).read_bytes()) for n in records},
            token_sha256=self.digest(b"fixture-not-real"),credential_provenance="PRODUCTION_PROVIDER_APPROVED",
            redirect_url="https://example.invalid/return",webhook_url="https://example.invalid/webhook",issued_at=self.now,expires_at=self.now+3600)
        self.sign_deploy()
        self.policy=dep.load_live_policy()
        r=self.root/"live-tx-reservations";r.mkdir(mode=0o700)
        self.doc(r/"identity.json",dict(schema=1,reservation_store_id=self.policy.reservation_store_id,merchant_binding_sha256=self.policy.merchant_binding_sha256))
        live.disable();self.epoch=live._epoch(self.root)
        self.ready()
    def sign_deploy(self):
        self.write(self.d/"release.json",self.envelope(self.payload,self.anchor,b"cybra.finance.deployment.v1"))
    def common(self,ttl):
        return dict(schema=1,rail="UAH",provider=dep.PROVIDER,release_sha=self.policy.release_sha,
            merchant_binding_sha256=self.policy.merchant_binding_sha256,epoch=self.epoch,
            operations=list(self.policy.operations),issued_at=self.now,expires_at=self.now+ttl)
    def ready(self):
        p=dict(self.common(300),checks={k:{"status":"PASS","evidence_sha256":self.digest(k.encode())} for k in live.CHECKS})
        self.write(self.root/"live-readiness.json",self.envelope(p,self.verifier,b"cybra.live.readiness.v1"))
        p=dict(self.common(3600),intent="AUTO_WHEN_ALL_READY")
        self.write(self.root/"live-owner-grant.json",self.envelope(p,self.owner,b"cybra.live.owner.v1"))
        self.assertEqual(runtime.start()["effective_mode"],"LIVE")
    def connection(self):
        t=self
        class Conn:
            def request(self,method,path,body=None,headers=None):
                t.requests.append((method,path,body,headers));self.method=method
                if method=="POST" and t.fail:raise TimeoutError("fixture secret")
            def getresponse(self):return Response({"merchantId":t.merchant} if self.method=="GET" else t.response)
            def close(self):pass
        return Conn()
    def signed(self,operation="invoice",ref="fixture-order"):
        provider=runtime.get_provider();command=provider.prepare_invoice(operation,ref,100,"1"*64)
        c=json.loads(command);p=self.common(120);p.pop("operations")
        p.update({k:v for k,v in c.items() if k!="provider_request_sha256"})
        p.update(reservation_store_id=self.policy.reservation_store_id,idempotency_key=tx.reservation_id(self.policy.merchant_binding_sha256,operation,ref),request_sha256=self.digest(command))
        r={k:p[k] for k in tx.BINDING};r.update(expires_at=self.now+60,intent_sha256=self.digest(live._canonical(p)),decision="ALLOW",
            checks={k:True for k in tx.RISK_CHECKS},risk_evidence_sha256="3"*64)
        return provider,command,self.envelope(p,self.signer,b"cybra.live.transaction.v1"),self.envelope(r,self.verifier,b"cybra.live.risk.v1")
    def blocked(self):
        self.assertFalse(runtime.status()["network_enabled"]);self.assertEqual(self.requests,[])
    def test_default_off_and_init(self):
        (self.cfg/"payments.json").unlink();self.blocked()
        self.assertEqual(dep.init_config()["mode"],"OFF")
    def test_init_never_overwrites(self):self.assertEqual(dep.init_config()["mode"],"LIVE")
    def test_missing_policy_no_fallback(self):
        (self.d/"release.json").unlink();self.blocked()
        with self.assertRaises(RuntimeError):runtime.get_provider()
    def test_wrong_root_signature(self):
        self.write(self.d/"deployment-root.pub",self.owner.public_key().public_bytes_raw());self.blocked()
    def test_source_hash_mismatch(self):
        self.payload["source_sha256"][dep.SOURCE_PATHS[0]]="1"*64;self.sign_deploy();self.blocked()
    def test_parliament_artifact_tampering(self):
        self.doc(self.d/"parliament-receipt.json",{});self.blocked()
    def test_neuro_missing(self):
        (self.d/"neuro-recovery.json").unlink();self.blocked()
    def test_ci_not_enforced(self):
        self.doc(self.d/"ci-receipt.json",dict(head="a"*40,required_checks_enforced=False))
        self.payload["artifacts_sha256"]["ci-receipt.json"]=self.digest((self.d/"ci-receipt.json").read_bytes());self.sign_deploy();self.blocked()
    def test_token_hash_mismatch(self):
        self.write(self.d/"monobank.token",b"wrong-fixture");self.blocked()
    def test_expired_release(self):
        self.payload["expires_at"]=self.now;self.sign_deploy();self.blocked()
    def test_off_revokes_previous_grant(self):
        self.mode("OFF");runtime.start();self.mode("LIVE");self.blocked()
    def test_mock_disposable(self):
        self.mode("MOCK");self.assertEqual(runtime.start()["effective_mode"],"MOCK");p=runtime.get_provider();p.close();self.assertEqual(self.requests,[])
    def test_start_never_posts(self):self.assertTrue(runtime.start()["network_enabled"]);self.assertEqual(self.requests,[])
    def test_missing_readiness(self):
        (self.root/"live-readiness.json").unlink();self.blocked()
    def test_wrong_merchant_no_post(self):
        p,c,a,b=self.signed();self.merchant="wrong"
        with self.assertRaises(bank.LivePaymentError):p.create_invoice(c,a,b)
        self.assertEqual([r[0] for r in self.requests],["GET"])
    def test_invoice_exact_wire(self):
        p,c,a,b=self.signed();r=p.create_invoice(c,a,b)
        self.assertFalse(r["financial_posting"]);self.assertEqual(r["status"],"invoice_created")
        self.assertEqual([(x[0],x[1]) for x in self.requests],[("GET",bank.DETAILS),("POST",bank.CREATE)])
        body=self.requests[1][2];self.assertEqual(json.loads(body)["amount"],100)
        self.assertEqual(json.loads(c)["provider_request_sha256"],self.digest(b"POST\n"+("https://"+bank.HOST+bank.CREATE).encode()+b"\n"+body))
    def test_hold_and_replay(self):
        p,c,a,b=self.signed("hold");p.create_invoice(c,a,b)
        self.assertEqual(json.loads(self.requests[1][2])["paymentType"],"hold")
        with self.assertRaises(bank.LivePaymentError):p.create_invoice(c,a,b)
        self.assertEqual(sum(x[0]=="POST" for x in self.requests),1)
    def test_request_tampering_no_post(self):
        p,c,a,b=self.signed()
        with self.assertRaises(bank.LivePaymentError):p.create_invoice(c+b" ",a,b)
        self.assertEqual(self.requests,[])
    def test_unsigned_no_post(self):
        p,c,a,b=self.signed()
        with self.assertRaises(bank.LivePaymentError):p.create_invoice(c,b"",b)
        self.assertEqual(sum(x[0]=="POST" for x in self.requests),0)
    def test_timeout_consumes_reservation_no_retry(self):
        p,c,a,b=self.signed();self.fail=True
        with self.assertRaisesRegex(bank.LivePaymentError,"uncertain"):p.create_invoice(c,a,b)
        self.fail=False
        with self.assertRaises(bank.LivePaymentError):p.create_invoice(c,a,b)
        self.assertEqual(sum(x[0]=="POST" for x in self.requests),1)
    def test_wrong_page_denied_no_retry(self):
        p,c,a,b=self.signed();self.response["pageUrl"]="https://example.invalid/payment"
        with self.assertRaisesRegex(bank.LivePaymentError,"uncertain"):p.create_invoice(c,a,b)
        self.assertEqual(sum(x[0]=="POST" for x in self.requests),1)
    def test_emergency_denies_dispatch(self):
        p,c,a,b=self.signed()
        with patch.dict(os.environ,{"FINANCE_KILL_SWITCH":"1"}):
            with self.assertRaises(bank.LivePaymentError):p.create_invoice(c,a,b)
        self.assertEqual(self.requests,[])
    def test_invalid_config(self):
        self.mode("AUTO");self.blocked()
    def test_payout_out_of_scope(self):
        p=runtime.get_provider()
        with self.assertRaises(bank.LivePaymentError):p.prepare_invoice("payout","order",100,"1"*64)
        self.assertEqual(self.requests,[])
