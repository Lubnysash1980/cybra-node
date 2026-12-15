"""Authenticated CYBRA Board schema-v2 page bundle -> immutable Ledger roundtrip.

All data are fabricated local fixtures. No browser cookies, live orders, money
or account access are used by these repeatable CI tests.
"""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from qa import board_ledger_paged_import as writer
from qa import verify_board_ledger_pages as independent

ROOT=Path(__file__).resolve().parents[1]
ASOF=1800000000000


class BoardPagedLedgerTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        self.folder=self.root/"pages"
        self.folder.mkdir()
        self.manifest=self.root/"page-manifest.json"
        self.destination=self.root/"new-ledger"
        self.snapshot_id="pagination-245"
        self.rows=[
            {"id":f"order-{i:04d}","title":"PRIVATE TITLE NOT FOR LEDGER",
             "createdAt":ASOF-1000+i,"role":"buyer" if i%2 else "seller",
             "deliveryStatus":"requested" if i%3 else None}
            for i in range(244,-1,-1)
        ]
        self.pages()
        
    def pages(self,corrupt=None):
        parts=[self.rows[i:i+100] for i in range(0,len(self.rows),100)]
        references=[];cursor=None
        for idx,part in enumerate(parts):
            has_more=idx<len(parts)-1
            next_cursor=(str(part[-1]["createdAt"])+"."+part[-1]["id"]) if has_more else None
            doc={"schema":2,"role":"all","limit":100,"asOf":ASOF,
                 "cursor":cursor,"nextCursor":next_cursor,
                 "hasMore":has_more,"orders":part}
            if corrupt and idx in corrupt:
                doc.update(corrupt[idx])
            name=f"page-{idx:04d}.json"
            file=self.folder/name
            file.write_text(json.dumps(doc,ensure_ascii=False),encoding="utf-8")
            references.append({"name":name,"sha256":hashlib.sha256(file.read_bytes()).hexdigest()})
            cursor=next_cursor
        self.manifest.write_text(json.dumps({
            "format":1,"source":"cybra-ads/ledger/export-page.json",
            "role":"all","asOf":ASOF,"pages":references}),encoding="utf-8")
        self.pin=hashlib.sha256(self.manifest.read_bytes()).hexdigest()

    def import_once(self):
        return writer.import_pages(self.folder,self.manifest,self.pin,
                                   self.snapshot_id,self.destination)

    def verify_once(self):
        return independent.verify_pages(self.folder,self.manifest,self.pin,
                                        self.snapshot_id,self.destination)

    def test_import_all_245_orders_and_independent_roundtrip(self):
        result=self.import_once()
        self.assertEqual((result["orders"],result["pages"]),(245,3))
        self.assertEqual(result["status"],"staged_offline_only")
        self.assertEqual(result["board_live_sync"],"unverified")
        self.assertFalse(result["real_money_postings"])
        verified=self.verify_once()
        self.assertEqual(verified["status"],"verified_offline")
        self.assertEqual((verified["order_count"],verified["page_count"]),(245,3))
        ledger=(self.destination/"ledger.jsonl").read_text()
        self.assertNotIn("PRIVATE TITLE",ledger)
        self.assertEqual(len(ledger.splitlines()),245)
        first=json.loads(ledger.splitlines()[0])
        last=json.loads(ledger.splitlines()[-1])
        self.assertEqual(first["data"]["order_id"],"order-0244")
        self.assertEqual(last["data"]["order_id"],"order-0000")
        self.assertEqual(last["id"],245)
        self.assertEqual(self.folder.joinpath("page-0000.json").read_bytes()[:1],b"{")

    def test_replay_cannot_overwrite_output(self):
        self.import_once()
        before=(self.destination/"ledger.jsonl").read_bytes()
        with self.assertRaises(FileExistsError):
            self.import_once()
        self.assertEqual((self.destination/"ledger.jsonl").read_bytes(),before)

    def test_deleted_intermediate_page_fails_closed(self):
        (self.folder/"page-0001.json").unlink()
        with self.assertRaises(ValueError):
            self.import_once()
        self.assertFalse(self.destination.exists())

    def test_short_first_page_with_continuation_is_rejected(self):
        self.pages({0:{"orders":self.rows[:1]}})
        with self.assertRaisesRegex(ValueError,"nonterminal Board page is short"):
            self.import_once()
        self.assertFalse(self.destination.exists())

    def test_broken_cursor_chain_is_rejected(self):
        self.pages({1:{"cursor":"1900.forged"}})
        with self.assertRaisesRegex(ValueError,"cursor"):
            self.import_once()
        self.assertFalse(self.destination.exists())

    def test_wrong_asof_is_rejected(self):
        self.pages({1:{"asOf":ASOF-1}})
        with self.assertRaisesRegex(ValueError,"asOf"):
            self.import_once()
        self.assertFalse(self.destination.exists())

    def test_duplicate_order_id_across_pages_rejected(self):
        copy=self.rows[0].copy()
        self.rows[105]["id"]=copy["id"]
        self.pages()
        with self.assertRaisesRegex(ValueError,"duplicate ID"):
            self.import_once()
        self.assertFalse(self.destination.exists())

    def test_ordering_across_page_boundaries_rejected(self):
        self.rows[100],self.rows[101]=self.rows[101],self.rows[100]
        self.pages()
        with self.assertRaisesRegex(ValueError,"sequence"):
            self.import_once()
        self.assertFalse(self.destination.exists())

    def test_omitted_last_page_with_rehashed_manifest_rejected(self):
        manifest=json.loads(self.manifest.read_text())
        manifest["pages"]=manifest["pages"][:2]
        self.manifest.write_text(json.dumps(manifest))
        self.pin=hashlib.sha256(self.manifest.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError,"continuation"):
            self.import_once()
        self.assertFalse(self.destination.exists())

    def test_unknown_extra_page_file_rejected(self):
        (self.folder/"page-0003.json").write_text("{}")
        with self.assertRaisesRegex(ValueError,"unlisted"):
            self.import_once()
        self.assertFalse(self.destination.exists())

    def test_manifest_sha_pin_is_strict(self):
        self.manifest.write_bytes(self.manifest.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError,"checksum"):
            self.import_once()
        self.assertFalse(self.destination.exists())

    def test_page_sha_pin_is_strict(self):
        path=self.folder/"page-0001.json"
        path.write_bytes(path.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError,"page SHA"):
            self.import_once()
        self.assertFalse(self.destination.exists())

    def test_independent_verifier_detects_tampering_even_after_manifest_rehash(self):
        self.import_once()
        journal=self.destination/"ledger.jsonl"
        journal.write_text(journal.read_text().replace("order-0244","order-0009"))
        metadata=self.destination/"manifest.json"
        m=json.loads(metadata.read_text())
        m["ledger_sha256"]=hashlib.sha256(journal.read_bytes()).hexdigest()
        metadata.write_text(json.dumps(m))
        with self.assertRaisesRegex(ValueError,"sequence/content mismatch"):
            self.verify_once()

    def test_interrupt_before_publish_cleans_stage(self):
        original=writer.Ledger.append
        calls=[]
        def injected(ledger,kind,row):
            calls.append(True)
            if len(calls)==15:
                raise OSError("injected power loss")
            return original(ledger,kind,row)
        with patch.object(writer.Ledger,"append",injected):
            with self.assertRaisesRegex(OSError,"power loss"):
                self.import_once()
        self.assertFalse(self.destination.exists())
        self.assertEqual(self.import_once()["orders"],245)

    def test_cli_import_and_separate_readonly_validator(self):
        args=[str(self.folder),str(self.manifest),self.pin,self.snapshot_id,str(self.destination)]
        p=subprocess.run([sys.executable,str(ROOT/"qa/board_ledger_paged_import.py"),*args],
                         text=True,capture_output=True,timeout=25)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(json.loads(p.stdout)["orders"],245)
        v=subprocess.run([sys.executable,str(ROOT/"qa/verify_board_ledger_pages.py"),*args],
                         text=True,capture_output=True,timeout=25)
        self.assertEqual(v.returncode,0,v.stderr)
        self.assertEqual(json.loads(v.stdout)["order_count"],245)
        self.assertNotIn("PRIVATE TITLE",p.stdout+v.stdout)

    def test_legacy_single_export_remains_supported(self):
        from qa.board_ledger_import import parse_board
        sample={"schema":1,"role":"all","limit":100,"hasMore":False,
                "orders":self.rows[:2]}
        normalized=parse_board(json.dumps(sample).encode())
        self.assertEqual(len(normalized),2)
        self.assertEqual(normalized[0]["order_id"],"order-0244")


if __name__=="__main__":
    unittest.main()
