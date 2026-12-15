"""Generated Ed25519 signatures: real source attestation -> immutable Ledger.

These keys and order records are generated in ephemeral test directories,
never stored in Git and never accepted as production trusted keys.
"""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

from qa.board_ledger_attested_import import import_attested
from qa.verify_board_ledger_attested import verified_source,verify_signed_journal

ROOT=Path(__file__).resolve().parents[1]
ASOF=1800000000000


def compact(x):
    return json.dumps(x,ensure_ascii=False,separators=(",",":")).encode("utf-8")


def digest(data):
    return hashlib.sha256(data).hexdigest()


class SignedBoardSourceTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.source=self.root/"signed-private.json"
        self.out=self.root/"immutable-ledger"
        self.key_file=self.root/"trusted-ed25519-public.pem"
        self.secret=Ed25519PrivateKey.generate()
        self.key_file.write_bytes(self.secret.public_key().public_bytes(
            serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
        self.key_id="cybra-rotating-2026"
        self.account_hash=digest(b"CYBRA:LedgerAccount:v1:account-test")
        self.orders=[
            {"id":f"order-{i:04d}","title":"PRIVATE AD NEVER JOURNAL",
             "createdAt":ASOF-1000+i,"role":"buyer",
             "deliveryStatus":"requested"}
            for i in range(244,-1,-1)]
        self.build()

    def build(self):
        snapshot=digest(compact({"role":"all","asOf":ASOF,"orders":self.orders}))
        parts=[self.orders[i:i+100] for i in range(0,len(self.orders),100)] or [[]]
        pages=[];cursor=None
        for idx,part in enumerate(parts):
            more=idx<len(parts)-1
            after=(str(part[-1]["createdAt"])+"."+part[-1]["id"]) if more else None
            pages.append({"schema":3,"role":"all","limit":100,
                          "asOf":ASOF,"snapshotSha256":snapshot,
                          "cursor":cursor,"nextCursor":after,"hasMore":more,
                          "orders":part})
            cursor=after
        self.claims={
            "domain":"CYBRA_LEDGER_SOURCE_ATTESTATION_V1",
            "version":1,"alg":"Ed25519","keyId":self.key_id,"role":"all",
            "asOf":ASOF,"snapshotSha256":snapshot,
            "ordersCount":len(self.orders),"accountSha256":self.account_hash,
            "issuedAt":ASOF+100,
        }
        payload=compact(self.claims).decode("utf-8")
        signature=self.secret.sign(payload.encode("utf-8"))
        att={"format":1,"algorithm":"Ed25519","keyId":self.key_id,
             "payload":payload,
             "signatureBase64Url":base64.urlsafe_b64encode(signature).decode().rstrip("=")}
        self.document={
            "schema":3,"source":"cybra-ads/ledger/export-attested.json",
            "role":"all","asOf":ASOF,"snapshotSha256":snapshot,
            "pages":pages,
            "receipt":{"schema":3,"role":"all","asOf":ASOF,
                       "snapshotSha256":snapshot,"verified":True,
                       "ordersCount":len(self.orders),"attestation":att},
        }
        self.save()

    def save(self):
        self.source.write_bytes(compact(self.document))
        self.pin=digest(self.source.read_bytes())

    def check_source(self,**override):
        values=dict(bundle_file=self.source,bundle_sha256=self.pin,
                    trusted_public_key=self.key_file,expected_key_id=self.key_id,
                    expected_account_sha256=self.account_hash)
        values.update(override)
        return verified_source(**values)

    def run_import(self,**override):
        values=dict(bundle_file=self.source,bundle_sha256=self.pin,
                    trusted_public_key=self.key_file,expected_key_id=self.key_id,
                    snapshot_id="signed-board-a",destination=self.out,
                    expected_account_sha256=self.account_hash)
        values.update(override)
        return import_attested(**values)

    def test_real_signature_245_order_to_ledger_and_independent_audit(self):
        _,projected,proof=self.check_source()
        self.assertEqual(len(projected),245)
        self.assertEqual(proof["status"],"signed_source_verified_offline")
        result=self.run_import()
        self.assertEqual(result["status"],"staged_signed_source_offline")
        self.assertEqual(result["orders"],245)
        audited=verify_signed_journal(self.source,self.pin,self.key_file,self.key_id,
                                      "signed-board-a",self.out,self.account_hash)
        self.assertEqual(audited["status"],"signed_source_and_ledger_verified_offline")
        self.assertEqual(audited["orders"],245)
        text=(self.out/"ledger.jsonl").read_text()
        self.assertEqual(len(text.splitlines()),245)
        self.assertNotIn("PRIVATE AD",text)
        self.assertEqual(json.loads(text.splitlines()[0])["data"]["order_id"],"order-0244")
        self.assertFalse(audited["real_money_posting"])

    def test_wrong_public_key_never_creates_ledger(self):
        other=Ed25519PrivateKey.generate()
        self.key_file.write_bytes(other.public_key().public_bytes(
            serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
        with self.assertRaisesRegex(ValueError,"signature verification failed"):
            self.run_import()
        self.assertFalse(self.out.exists())

    def test_wrong_declared_key_id_is_rejected(self):
        with self.assertRaisesRegex(ValueError,"unknown signing key"):
            self.run_import(expected_key_id="untrusted-key")
        self.assertFalse(self.out.exists())

    def test_wrong_account_commitment_is_rejected(self):
        with self.assertRaisesRegex(ValueError,"different account"):
            self.run_import(expected_account_sha256="f"*64)
        self.assertFalse(self.out.exists())

    def test_mutated_receipt_with_recomputed_bundle_sha_is_rejected(self):
        self.document["receipt"]["ordersCount"]=123
        self.save()
        with self.assertRaisesRegex(ValueError,"signed receipt claims"):
            self.run_import()
        self.assertFalse(self.out.exists())

    def test_mutated_private_order_and_rehashed_bundle_is_rejected(self):
        self.document["pages"][1]["orders"][0]["title"]="AD TAMPERED"
        self.save()
        with self.assertRaises(ValueError):
            self.run_import()
        self.assertFalse(self.out.exists())

    def test_signature_byte_tamper_rejected(self):
        att=self.document["receipt"]["attestation"]
        sig=att["signatureBase64Url"]
        att["signatureBase64Url"]=("A" if sig[0]!="A" else "B")+sig[1:]
        self.save()
        with self.assertRaisesRegex(ValueError,"signature verification failed"):
            self.run_import()
        self.assertFalse(self.out.exists())

    def test_unsigned_bundle_never_passes_signed_import(self):
        del self.document["receipt"]["attestation"]
        self.save()
        with self.assertRaisesRegex(ValueError,"missing source signature"):
            self.run_import()
        self.assertFalse(self.out.exists())

    def test_wrong_public_key_format_rejected(self):
        self.key_file.write_text("not a public key\n")
        with self.assertRaises(ValueError):
            self.run_import()
        self.assertFalse(self.out.exists())

    def test_wrong_source_endpoint_rejected(self):
        self.document["source"]="cybra-ads/ledger/export-verified.json"
        self.save()
        with self.assertRaisesRegex(ValueError,"source is not"):
            self.run_import()
        self.assertFalse(self.out.exists())

    def test_bundle_sha_pin_mismatch_rejected(self):
        self.source.write_bytes(self.source.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError,"bundle SHA-256 mismatch"):
            self.run_import()
        self.assertFalse(self.out.exists())

    def test_corrupted_ledger_cannot_pass_even_if_manifest_hash_recomputed(self):
        self.run_import()
        journal=self.out/"ledger.jsonl"
        journal.write_text(journal.read_text().replace("order-0244","order-9000"))
        manifest_path=self.out/"manifest.json"
        meta=json.loads(manifest_path.read_text())
        meta["ledger_sha256"]=digest(journal.read_bytes())
        manifest_path.write_text(json.dumps(meta))
        with self.assertRaisesRegex(ValueError,"sequence or content mismatch"):
            verify_signed_journal(self.source,self.pin,self.key_file,self.key_id,
                                  "signed-board-a",self.out,self.account_hash)

    def test_repeat_snapshot_cannot_overwrite_existing_output(self):
        self.run_import()
        before=(self.out/"ledger.jsonl").read_bytes()
        with self.assertRaises(FileExistsError):
            self.run_import()
        self.assertEqual(before,(self.out/"ledger.jsonl").read_bytes())

    def test_signed_empty_account_snapshot(self):
        self.orders=[]
        self.build()
        self.assertEqual(self.run_import()["orders"],0)
        self.assertEqual((self.out/"ledger.jsonl").read_bytes(),b"")
        self.assertEqual(verify_signed_journal(
            self.source,self.pin,self.key_file,self.key_id,
            "signed-board-a",self.out,self.account_hash)["orders"],0)

    def test_cli_import_and_independent_signature_verification(self):
        cmd=[sys.executable,str(ROOT/"qa/board_ledger_attested_import.py"),
             str(self.source),self.pin,str(self.key_file),self.key_id,
             "signed-board-a",str(self.out),"--expected-account-sha256",self.account_hash]
        r=subprocess.run(cmd,text=True,capture_output=True,timeout=35)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(json.loads(r.stdout)["orders"],245)
        verify_cmd=[sys.executable,str(ROOT/"qa/verify_board_ledger_attested.py"),
                    str(self.source),self.pin,str(self.key_file),self.key_id,
                    "--expected-account-sha256",self.account_hash,
                    "--ledger-snapshot",str(self.out),"--snapshot-id","signed-board-a"]
        v=subprocess.run(verify_cmd,text=True,capture_output=True,timeout=35)
        self.assertEqual(v.returncode,0,v.stderr)
        self.assertEqual(json.loads(v.stdout)["status"],"signed_source_and_ledger_verified_offline")
        self.assertNotIn("PRIVATE AD",r.stdout+v.stdout)


if __name__=="__main__":
    unittest.main()
