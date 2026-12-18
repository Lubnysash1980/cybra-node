"""Synthetic signed policy tests; never an actual payment or production approval."""
import contextlib
import hashlib
import io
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
import finance_live_controller as c
import finance_provider
import finance_recovery

class LiveControllerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.now=1800000000
        self.verifier=Ed25519PrivateKey.generate()
        self.owner=Ed25519PrivateKey.generate()
        self.transaction_authorizer=Ed25519PrivateKey.generate()
        self.policy=c.ReleasePolicy("a"*40,"b"*64,self.verifier.public_key().public_bytes_raw(),
                                    self.owner.public_key().public_bytes_raw(),("invoice","hold"),
                                    self.transaction_authorizer.public_key().public_bytes_raw(),"d"*64)
        for target,value in [
            ("finance_kill_switch.default_root",lambda:self.root),
            ("finance_live_controller.APPROVED_RELEASE",self.policy),
            ("finance_gates.LIVE_ADAPTER_IMPLEMENTED",True),
            ("finance_live_controller.time.time",lambda:self.now),
        ]:
            p=patch(target,value); p.start(); self.addCleanup(p.stop)
        env=patch.dict(os.environ,{"FINANCE_UAH_LIVE":"false","FINANCE_BSC_LIVE":"false","FINANCE_KILL_SWITCH":"0"})
        env.start(); self.addCleanup(env.stop)
        directory=self.root/"live-tx-reservations"
        directory.mkdir(mode=0o700)
        kill.atomic_private_json(directory/"identity.json",{
            "schema":1,"reservation_store_id":self.policy.reservation_store_id,
            "merchant_binding_sha256":self.policy.merchant_binding_sha256})
        c.disable()
        self.epoch=c._epoch(self.root)

    def common(self,ttl):
        return dict(schema=1,rail="UAH",provider="monobank-acquiring",release_sha=self.policy.release_sha,
                    merchant_binding_sha256=self.policy.merchant_binding_sha256,epoch=self.epoch,
                    operations=list(self.policy.operations),issued_at=self.now,expires_at=self.now+ttl)

    def write(self,name,p,key,domain):
        sig=key.sign(domain+b"\0"+c._canonical(p)).hex()
        kill.atomic_private_json(self.root/name,dict(payload=p,signature=sig))

    def evidence(self,blocked=(),**changes):
        p=self.common(300)
        p["checks"]={k:{"status":"BLOCKED" if k in blocked else "PASS",
                        "evidence_sha256":hashlib.sha256(k.encode()).hexdigest()} for k in c.CHECKS}
        p.update(changes)
        self.write("live-readiness.json",p,self.verifier,b"cybra.live.readiness.v1")
        return p

    def grant(self,**changes):
        p=dict(self.common(3600),intent="AUTO_WHEN_ALL_READY")
        p.update(changes)
        self.write("live-owner-grant.json",p,self.owner,b"cybra.live.owner.v1")
        return p

    def arm(self):
        self.grant()
        return c.arm_auto()

    def full(self):
        self.evidence()
        return self.arm()

    def denied(self):
        self.assertFalse(c.status()["live_allowed"])
        with self.assertRaises(RuntimeError): gates.assert_live_allowed("invoice")

    def test_real_release_has_no_policy_or_adapter(self):
        with patch.object(c,"APPROVED_RELEASE",None),patch.object(gates,"LIVE_ADAPTER_IMPLEMENTED",False):
            self.denied()
            self.assertEqual(c.status()["mode"],"OFF")
            with self.assertRaises(RuntimeError): c.arm_auto()

    def test_adapter_without_policy_denied(self):
        self.full()
        with patch.object(c,"APPROVED_RELEASE",None): self.denied()

    def test_policy_without_adapter_denied(self):
        self.full()
        with patch.object(gates,"LIVE_ADAPTER_IMPLEMENTED",False): self.denied()

    def test_100_percent_without_owner_switch_stays_off(self):
        self.evidence()
        self.assertEqual(c.status()["percent"],100)
        self.assertTrue(c.status()["ready"])
        self.denied()

    def test_signed_grant_not_armed_stays_off(self):
        self.evidence(); self.grant()
        self.denied()

    def test_auto_waits_then_all_ready_allows_fixture(self):
        self.evidence(blocked=("G3",))
        self.assertEqual(self.arm()["mode"],"AUTO")
        self.assertEqual(c.status()["percent"],91)
        self.denied()
        self.evidence()
        s=gates.assert_live_allowed("invoice")
        self.assertTrue(s["live_allowed"])
        self.assertEqual(s["mode"],"LIVE")
        self.assertFalse(s["financial_posting"])

    def test_each_gate_is_mandatory(self):
        self.grant(); c.arm_auto()
        for check in c.CHECKS:
            with self.subTest(check=check):
                self.evidence(blocked=(check,)); self.denied()

    def test_health_drop_revokes_current_permission(self):
        self.full()
        self.evidence(blocked=("runtime_health",))
        self.denied()

    def test_expired_evidence_denies(self):
        self.full(); self.now+=300
        self.denied()

    def test_expired_owner_grant_denies_even_fresh_evidence(self):
        self.full(); self.now+=3600; self.evidence()
        self.denied()

    def test_future_and_overlong_evidence_denied(self):
        self.full()
        for kw in (dict(issued_at=self.now+1),dict(expires_at=self.now+301)):
            self.evidence(**kw); self.denied()

    def test_overlong_grant_denied(self):
        self.evidence(); self.grant(expires_at=self.now+3601)
        with self.assertRaises(ValueError): c.arm_auto()
        self.denied()

    def test_signature_tampering_denied(self):
        self.full()
        p=self.root/"live-readiness.json"
        data=json.loads(p.read_text()); data["payload"]["checks"]["G3"]["evidence_sha256"]="c"*64
        kill.atomic_private_json(p,data)
        self.denied()

    def test_wrong_signer_denied(self):
        self.full()
        p=self.evidence()
        self.write("live-readiness.json",p,self.owner,b"cybra.live.readiness.v1")
        self.denied()

    def test_wrong_signature_domain_denied(self):
        self.full()
        p=self.evidence()
        self.write("live-readiness.json",p,self.verifier,b"cybra.live.owner.v1")
        self.denied()

    def test_equal_owner_and_verifier_keys_not_trusted(self):
        self.full()
        with patch.object(c,"APPROVED_RELEASE",c.ReleasePolicy(self.policy.release_sha,
             self.policy.merchant_binding_sha256,self.policy.owner_key,self.policy.owner_key,self.policy.operations,
             self.policy.transaction_key,self.policy.reservation_store_id)):
            self.denied()

    def test_exact_release_merchant_rail_and_operations_bound(self):
        self.full()
        for kw in (dict(release_sha="c"*40),dict(merchant_binding_sha256="c"*64),
                   dict(rail="BSC"),dict(provider="other"),dict(operations=["invoice"]),
                   dict(epoch="c"*64),dict(schema=True)):
            self.evidence(**kw); self.denied()

    def test_missing_or_extra_check_denied(self):
        self.full()
        p=self.evidence(); p["checks"].pop("G8")
        self.write("live-readiness.json",p,self.verifier,b"cybra.live.readiness.v1")
        self.denied()
        p=self.evidence(); p["checks"]["fake"]=p["checks"]["G8"]
        self.write("live-readiness.json",p,self.verifier,b"cybra.live.readiness.v1")
        self.denied()

    def test_fixture_annotation_not_production_status(self):
        self.full()
        p=self.evidence(); p["checks"]["G4"]["status"]="MOCK_PASS"
        self.write("live-readiness.json",p,self.verifier,b"cybra.live.readiness.v1")
        self.denied()

    def test_empty_evidence_hash_denied(self):
        self.full()
        p=self.evidence(); p["checks"]["G1"]["evidence_sha256"]="0"*64
        self.write("live-readiness.json",p,self.verifier,b"cybra.live.readiness.v1")
        self.denied()

    def test_duplicate_json_rejected(self):
        self.full(); path=self.root/"live-readiness.json"
        path.write_text(path.read_text().replace('"schema":1','"schema":1,"schema":1'))
        self.denied()

    def test_bad_file_mode_denied(self):
        self.full()
        (self.root/"live-owner-grant.json").chmod(0o644)
        self.denied()

    def test_symlink_evidence_denied(self):
        self.full(); path=self.root/"live-readiness.json"
        path.rename(self.root/"other")
        path.symlink_to(self.root/"other")
        self.denied()

    def test_missing_evidence_disallows(self):
        self.full()
        (self.root/"live-readiness.json").unlink()
        self.denied()

    def test_disabling_revokes_signed_grant_and_old_arm(self):
        self.full()
        c.disable()
        self.assertNotEqual(c._epoch(self.root),self.epoch)
        self.denied()
        with self.assertRaises(ValueError): c.arm_auto()

    def test_g8_engage_revokes_grant_and_clear_cannot_resume(self):
        self.full()
        control=kill.KillSwitch()
        control.engage("owner","fixture stop","incident")
        mid=c._epoch(self.root)
        self.assertNotEqual(mid,self.epoch); self.denied()
        # Existing G8 recovery flow remains sandbox-only.
        from finance_idempotency import IdempotencyStore
        with patch.object(gates,"LIVE_ADAPTER_IMPLEMENTED",False):
            store=IdempotencyStore(self.root/"idem-sandbox.sqlite")
            try:
                plan=finance_recovery.run(control,store.db,now=self.now)
                finance_recovery.apply_review(control,store.db,plan["path"],plan["sha256"],operator="owner",reason="review")
                cleared=control.clear("owner","approved review","incident",plan["sha256"],store.db)
                self.assertFalse(cleared["auto_resume"])
            finally: store.close()
        self.assertNotEqual(c._epoch(self.root),mid)
        self.denied()

    def test_env_stop_and_malformed_marker_deny(self):
        self.full()
        with patch.dict(os.environ,{"FINANCE_KILL_SWITCH":"1"}): self.denied()
        marker=self.root/"KILL_SWITCH"
        marker.write_text("{"); marker.chmod(0o600)
        self.denied()

    def test_raw_flags_never_authorize_and_bsc_denied(self):
        self.full()
        for name in ("FINANCE_UAH_LIVE","FINANCE_BSC_LIVE"):
            with patch.dict(os.environ,{name:"true"}): self.denied()

    def test_operation_scope_never_includes_payout_or_bsc(self):
        self.full()
        for operation in (None,"transfer","payout","bsc","refund","unknown"):
            with self.assertRaises(RuntimeError): gates.assert_live_allowed(operation)

    def test_mock_provider_never_falls_back_in_live_policy(self):
        self.full()
        with self.assertRaises(RuntimeError): finance_provider.get_provider()

    def test_replaced_owner_grant_requires_rearm(self):
        self.full()
        self.now+=1; self.grant()
        self.denied()
        self.assertTrue(c.arm_auto()["live_allowed"])

    def test_allow_requires_durable_audit(self):
        self.full()
        with patch.object(kill.KillSwitch,"audit",side_effect=OSError("fixture disk error")):
            with self.assertRaises(OSError): gates.assert_live_allowed("invoice")

    def test_successful_decision_audited_without_financial_posting(self):
        self.full()
        s=gates.assert_live_allowed("invoice")
        self.assertFalse(s["financial_posting"])
        a=[json.loads(line) for line in (self.root/"control-audit.jsonl").read_text().splitlines()]
        self.assertEqual(a[-1]["op"],"live_controller.authorization_check")
        self.assertEqual(a[-1]["decision"],"allow")

    def test_cli_status_and_off(self):
        self.full()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(c.main(["status"]),0)
            self.assertEqual(c.main(["disable"]),0)
        a,b=map(json.loads,out.getvalue().splitlines())
        self.assertTrue(a["live_allowed"]); self.assertFalse(b["live_allowed"])

if __name__=="__main__": unittest.main()
