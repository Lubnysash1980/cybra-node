"""End-to-end tests for authenticated, signed Board read-only transport.

Uses generated Ed25519 source receipts and a real hash-chained Ledger journal.
The transport is injected with exact HTTP response contracts in CI: these tests
do not claim an actual production CYBRA server has been provisioned.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from qa import test_ledger_source_trust as fixture
from qa import board_ledger_live_pull as client
from qa.ledger_source_trust import resolve_trusted_signed_source

ROOT=Path(__file__).resolve().parents[1]


class BoardLiveSignedPullTests(unittest.TestCase):
    build=fixture.LedgerSourceTrustRegistryTests.build
    save=fixture.LedgerSourceTrustRegistryTests.save
    key_entry=fixture.LedgerSourceTrustRegistryTests.key_entry
    write_policy=fixture.LedgerSourceTrustRegistryTests.write_policy

    def setUp(self):
        fixture.LedgerSourceTrustRegistryTests.setUp(self)
        self.token='0a'*32
        self.token_file=self.root/"agent-token.txt"
        self.token_file.write_text(self.token+"\n",encoding="ascii")
        if os.name=="posix":
            self.token_file.chmod(0o600)
        self.destination=self.root/"private-http-ledger"
        self.calls=[]

    def fetch(self,origin,token,params):
        self.assertEqual(origin,"https://cybra-board.example")
        self.assertEqual(token,self.token)
        self.assertEqual(params.get("role"),"all")
        self.calls.append(params.copy())
        if params.get("finalize")=="1":
            return copy.deepcopy(self.document["receipt"])
        if "before" not in params:
            return copy.deepcopy(self.document["pages"][0])
        cursor=params["before"]
        match=[p for p in self.document["pages"] if p["cursor"]==cursor]
        if len(match)!=1:
            raise ValueError("no Board continuation page at given cursor")
        return copy.deepcopy(match[0])

    def pull(self,**override):
        values={
            "origin":"https://cybra-board.example",
            "token_file":self.token_file,"registry_file":self.policy_file,
            "registry_sha":self.policy_pin,
            "known_account_sha":self.account_hash,
            "snapshot_id":"actual-https-flow",
            "new_directory":self.destination,
            "fetch":self.fetch,
        }
        values.update(override)
        return client.pull_signed_ledger(**values)

    def test_full_245_record_agent_flow_imports_and_independently_verifies(self):
        result=self.pull()
        self.assertEqual(result["status"],"signed_source_and_ledger_staged")
        self.assertEqual(result["orders"],245)
        self.assertEqual(len(self.calls),4)  # three pages plus final receipt
        self.assertEqual(self.calls[-1]["finalize"],"1")
        self.assertEqual(result["signature_verified"],True)
        self.assertTrue(result["read_only"])
        self.assertFalse(result["financial_posting"])
        source=self.destination/"signed-board-export.json"
        ledger=self.destination/"ledger"/"ledger.jsonl"
        self.assertEqual(len(ledger.read_text().splitlines()),245)
        self.assertNotIn("PRIVATE AD NEVER JOURNAL",ledger.read_text())
        self.assertIn("PRIVATE AD NEVER JOURNAL",source.read_text())
        if os.name=="posix":
            self.assertEqual(source.stat().st_mode&0o777,0o600)
        transport=json.loads((self.destination/"transport.json").read_text())
        self.assertEqual(transport["trust_registry_sha256"],self.policy_pin)
        self.assertEqual(transport["source_bundle_sha256"],
                         hashlib.sha256(source.read_bytes()).hexdigest())
        self.assertNotIn(self.token,repr(result)+repr(transport))
        pem,kid,entry,proof=resolve_trusted_signed_source(
            source,transport["source_bundle_sha256"],self.policy_file,
            self.policy_pin,self.account_hash)
        self.assertEqual(kid,self.key_id)

    def test_empty_account_supported_without_financial_entries(self):
        self.orders=[]
        self.build()
        result=self.pull()
        self.assertEqual(result["orders"],0)
        self.assertEqual((self.destination/"ledger"/"ledger.jsonl").read_bytes(),b"")

    def test_mid_export_revision_mismatch_never_publishes(self):
        def changed(origin,token,params):
            row=self.fetch(origin,token,params)
            if "before" in params:
                row["snapshotSha256"]="f"*64
            return row
        with self.assertRaisesRegex(ValueError,"revision changed"):
            self.pull(fetch=changed)
        self.assertFalse(self.destination.exists())

    def test_missing_final_receipt_never_publishes(self):
        def bad_receipt(origin,token,params):
            result=self.fetch(origin,token,params)
            if params.get("finalize")=="1":
                result.pop("attestation")
            return result
        with self.assertRaisesRegex(ValueError,"receipt mismatch"):
            self.pull(fetch=bad_receipt)
        self.assertFalse(self.destination.exists())

    def test_signed_source_tamper_with_valid_unsigned_sha_rejected_before_publish(self):
        self.document["pages"][0]["orders"][0]["title"]="FORGED"
        with self.assertRaisesRegex(ValueError,"source revision SHA"):
            self.pull()
        self.assertFalse(self.destination.exists())

    def test_wrong_known_account_fingerprint_rejected_before_publish(self):
        with self.assertRaisesRegex(ValueError,"different account"):
            self.pull(known_account_sha="f"*64)
        self.assertFalse(self.destination.exists())

    def test_revoked_source_signing_key_cannot_publish(self):
        self.key_info["status"]="revoked"
        self.write_policy()
        with self.assertRaisesRegex(ValueError,"revoked"):
            self.pull()
        self.assertFalse(self.destination.exists())

    def test_untrusted_policy_pin_blocks_download_even_before_network(self):
        with self.assertRaisesRegex(ValueError,"trust policy SHA-256"):
            self.pull(registry_sha="e"*64)
        self.assertFalse(self.destination.exists())
        self.assertEqual(self.calls,[])

    def test_missing_or_nonprivate_agent_credential_never_connects(self):
        bad=self.root/"invalid-agent.txt"
        bad.write_text("wrong token\n")
        if os.name=="posix":
            bad.chmod(0o600)
        with self.assertRaisesRegex(ValueError,"token format"):
            self.pull(token_file=bad)
        if os.name=="posix":
            self.token_file.chmod(0o644)
            with self.assertRaisesRegex(ValueError,"0600"):
                self.pull()
        self.assertEqual(self.calls,[])
        self.assertFalse(self.destination.exists())

    def test_invalid_origin_blocks_http_and_embedded_credentials(self):
        for origin in (
            "http://cybra-board.example",
            "https://user:token@cybra-board.example",
            "https://cybra-board.example/private/path",
            "https://cybra-board.example/?token=secret",
            "https://cybra-board.example:8443",
            "https://cybra-board.example/#fragment",
        ):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                self.pull(origin=origin)
        self.assertEqual(self.calls,[])

    def test_repeated_import_is_immutable_without_any_extra_http_requests(self):
        self.pull()
        before=(self.destination/"ledger"/"ledger.jsonl").read_bytes()
        self.calls.clear()
        with self.assertRaises(FileExistsError):
            self.pull()
        self.assertEqual(self.calls,[])
        self.assertEqual(before,(self.destination/"ledger"/"ledger.jsonl").read_bytes())

    def test_injected_ledger_write_crash_does_not_publish_private_partial_snapshot(self):
        with patch.object(client,"import_registry_source",side_effect=OSError("injected disk error")):
            with self.assertRaisesRegex(OSError,"disk error"):
                self.pull()
        self.assertFalse(self.destination.exists())
        self.assertEqual(self.pull()["orders"],245)

    def test_https_loader_does_not_follow_redirect_bearing_auth_token(self):
        class FakeOpener:
            def open(self,req,timeout):
                self_url=req.full_url
                self_header=req.get_header('Authorization')
                if self_url.startswith('https://cybra-board.example/ledger/agent/'):
                    self_test.assertEqual(self_header,'Bearer '+self_test.token)
                raise client.urllib.error.HTTPError(self_url,302,'redirect',{},None)
        self_test=self
        with patch.object(client.urllib.request,"build_opener",return_value=FakeOpener()) as mocked:
            with self.assertRaisesRegex(ValueError,"HTTP 302"):
                client.https_page("https://cybra-board.example",self.token,{"role":"all"})
            handlers=mocked.call_args.args
            self.assertTrue(any(isinstance(h,client.NoRedirect) for h in handlers))

    def test_client_source_copy_never_sends_platform_identity_headers(self):
        class FakeResponse:
            status=200
            headers=type("H",(),{"get_content_type":lambda self:"application/json"})()
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def read(self,size):
                return json.dumps(self_test.document["pages"][0]).encode()
        class FakeOpener:
            def open(self,req,timeout):
                self_test.assertEqual(req.get_header('Authorization'),'Bearer '+self_test.token)
                self_test.assertIsNone(req.get_header('Oai-authenticated-user-id'))
                self_test.assertEqual(req.get_method(),'GET')
                return FakeResponse()
        self_test=self
        with patch.object(client.urllib.request,"build_opener",return_value=FakeOpener()):
            doc=client.https_page("https://cybra-board.example",self.token,{"role":"all"})
        self.assertEqual(doc["schema"],3)


if __name__=="__main__":
    unittest.main()
