"""Fail-closed offline Ed25519 trust policy evolution and rollback protections.

All files and real Ed25519 public keys are created in temporary directories.
No production authority or customer order data is used in CI.
"""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

from qa.ledger_trust_policy_transition import (
    validate_transition, stage_transition, audit_transition,
)

ROOT=Path(__file__).resolve().parents[1]


class LedgerTrustPolicyTransitionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.before=self.root/"before"
        self.after=self.root/"after"
        self.before.mkdir()
        self.after.mkdir()
        self.old_key=Ed25519PrivateKey.generate().public_key()
        self.new_key=Ed25519PrivateKey.generate().public_key()
        self.entry=self.new_entry("old-key",self.old_key)
        self.old={"format":1,"purpose":"CYBRA_LEDGER_SOURCE_TRUST_V1",
                  "minimumIssuedAt":100,"keys":[copy.deepcopy(self.entry)]}
        self.new=copy.deepcopy(self.old)
        self.old_file=self.before/"policy.json"
        self.new_file=self.after/"policy.json"
        self.write_policies()

    def new_entry(self,key_id,key,status="active",not_before=100,not_after=None):
        der=key.public_bytes(serialization.Encoding.DER,
                             serialization.PublicFormat.SubjectPublicKeyInfo)
        return {"keyId":key_id,
                "publicPemFile":f"{key_id}.pem",
                "spkiSha256":hashlib.sha256(der).hexdigest(),
                "status":status,"notBefore":not_before,"notAfter":not_after}

    def write_policies(self):
        for folder,policy,key_map in (
            (self.before,self.old,{"old-key":self.old_key}),
            (self.after,self.new,{"old-key":self.old_key,"new-key":self.new_key})
        ):
            for item in policy["keys"]:
                pub=key_map.get(item["keyId"])
                if pub is None:
                    continue
                file=folder/item["publicPemFile"]
                file.write_bytes(pub.public_bytes(
                    serialization.Encoding.PEM,
                    serialization.PublicFormat.SubjectPublicKeyInfo))
            (folder/"policy.json").write_text(json.dumps(policy),encoding="utf-8")
        self.old_sha=hashlib.sha256(self.old_file.read_bytes()).hexdigest()
        self.new_sha=hashlib.sha256(self.new_file.read_bytes()).hexdigest()

    def args(self):
        return self.old_file,self.old_sha,self.new_file,self.new_sha

    def verify(self):
        return validate_transition(*self.args())

    def test_valid_rotation_retires_old_key_and_adds_new_key(self):
        self.new["minimumIssuedAt"]=150
        self.new["keys"][0]["status"]="retired"
        self.new["keys"][0]["notAfter"]=200
        self.new["keys"].append(self.new_entry(
            "new-key",self.new_key,not_before=200))
        self.write_policies()
        result=self.verify()
        self.assertEqual(result["added_key_ids"],["new-key"])
        self.assertEqual(result["retired_key_ids"],["old-key"])
        self.assertEqual(result["minimum_issued_at_after"],150)
        self.assertEqual(result["previous_policy_sha256"],self.old_sha)
        self.assertEqual(result["next_policy_sha256"],self.new_sha)

    def test_revocation_keeps_tombstone_even_without_old_public_pem(self):
        self.new["keys"][0]["status"]="revoked"
        self.write_policies()
        (self.after/"old-key.pem").unlink()
        self.assertEqual(self.verify()["revoked_key_ids"],["old-key"])

    def test_revoked_key_cannot_be_resurrected(self):
        self.old["keys"][0]["status"]="revoked"
        self.new["keys"][0]["status"]="active"
        self.write_policies()
        with self.assertRaisesRegex(ValueError,"revived"):
            self.verify()

    def test_retired_key_cannot_be_reactivated(self):
        self.old["keys"][0].update(status="retired",notAfter=150)
        self.new["keys"][0].update(status="active",notAfter=150)
        self.write_policies()
        with self.assertRaisesRegex(ValueError,"revived"):
            self.verify()

    def test_revoked_key_id_cannot_be_removed(self):
        self.old["keys"][0]["status"]="revoked"
        self.new["keys"]=[]
        self.new["keys"].append(self.new_entry("new-key",self.new_key))
        self.write_policies()
        with self.assertRaisesRegex(ValueError,"tombstone removed"):
            self.verify()

    def test_original_key_id_cannot_be_reused_for_different_spki(self):
        self.new["keys"][0]["spkiSha256"]=self.new_entry(
            "old-key",self.new_key)["spkiSha256"]
        self.write_policies()
        with self.assertRaisesRegex(ValueError,"public key changed"):
            self.verify()

    def test_new_key_cannot_start_retired(self):
        self.new["keys"].append(self.new_entry("new-key",self.new_key,
                                             status="retired",not_after=250))
        self.write_policies()
        with self.assertRaisesRegex(ValueError,"start active"):
            self.verify()

    def test_new_key_cannot_predate_old_replay_floor(self):
        self.new["keys"].append(self.new_entry("new-key",self.new_key,not_before=99))
        self.write_policies()
        with self.assertRaisesRegex(ValueError,"replay floor"):
            self.verify()

    def test_global_replay_cutoff_cannot_move_backward(self):
        self.old["minimumIssuedAt"]=120
        self.new["minimumIssuedAt"]=100
        self.write_policies()
        with self.assertRaisesRegex(ValueError,"cannot decrease"):
            self.verify()

    def test_key_start_date_cannot_move_backward(self):
        self.new["keys"][0]["notBefore"]=99
        self.write_policies()
        with self.assertRaisesRegex(ValueError,"moved backward"):
            self.verify()

    def test_existing_key_expiration_cannot_extend(self):
        self.old["keys"][0].update(status="retired",notAfter=150)
        self.new["keys"][0].update(status="retired",notAfter=200)
        self.write_policies()
        with self.assertRaisesRegex(ValueError,"expiration was extended"):
            self.verify()

    def test_candidate_key_file_swap_with_same_declared_spki_rejected(self):
        self.new["minimumIssuedAt"]=101
        self.write_policies()
        (self.after/"old-key.pem").write_bytes(self.new_key.public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo))
        with self.assertRaisesRegex(ValueError,"fingerprint mismatch"):
            self.verify()

    def test_unpinned_policy_changes_rejected(self):
        self.new["minimumIssuedAt"]=101
        self.write_policies()
        pinned=self.new_sha
        self.new["minimumIssuedAt"]=102
        self.write_policies()
        with self.assertRaisesRegex(ValueError,"differs from independent pin"):
            validate_transition(self.old_file,self.old_sha,self.new_file,pinned)

    def test_formatting_only_change_cannot_masquerade_as_policy_revision(self):
        self.new_file.write_text(json.dumps(self.new,indent=2)+"\n")
        self.new_sha=hashlib.sha256(self.new_file.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError,"no trust-policy change"):
            self.verify()

    def test_monotonic_replay_floor_only_change_is_valid(self):
        self.new["minimumIssuedAt"]=101
        self.write_policies()
        report=self.verify()
        self.assertEqual(report["minimum_issued_at_after"],101)
        self.assertEqual(report["added_key_ids"],[])

    def test_stage_immutable_transition_and_verify_receipt(self):
        self.new["keys"][0]["status"]="revoked"
        self.write_policies()
        directory=self.root/"transition-proof"
        staged=stage_transition(*self.args(),directory)
        self.assertEqual(staged["status"],"staged_offline_operator_review")
        self.assertFalse(staged["live_policy_activated"])
        verified=audit_transition(*self.args(),directory,staged["receipt_sha256"])
        self.assertEqual(verified["status"],"verified_offline_transition")
        self.assertEqual(verified["next_policy_sha256"],self.new_sha)
        with self.assertRaises(FileExistsError):
            stage_transition(*self.args(),directory)

    def test_tampered_receipt_rejected_even_when_policies_valid(self):
        self.new["minimumIssuedAt"]=150
        self.write_policies()
        folder=self.root/"receipt"
        report=stage_transition(*self.args(),folder)
        file=folder/"transition.json"
        blob=json.loads(file.read_text())
        blob["minimum_issued_at_after"]=250
        file.write_text(json.dumps(blob))
        with self.assertRaisesRegex(ValueError,"receipt SHA-256 mismatch"):
            audit_transition(*self.args(),folder,report["receipt_sha256"])

    def test_cli_verify_stage_audit_and_no_secret_disclosure(self):
        self.new["keys"][0]["status"]="revoked"
        self.write_policies()
        script=str(ROOT/"qa/ledger_trust_policy_transition.py")
        common=[str(self.old_file),self.old_sha,str(self.new_file),self.new_sha]
        result=subprocess.run([sys.executable,script,"verify",*common],
                              capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)["revoked_key_ids"],["old-key"])
        folder=self.root/"cli-receipt"
        stage=subprocess.run([sys.executable,script,"stage",*common,
                              "--new-directory",str(folder)],
                             capture_output=True,text=True,timeout=20)
        self.assertEqual(stage.returncode,0,stage.stderr)
        output=json.loads(stage.stdout)
        audit=subprocess.run([sys.executable,script,"audit",*common,
                              "--new-directory",str(folder),
                              "--receipt-sha256",output["receipt_sha256"]],
                             capture_output=True,text=True,timeout=20)
        self.assertEqual(audit.returncode,0,audit.stderr)
        self.assertEqual(json.loads(audit.stdout)["status"],
                         "verified_offline_transition")
        self.assertNotIn("PRIVATE KEY",stage.stdout+audit.stdout)


if __name__=="__main__":
    unittest.main()
