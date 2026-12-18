"""Mandatory per-intent protection: generated keys, fixture state, no bank I/O."""
import concurrent.futures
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
import finance_gates as gates
import finance_kill_switch as kill
import finance_live_controller as live
import finance_transaction_guard as tx

class TransactionGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.now=1800000000
        self.verifier=Ed25519PrivateKey.generate()
        self.owner=Ed25519PrivateKey.generate()
        self.authorizer=Ed25519PrivateKey.generate()
        self.policy=live.ReleasePolicy("a"*40,"b"*64,self.verifier.public_key().public_bytes_raw(),
            self.owner.public_key().public_bytes_raw(),("invoice","hold","capture","void"),
            self.authorizer.public_key().public_bytes_raw(),"d"*64)
        for target,value in [("finance_kill_switch.default_root",lambda:self.root),
            ("finance_live_controller.APPROVED_RELEASE",self.policy),
            ("finance_gates.LIVE_ADAPTER_IMPLEMENTED",True),
            ("finance_live_controller.time.time",lambda:self.now)]:
            p=patch(target,value);p.start();self.addCleanup(p.stop)
        p=patch.dict(os.environ,{"FINANCE_UAH_LIVE":"false","FINANCE_BSC_LIVE":"false","FINANCE_KILL_SWITCH":"0"})
        p.start();self.addCleanup(p.stop)
        self.directory=self.root/"live-tx-reservations"
        self.directory.mkdir(mode=0o700)
        kill.atomic_private_json(self.directory/"identity.json",{
            "schema":1,"reservation_store_id":self.policy.reservation_store_id,
            "merchant_binding_sha256":self.policy.merchant_binding_sha256})
        live.disable()
        self.epoch=live._epoch(self.root)
        self.ready()
        self.request=self.command()

    def command(self,operation="invoice",reference="fixture-order",**changes):
        value=dict(operation=operation,reference=reference,amount_minor=100,currency="UAH",
                   payer_sha256="1"*64,beneficiary_sha256="2"*64,provider_request_sha256="4"*64)
        value.update(changes)
        return live._canonical(value)

    def envelope(self,p,key,domain):
        return live._canonical({"payload":p,"signature":key.sign(domain+b"\0"+live._canonical(p)).hex()})

    def common(self,ttl):
        return dict(schema=1,rail="UAH",provider="monobank-acquiring",release_sha=self.policy.release_sha,
            merchant_binding_sha256=self.policy.merchant_binding_sha256,epoch=self.epoch,
            operations=list(self.policy.operations),issued_at=self.now,expires_at=self.now+ttl)

    def ready(self):
        p=dict(self.common(300),checks={k:{"status":"PASS","evidence_sha256":hashlib.sha256(k.encode()).hexdigest()} for k in live.CHECKS})
        kill.atomic_private_json(self.root/"live-readiness.json",json.loads(self.envelope(p,self.verifier,b"cybra.live.readiness.v1")))
        p=dict(self.common(3600),intent="AUTO_WHEN_ALL_READY")
        kill.atomic_private_json(self.root/"live-owner-grant.json",json.loads(self.envelope(p,self.owner,b"cybra.live.owner.v1")))
        live.arm_auto()

    def intent(self,operation="invoice",reference="fixture-order",**changes):
        p=self.common(tx.INTENT_TTL);p.pop("operations")
        p.update(reservation_store_id=self.policy.reservation_store_id,operation=operation,reference=reference,
                 idempotency_key=tx.reservation_id(self.policy.merchant_binding_sha256,operation,reference),
                 amount_minor=100,currency="UAH",payer_sha256="1"*64,beneficiary_sha256="2"*64,
                 request_sha256=hashlib.sha256(self.request).hexdigest())
        p.update(changes)
        return p

    def pair(self,p=None,risk_changes=None,key=None,risk_key=None):
        p=self.intent() if p is None else p
        r={k:p[k] for k in tx.BINDING}
        r.update(issued_at=self.now,expires_at=self.now+tx.RISK_TTL,intent_sha256=hashlib.sha256(live._canonical(p)).hexdigest(),
                 decision="ALLOW",checks={k:True for k in tx.RISK_CHECKS},risk_evidence_sha256="3"*64)
        if risk_changes:r.update(risk_changes)
        return (self.envelope(p,key or self.authorizer,b"cybra.live.transaction.v1"),
                self.envelope(r,risk_key or self.verifier,b"cybra.live.risk.v1"))

    def call(self,pair=None,operation="invoice",request=None):
        a,b=self.pair() if pair is None else pair
        return gates.authorize_live_transaction(operation,self.request if request is None else request,a,b)

    def denied(self,pair=None,operation="invoice",request=None):
        with self.assertRaisesRegex(tx.TransactionDenied,"mandatory protection"):
            self.call(pair,operation,request)

    def markers(self):
        return list(self.directory.glob("*.json")) if not self.directory.is_dir() else [p for p in self.directory.glob("*.json") if p.name!="identity.json"]

    def test_live_readiness_alone_never_authorizes_transaction(self):
        s=gates.assert_live_allowed("invoice")
        self.assertTrue(s["live_allowed"])
        self.assertFalse(s["transaction_authorized"])
        self.assertEqual(s["transaction_protection"],"REQUIRED")
        self.denied((b"",b""))

    def test_current_unprovisioned_release_denies(self):
        with patch.object(live,"APPROVED_RELEASE",None),patch.object(gates,"LIVE_ADAPTER_IMPLEMENTED",False):
            self.denied()
        self.assertEqual(self.markers(),[])

    def test_valid_fixture_permit_reserves_and_audits_no_posting(self):
        r=self.call()
        self.assertTrue(r["transaction_authorized"])
        self.assertFalse(r["financial_posting"]);self.assertFalse(r["retry_allowed"])
        self.assertEqual(len(self.markers()),1)
        self.assertEqual(json.loads(self.markers()[0].read_text())["state"],"RESERVED_NO_AUTOMATIC_RETRY")
        self.assertIn("live_transaction.reserved",(self.root/"control-audit.jsonl").read_text())

    def test_tampered_request_denied_before_reservation(self):
        self.denied(request=b'{"amount":101}')
        self.assertEqual(self.markers(),[])

    def test_signed_command_semantics_must_match_approved_amount_and_recipient(self):
        for changes in ({"amount_minor":101},{"beneficiary_sha256":"5"*64},{"currency":"USD"},{"amount_minor":True}):
            command=self.command(**changes)
            pair=self.pair(self.intent(request_sha256=hashlib.sha256(command).hexdigest()))
            self.denied(pair,request=command)
        self.assertEqual(self.markers(),[])

    def test_noncanonical_or_extra_command_field_denied(self):
        for command in (self.request+b" ",self.command(extra=True)):
            pair=self.pair(self.intent(request_sha256=hashlib.sha256(command).hexdigest()))
            self.denied(pair,request=command)

    def test_wrong_operation_denied(self):
        self.denied(operation="hold")
        self.denied(operation="payout")
        self.assertEqual(self.markers(),[])

    def test_wrong_signer_and_risk_signer(self):
        self.denied(self.pair(key=self.owner))
        self.denied(self.pair(risk_key=self.authorizer))
        self.assertEqual(self.markers(),[])

    def test_duplicate_trust_key_denied(self):
        with patch.object(live,"APPROVED_RELEASE",live.ReleasePolicy(self.policy.release_sha,
             self.policy.merchant_binding_sha256,self.policy.verifier_key,self.policy.owner_key,self.policy.operations,
             self.policy.owner_key,self.policy.reservation_store_id)):
            self.denied()

    def test_risk_deny_and_manual_review_blocked(self):
        for decision in ("DENY","REVIEW","MOCK_PASS"):
            self.denied(self.pair(risk_changes={"decision":decision}))
        self.assertEqual(self.markers(),[])

    def test_each_risk_condition_mandatory(self):
        for name in tx.RISK_CHECKS:
            with self.subTest(name=name):
                checks={k:True for k in tx.RISK_CHECKS};checks[name]=False
                self.denied(self.pair(risk_changes={"checks":checks}))
        self.assertEqual(self.markers(),[])

    def test_missing_limit_check_and_boolean_strict(self):
        checks={k:True for k in tx.RISK_CHECKS};checks.pop("limits_reserved")
        self.denied(self.pair(risk_changes={"checks":checks}))
        checks={k:True for k in tx.RISK_CHECKS};checks["limits_reserved"]=1
        self.denied(self.pair(risk_changes={"checks":checks}))

    def test_risk_bound_to_exact_intent_not_other_payment(self):
        a,b=self.pair()
        self.denied((self.pair(self.intent(amount_minor=101))[0],b))
        self.assertEqual(self.markers(),[])

    def test_wrong_merchant_release_epoch_rail_store_and_currency(self):
        for name,value in (("merchant_binding_sha256","c"*64),("release_sha","c"*40),
                           ("epoch","c"*64),("rail","BSC"),("currency","USD"),
                           ("reservation_store_id","c"*64)):
            with self.subTest(name=name): self.denied(self.pair(self.intent(**{name:value})))

    def test_amount_invalid_types_and_bounds(self):
        for amount in (True,0,-1,10**15+1,"100"):
            self.denied(self.pair(self.intent(amount_minor=amount)))

    def test_unbound_payer_beneficiary_rejected(self):
        for name in ("payer_sha256","beneficiary_sha256"):
            self.denied(self.pair(self.intent(**{name:"0"*64})))

    def test_risk_empty_evidence_digest_rejected(self):
        self.denied(self.pair(risk_changes={"risk_evidence_sha256":"0"*64}))

    def test_expired_risk_and_intent(self):
        pair=self.pair();self.now+=60;self.denied(pair)
        self.now-=60;pair=self.pair();self.now+=120;self.denied(pair)

    def test_future_and_overlong_intent_and_risk(self):
        self.denied(self.pair(self.intent(issued_at=self.now+1)))
        self.denied(self.pair(self.intent(expires_at=self.now+121)))
        self.denied(self.pair(risk_changes={"expires_at":self.now+61}))
        self.denied(self.pair(risk_changes={"issued_at":self.now-1}))

    def test_one_time_reservation_replay_does_not_retry(self):
        pair=self.pair();self.call(pair);self.denied(pair);self.assertEqual(len(self.markers()),1)

    def test_new_idempotency_key_cannot_bypass_same_reference(self):
        self.call()
        self.denied(self.pair(self.intent(idempotency_key="e"*64)))
        self.assertEqual(len(self.markers()),1)

    def test_invoice_and_hold_share_create_identity(self):
        self.call()
        hold=self.command(operation="hold")
        self.denied(self.pair(self.intent(operation="hold",request_sha256=hashlib.sha256(hold).hexdigest())),
                    operation="hold",request=hold)
        self.assertEqual(len(self.markers()),1)

    def test_rearm_epoch_does_not_reset_prior_reservation(self):
        self.call()
        live.disable();self.epoch=live._epoch(self.root);self.ready()
        self.denied()
        self.assertEqual(len(self.markers()),1)

    def test_missing_or_wrong_store_identity_fails_closed(self):
        p=self.directory/"identity.json";p.unlink()
        self.assertFalse(live.status()["live_allowed"]);self.denied()
        kill.atomic_private_json(p,{"schema":1,"reservation_store_id":"f"*64,"merchant_binding_sha256":self.policy.merchant_binding_sha256})
        self.denied()

    def test_insecure_store_identity_permissions_denied(self):
        (self.directory/"identity.json").chmod(0o644)
        self.denied()

    def test_partial_reservation_never_retried(self):
        key=self.intent()["idempotency_key"];p=self.directory/(key+".json")
        p.touch(mode=0o600);self.denied();self.assertEqual(p.read_bytes(),b"")

    def test_audit_failure_consumes_reservation_but_denies(self):
        with patch.object(kill.KillSwitch,"audit",side_effect=OSError("fixture disk failure")):
            self.denied()
        self.assertEqual(len(self.markers()),1)
        self.denied()

    def test_explicit_emergency_and_raw_flags_deny(self):
        with patch.dict(os.environ,{"FINANCE_UAH_LIVE":"true"}):self.denied()
        with patch.dict(os.environ,{"FINANCE_KILL_SWITCH":"1"}):self.denied()
        kill.KillSwitch().engage("owner","fixture stop","incident")
        self.denied();self.assertEqual(self.markers(),[])

    def test_duplicate_json_rejected_even_same_fields(self):
        a,b=self.pair();a=a.replace(b'"schema":1',b'"schema":1,"schema":1')
        self.denied((a,b))

    def test_parallel_attempt_exactly_one_reservation(self):
        pair=self.pair()
        def run():
            try: return self.call(pair)["transaction_authorized"]
            except tx.TransactionDenied:return False
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(lambda _:run(),range(4)))
        self.assertEqual(results.count(True),1);self.assertEqual(len(self.markers()),1)

    def test_post_reservation_expiry_no_permission_and_no_retry(self):
        pair=self.pair();original=kill.KillSwitch.audit
        def audit(control,op,**kwargs):
            original(control,op,**kwargs)
            if op=="live_transaction.reserved":self.now+=60
        with patch.object(kill.KillSwitch,"audit",audit):self.denied(pair)
        self.assertEqual(len(self.markers()),1)
        self.denied(pair)

if __name__=="__main__": unittest.main()
