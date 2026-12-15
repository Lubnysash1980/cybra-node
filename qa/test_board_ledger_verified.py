"""Offline integration tests for actual CYBRA Board v3 full private export.

Test data fabricated locally. Nothing is fetched from customer accounts.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from qa import board_ledger_verified_import as writer
from qa import verify_board_ledger_verified as independent

ROOT=Path(__file__).resolve().parents[1]
ASOF=1800000000000


def digest(value):
    return hashlib.sha256(value).hexdigest()


def canonical(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":")).encode("utf-8")


class BoardVerifiedBundleTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.bundle=self.root/"private-full-export.json"
        self.target=self.root/"verified-ledger"
        self.snapshot_id="board-revision-245"
        self.orders=[
            {"id":f"o{i:05d}","title":"Приватна назва оголошення",
             "createdAt":ASOF-1000+i,"role":"seller" if i%2==0 else "buyer",
             "deliveryStatus":"requested" if i%3 else None}
            for i in range(244,-1,-1)
        ]
        self.write_bundle()

    def write_bundle(self):
        revision=digest(canonical({"role":"all","asOf":ASOF,"orders":self.orders}))
        parts=[self.orders[i:i+100] for i in range(0,len(self.orders),100)] or [[]]
        pages=[];cursor=None
        for i,part in enumerate(parts):
            has_more=i<len(parts)-1
            after=(str(part[-1]["createdAt"])+"."+part[-1]["id"]) if has_more else None
            pages.append({"schema":3,"role":"all","limit":100,"asOf":ASOF,
                          "snapshotSha256":revision,"cursor":cursor,"nextCursor":after,
                          "hasMore":has_more,"orders":part})
            cursor=after
        self.doc={
            "schema":3,"source":"cybra-ads/ledger/export-verified.json",
            "role":"all","asOf":ASOF,"snapshotSha256":revision,"pages":pages,
            "receipt":{"schema":3,"role":"all","asOf":ASOF,
                       "snapshotSha256":revision,"verified":True,
                       "ordersCount":len(self.orders)},
        }
        self.save_doc()

    def save_doc(self):
        self.bundle.write_bytes(canonical(self.doc))
        self.pin=digest(self.bundle.read_bytes())

    def run_import(self):
        return writer.import_verified(self.bundle,self.pin,self.snapshot_id,self.target)

    def run_verify(self):
        return independent.verify(self.bundle,self.pin,self.snapshot_id,self.target)

    def test_complete_245_order_revision_import_and_independent_check(self):
        result=self.run_import()
        self.assertEqual(result["status"],"staged_offline_only")
        self.assertEqual(result["orders"],245)
        self.assertEqual(result["board_live_sync"],"unverified")
        self.assertEqual(result["server_signature"],"unverified")
        checked=self.run_verify()
        self.assertEqual(checked["status"],"verified_offline")
        self.assertEqual(checked["orders"],245)
        self.assertEqual(checked["pages"],3)
        self.assertEqual(checked["snapshot_sha256"],self.doc["snapshotSha256"])
        self.assertFalse(checked["real_money_posting"])
        journal=(self.target/"ledger.jsonl").read_text()
        self.assertNotIn("Приватна назва",journal)
        self.assertEqual(len(journal.splitlines()),245)
        self.assertEqual(json.loads(journal.splitlines()[0])["data"]["order_id"],"o00244")
        self.assertEqual(json.loads(journal.splitlines()[-1])["data"]["order_id"],"o00000")

    def test_zero_order_account_exports_empty_ledger_without_false_funds(self):
        self.orders=[]
        self.write_bundle()
        outcome=self.run_import()
        self.assertEqual(outcome["orders"],0)
        self.assertEqual((self.target/"ledger.jsonl").read_bytes(),b"")
        self.assertEqual(self.run_verify()["orders"],0)

    def test_maximum_2000_supported_but_more_rejected(self):
        self.orders=[
            {"id":f"o{i:05d}","title":"Private title","createdAt":ASOF-5000+i,
             "role":"buyer","deliveryStatus":"requested"}
            for i in range(1999,-1,-1)
        ]
        self.write_bundle()
        # Validate the 2000-record parser boundary without 2000 fsyncs.
        self.assertEqual(len(independent.source_projection(self.bundle,self.pin)[1]),2000)
        self.orders.insert(0,{"id":"extra","title":"Private title",
                              "createdAt":ASOF-100,"role":"buyer",
                              "deliveryStatus":"requested"})
        self.write_bundle()
        with self.assertRaisesRegex(ValueError,"too many"):
            independent.source_projection(self.bundle,self.pin)

    def test_external_sha_pin_blocks_mutated_download_before_staging(self):
        self.bundle.write_bytes(self.bundle.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError,"bundle SHA-256 mismatch"):
            self.run_import()
        self.assertFalse(self.target.exists())

    def test_modified_order_with_rehashed_bundle_fails_source_revision(self):
        self.doc["pages"][0]["orders"][0]["title"]="Forged title"
        self.save_doc()
        with self.assertRaisesRegex(ValueError,"source revision SHA-256"):
            self.run_import()
        self.assertFalse(self.target.exists())

    def test_duplicate_order_across_pages_rejected(self):
        self.doc["pages"][1]["orders"][0]["id"]=self.doc["pages"][0]["orders"][0]["id"]
        self.save_doc()
        with self.assertRaisesRegex(ValueError,"duplicate"):
            self.run_import()
        self.assertFalse(self.target.exists())

    def test_wrong_cursor_rejected(self):
        self.doc["pages"][1]["cursor"]="0.forged"
        self.save_doc()
        with self.assertRaisesRegex(ValueError,"cursor"):
            self.run_import()
        self.assertFalse(self.target.exists())

    def test_missing_middle_page_rejected(self):
        self.doc["pages"].pop(1)
        self.save_doc()
        with self.assertRaisesRegex(ValueError,"continuation|cursor"):
            self.run_import()
        self.assertFalse(self.target.exists())

    def test_short_nonterminal_page_rejected(self):
        self.doc["pages"][0]["orders"].pop()
        self.save_doc()
        with self.assertRaisesRegex(ValueError,"truncated nonterminal"):
            self.run_import()
        self.assertFalse(self.target.exists())

    def test_missing_or_forged_final_receipt_fails_closed(self):
        del self.doc["receipt"]
        self.save_doc()
        with self.assertRaisesRegex(ValueError,"bundle envelope"):
            self.run_import()
        self.assertFalse(self.target.exists())

    def test_final_revision_recheck_order_count_must_match(self):
        self.doc["receipt"]["ordersCount"]-=1
        self.save_doc()
        with self.assertRaisesRegex(ValueError,"final Board revision"):
            self.run_import()
        self.assertFalse(self.target.exists())

    def test_final_revision_marker_must_match_pages(self):
        self.doc["receipt"]["snapshotSha256"]="f"*64
        self.save_doc()
        with self.assertRaisesRegex(ValueError,"final Board revision"):
            self.run_import()
        self.assertFalse(self.target.exists())

    def test_modified_ledger_with_rehashed_manifest_is_still_rejected(self):
        self.run_import()
        output=self.target/"ledger.jsonl"
        output.write_text(output.read_text().replace("o00244","o99999"))
        manifest=self.target/"manifest.json"
        meta=json.loads(manifest.read_text())
        meta["ledger_sha256"]=digest(output.read_bytes())
        manifest.write_text(json.dumps(meta))
        with self.assertRaisesRegex(ValueError,"sequence or content"):
            self.run_verify()

    def test_replay_does_not_overwrite_previous_snapshot(self):
        self.run_import()
        first=(self.target/"ledger.jsonl").read_bytes()
        with self.assertRaises(FileExistsError):
            self.run_import()
        self.assertEqual(first,(self.target/"ledger.jsonl").read_bytes())

    def test_injected_mid_write_failure_does_not_publish(self):
        original=writer.Ledger.append
        seen=[]
        def fail(ledger,kind,data):
            seen.append(True)
            if len(seen)==12:
                raise OSError("injected crash before publication")
            return original(ledger,kind,data)
        with patch.object(writer.Ledger,"append",fail):
            with self.assertRaisesRegex(OSError,"injected crash"):
                self.run_import()
        self.assertFalse(self.target.exists())
        self.assertEqual(self.run_import()["orders"],245)

    def test_real_subprocess_import_and_independent_verify(self):
        args=[str(self.bundle),self.pin,self.snapshot_id,str(self.target)]
        producer=subprocess.run(
            [sys.executable,str(ROOT/"qa/board_ledger_verified_import.py"),*args],
            capture_output=True,text=True,timeout=30)
        self.assertEqual(producer.returncode,0,producer.stderr)
        consumer=subprocess.run(
            [sys.executable,str(ROOT/"qa/verify_board_ledger_verified.py"),*args],
            capture_output=True,text=True,timeout=30)
        self.assertEqual(consumer.returncode,0,consumer.stderr)
        self.assertEqual(json.loads(consumer.stdout)["orders"],245)
        self.assertNotIn("Приватна назва",producer.stdout+consumer.stdout)

    def test_version2_and_version1_compatibility_remains(self):
        from qa.board_ledger_import import parse_board
        old={"schema":1,"role":"all","limit":100,"hasMore":False,
             "orders":self.orders[:2]}
        normalized=parse_board(canonical(old))
        self.assertEqual(len(normalized),2)


if __name__=="__main__":
    unittest.main()
