"""Trust registry tests for real Ed25519 Board Ledger import and audit.

All Ed25519 private keys and policy files are ephemeral local fixtures. The
verifier never treats CI keypairs as deployed source credentials.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from qa import test_board_ledger_attested as signed_fixture
ASOF=signed_fixture.ASOF
from qa.ledger_source_trust import (
    import_registry_source,load_pinned_registry,resolve_trusted_signed_source,
    verify_registry_source,
)
from qa.verify_board_ledger_attested import verify_signed_journal

ROOT=Path(__file__).resolve().parents[1]


class LedgerSourceTrustRegistryTests(unittest.TestCase):
    # Delegate the existing real signed-source fixture without inheriting its
    # unrelated test cases. setUp calls self.build(), which calls self.save().
    build=signed_fixture.SignedBoardSourceTests.build
    save=signed_fixture.SignedBoardSourceTests.save

    def setUp(self):
        # Reuse the actual 245-order Board source signer and journal fixture.
        signed_fixture.SignedBoardSourceTests.setUp(self)
        self.policy_file=self.root/"source-trust-policy.json"
        self.key_info=self.key_entry()
        self.write_policy()

    def key_entry(self,key_id=None,public_file=None,public_key=None,**overrides):
        key=self.secret.public_key() if public_key is None else public_key
        pem_path=self.key_file if public_file is None else Path(public_file)
        fp=hashlib.sha256(key.public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
        record={"keyId":key_id or self.key_id,
                "publicPemFile":pem_path.name,
                "spkiSha256":fp,
                "status":"active",
                "notBefore":ASOF-1000,
                "notAfter":None}
        record.update(overrides)
        return record

    def write_policy(self,keys=None,minimumIssuedAt=None):
        policy={
            "format":1,"purpose":"CYBRA_LEDGER_SOURCE_TRUST_V1",
            "minimumIssuedAt":ASOF-2000 if minimumIssuedAt is None else minimumIssuedAt,
            "keys":[self.key_info] if keys is None else keys,
        }
        self.policy_file.write_text(json.dumps(policy),encoding="utf-8")
        self.policy_pin=hashlib.sha256(self.policy_file.read_bytes()).hexdigest()

    def verify(self,**overrides):
        p=dict(bundle_file=self.source,bundle_sha256=self.pin,
               registry_file=self.policy_file,pinned_registry_sha256=self.policy_pin,
               expected_account_sha256=self.account_hash)
        p.update(overrides)
        return resolve_trusted_signed_source(**p)

    def import_once(self):
        return import_registry_source(
            self.source,self.pin,self.policy_file,self.policy_pin,
            self.account_hash,"trusted-snapshot",self.out)

    def audit(self):
        pem,kid,meta,proof=self.verify()
        return verify_signed_journal(
            self.source,self.pin,pem,kid,"trusted-snapshot",self.out,
            self.account_hash,meta["spkiSha256"])

    def test_active_key_import_and_independent_audit_245_orders(self):
        result=self.import_once()
        self.assertEqual(result["status"],"staged_pinned_trust_registry_offline")
        self.assertEqual(result["trust_key_status"],"active")
        self.assertEqual(result["orders"],245)
        self.assertEqual(result["trust_registry_sha256"],self.policy_pin)
        self.assertEqual(self.audit()["status"],"signed_source_and_ledger_verified_offline")
        self.assertEqual(len((self.out/"ledger.jsonl").read_text().splitlines()),245)
        self.assertNotIn("PRIVATE AD NEVER JOURNAL",(self.out/"ledger.jsonl").read_text())

    def test_revoke_key_blocks_valid_old_signed_export_and_new_import(self):
        self.key_info["status"]="revoked"
        self.write_policy()
        with self.assertRaisesRegex(ValueError,"revoked"):
            self.import_once()
        self.assertFalse(self.out.exists())

    def test_revocation_after_import_blocks_current_policy_audit(self):
        self.import_once()
        self.key_info["status"]="revoked"
        self.write_policy()
        with self.assertRaisesRegex(ValueError,"revoked"):
            self.audit()
        self.assertTrue(self.out.exists())  # immutable historical artifact not overwritten

    def test_retired_key_accepts_only_signatures_before_retirement(self):
        self.key_info["status"]="retired"
        self.key_info["notAfter"]=ASOF+150
        self.write_policy()
        self.assertEqual(self.verify()[3]["trust_key_status"],"retired")
        self.key_info["notAfter"]=ASOF+50
        self.write_policy()
        with self.assertRaisesRegex(ValueError,"outside trusted key lifetime"):
            self.import_once()
        self.assertFalse(self.out.exists())

    def test_rotation_accepts_new_pinned_key_and_rejects_old_revoked_key(self):
        old_record=self.key_info.copy()
        replacement=Ed25519PrivateKey.generate()
        alternate=self.root/"rotated-public.pem"
        alternate.write_bytes(replacement.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo))
        self.secret=replacement
        self.key_id="cybra-new-2027"
        self.build()
        new_record=self.key_entry(public_file=alternate)
        old_record["status"]="revoked"
        self.write_policy(keys=[old_record,new_record])
        self.assertEqual(self.verify()[1],"cybra-new-2027")
        self.assertEqual(self.import_once()["key_id"],"cybra-new-2027")

    def test_unpinned_policy_edit_rejected_even_if_key_still_valid(self):
        original_pin=self.policy_pin
        self.key_info["status"]="revoked"
        self.write_policy()
        with self.assertRaisesRegex(ValueError,"policy SHA-256 differs"):
            self.verify(pinned_registry_sha256=original_pin)
        self.assertFalse(self.out.exists())

    def test_public_key_swap_rejected_by_independent_spki_fingerprint(self):
        other=Ed25519PrivateKey.generate()
        self.key_file.write_bytes(other.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo))
        with self.assertRaisesRegex(ValueError,"public key fingerprint mismatch"):
            self.import_once()
        self.assertFalse(self.out.exists())

    def test_unrecognized_key_id_rejected_without_auto_trust(self):
        self.key_info["keyId"]="different-key"
        self.write_policy()
        with self.assertRaisesRegex(ValueError,"unknown source signer"):
            self.import_once()
        self.assertFalse(self.out.exists())

    def test_minimum_issued_at_prevents_signed_bundle_replay(self):
        self.write_policy(minimumIssuedAt=ASOF+101)
        with self.assertRaisesRegex(ValueError,"outside trusted key lifetime"):
            self.import_once()
        self.assertFalse(self.out.exists())

    def test_wrong_account_fingerprint_is_rejected(self):
        with self.assertRaisesRegex(ValueError,"different account"):
            self.verify(expected_account_sha256="f"*64)
        with self.assertRaisesRegex(ValueError,"account fingerprint required"):
            self.verify(expected_account_sha256=None)

    def test_duplicate_key_ids_in_policy_fail_closed(self):
        self.write_policy(keys=[self.key_info,self.key_info.copy()])
        with self.assertRaisesRegex(ValueError,"duplicated trusted key"):
            self.verify()
        self.assertFalse(self.out.exists())

    def test_bad_policy_path_and_untrusted_key_file_are_rejected(self):
        self.key_info["publicPemFile"]="../untrusted.pem"
        self.write_policy()
        with self.assertRaisesRegex(ValueError,"invalid or duplicated trusted key"):
            self.verify()
        self.assertFalse(self.out.exists())

    def test_negative_bool_policy_timestamps_rejected(self):
        self.key_info["notBefore"]=True
        self.write_policy()
        with self.assertRaisesRegex(ValueError,"metadata"):
            self.verify()
        self.assertFalse(self.out.exists())

    def test_signed_but_changed_order_snapshot_still_rejected(self):
        self.document["pages"][0]["orders"][0]["title"]="FORGED"
        self.save()
        with self.assertRaisesRegex(ValueError,"source revision SHA-256"):
            self.import_once()
        self.assertFalse(self.out.exists())

    def test_cli_verify_import_and_audit_without_secret_key_material(self):
        common=[str(self.source),self.pin,str(self.policy_file),
                self.policy_pin,self.account_hash]
        cli=str(ROOT/"qa/ledger_source_trust.py")
        v=subprocess.run([sys.executable,cli,"verify",*common],
                         text=True,capture_output=True,timeout=30)
        self.assertEqual(v.returncode,0,v.stderr)
        self.assertEqual(json.loads(v.stdout)["status"],"trusted_source_verified_offline")
        args=["--snapshot-id","trusted-snapshot","--ledger-folder",str(self.out)]
        imported=subprocess.run([sys.executable,cli,"import",*common,*args],
                                text=True,capture_output=True,timeout=35)
        self.assertEqual(imported.returncode,0,imported.stderr)
        self.assertEqual(json.loads(imported.stdout)["orders"],245)
        audited=subprocess.run([sys.executable,cli,"audit",*common,*args],
                               text=True,capture_output=True,timeout=35)
        self.assertEqual(audited.returncode,0,audited.stderr)
        self.assertEqual(json.loads(audited.stdout)["status"],
                         "signed_source_and_ledger_verified_offline")
        self.assertNotIn("PRIVATE AD",imported.stdout+audited.stdout)


if __name__=="__main__":
    unittest.main()
