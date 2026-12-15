"""Proof-grade cross-channel reconciliation of browser vs signed machine exports.

These are synthetic fixture files with real Ed25519 signatures, a real
SHA-linked Ledger and a separately recorded browser bundle hash. No live
customer data is present.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from qa import test_board_ledger_live_pull as signed_fixture
from qa import board_ledger_cross_channel_reconcile as recon

ROOT=Path(__file__).resolve().parents[1]

class LedgerCrossChannelReconcileTests(unittest.TestCase):
    build=signed_fixture.BoardLiveSignedPullTests.build
    save=signed_fixture.BoardLiveSignedPullTests.save
    key_entry=signed_fixture.BoardLiveSignedPullTests.key_entry
    write_policy=signed_fixture.BoardLiveSignedPullTests.write_policy
    fetch=signed_fixture.BoardLiveSignedPullTests.fetch
    pull=signed_fixture.BoardLiveSignedPullTests.pull

    def setUp(self):
        signed_fixture.BoardLiveSignedPullTests.setUp(self)
        self.pull()
        self.browser=self.root/"separately-downloaded-browser.json"
        self.evidence=self.root/"cross-channel-proof"
        self.prepare_browser()

    def prepare_browser(self):
        signed=json.loads((self.destination/"signed-board-export.json").read_text())
        signed["source"]="cybra-ads/ledger/export-verified.json"
        signed["receipt"].pop("attestation",None)
        self.browser.write_text(json.dumps(signed,ensure_ascii=False,
                               separators=(",",":")),encoding="utf-8")
        self.browser_pin=hashlib.sha256(self.browser.read_bytes()).hexdigest()

    def verify(self,**replacements):
        args=dict(snapshot_directory=self.destination,browser_bundle=self.browser,
                  externally_pinned_browser_sha256=self.browser_pin,
                  registry_file=self.policy_file,registry_sha256=self.policy_pin,
                  expected_account_sha256=self.account_hash,snapshot_id="actual-https-flow")
        args.update(replacements)
        return recon.reconcile_two_channels(**args)

    def stage(self):
        return recon.stage_reconciliation(
            self.destination,self.browser,self.browser_pin,
            self.policy_file,self.policy_pin,self.account_hash,
            "actual-https-flow",self.evidence)

    def test_real_245_row_content_match_against_independently_verified_signed_journal(self):
        proof=self.verify()
        self.assertEqual(proof["status"],"cross_channel_content_matched")
        self.assertEqual(proof["orders"],245)
        self.assertEqual(proof["signed_machine_source"],"ed25519_verified")
        self.assertFalse(proof["money_moved"])
        self.assertEqual(proof["account_sha256"],self.account_hash)
        self.assertNotIn("PRIVATE AD NEVER JOURNAL",json.dumps(proof))

    def test_empty_account_cross_channel(self):
        self.orders=[]
        self.build()
        self.destination=self.root/"separate-empty-ledger"
        self.calls=[]
        self.assertEqual(self.pull()["orders"],0)
        self.prepare_browser()
        proof=self.verify()
        self.assertEqual(proof["orders"],0)
        self.assertEqual(proof["status"],"cross_channel_content_matched")

    def test_browser_export_missing_one_order_does_not_match_machine(self):
        browser=json.loads(self.browser.read_text())
        browser["pages"][0]["orders"].pop()
        self.browser.write_text(json.dumps(browser),encoding="utf-8")
        self.browser_pin=hashlib.sha256(self.browser.read_bytes()).hexdigest()
        with self.assertRaises(ValueError):
            self.verify()
        self.assertFalse(self.evidence.exists())

    def test_browser_export_private_title_tampered_even_if_local_sha_updated(self):
        browser=json.loads(self.browser.read_text())
        browser["pages"][0]["orders"][0]["title"]="MALICIOUS REPLACEMENT"
        self.browser.write_text(json.dumps(browser),encoding="utf-8")
        self.browser_pin=hashlib.sha256(self.browser.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError,"source revision SHA"):
            self.verify()

    def test_independent_browser_pin_cannot_be_silently_replaced(self):
        with self.assertRaisesRegex(ValueError,"bundle SHA-256 mismatch"):
            self.verify(externally_pinned_browser_sha256="f"*64)

    def test_machine_snapshot_and_current_revocation_policy_must_still_be_valid(self):
        self.key_info["status"]="revoked"
        self.write_policy()
        # A snapshot committed under a prior registry cannot silently
        # adopt the new (revoked) policy: both policies must be audited.
        with self.assertRaisesRegex(ValueError,"transport manifest"):
            self.verify()
        with self.assertRaisesRegex(ValueError,"transport manifest"):
            self.verify(registry_sha256="a"*64)

    def test_machine_ledger_content_rewrite_is_rejected(self):
        journal=self.destination/"ledger"/"ledger.jsonl"
        journal.write_text(journal.read_text().replace("order-0244","order-9999"))
        with self.assertRaisesRegex(ValueError,"Ledger journal SHA-256 mismatch"):
            self.verify()

    def test_owner_account_pin_mismatch_rejected(self):
        with self.assertRaisesRegex(ValueError,"transport manifest"):
            self.verify(expected_account_sha256="e"*64)

    def test_cannot_substitute_signed_machine_export_for_browser_export(self):
        source=self.destination/"signed-board-export.json"
        digest=hashlib.sha256(source.read_bytes()).hexdigest()
        with self.assertRaises(ValueError):
            self.verify(browser_bundle=source,externally_pinned_browser_sha256=digest)

    def test_immutable_cross_channel_report_has_no_private_titles_or_secrets(self):
        result=self.stage()
        self.assertEqual(result["status"],"staged_cross_channel_evidence")
        self.assertEqual(result["orders"],245)
        raw=(self.evidence/"reconciliation.json").read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),result["evidence_sha256"])
        self.assertNotIn(b"PRIVATE AD NEVER JOURNAL",raw)
        self.assertNotIn(self.token.encode(),raw)
        self.assertFalse(json.loads(raw)["money_moved"])
        with self.assertRaises(ValueError):
            self.stage()

    def test_cli_cross_channel_verified_and_no_secret_output(self):
        cmd=[sys.executable,str(ROOT/"qa/board_ledger_cross_channel_reconcile.py"),
            str(self.destination),str(self.browser),self.browser_pin,
            str(self.policy_file),self.policy_pin,self.account_hash,"actual-https-flow",
            "--new-evidence-directory",str(self.evidence)]
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)["orders"],245)
        self.assertNotIn("PRIVATE AD NEVER JOURNAL",result.stdout)
        self.assertNotIn(self.token,result.stdout)

if __name__=="__main__":
    unittest.main()
