"""AES-256-GCM cold snapshot + independent signed Ledger recovery tests.

Real generated Ed25519 signatures, private test order titles, and an actual
SQLite-independent hash-chain Ledger journal. All files are temporary and
all keys are ephemeral; these are NOT production Golden recovery tests.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from qa import test_board_ledger_live_pull as fixture
from qa import ledger_sealed_cold_snapshot as cold

ROOT=Path(__file__).resolve().parents[1]


class LedgerSealedColdSnapshotTests(unittest.TestCase):
    build=fixture.BoardLiveSignedPullTests.build
    save=fixture.BoardLiveSignedPullTests.save
    key_entry=fixture.BoardLiveSignedPullTests.key_entry
    write_policy=fixture.BoardLiveSignedPullTests.write_policy
    fetch=fixture.BoardLiveSignedPullTests.fetch
    pull=fixture.BoardLiveSignedPullTests.pull

    def setUp(self):
        fixture.BoardLiveSignedPullTests.setUp(self)
        self.pull()
        self.key_file=self.root/"vault-private-key.bin"
        self.archive=self.root/"sealed-backup.cybra"
        self.restored=self.root/"offline-cold-restore"
        result=cold.create_vault_key(self.key_file)
        self.assertEqual(result["status"],"private_key_created")

    def backup(self,**changes):
        args=dict(snapshot=self.destination,new_archive=self.archive,
                  key_file=self.key_file,registry_file=self.policy_file,
                  registry_sha=self.policy_pin,account_sha=self.account_hash,
                  snapshot_id="actual-https-flow")
        args.update(changes)
        return cold.seal_signed_snapshot(**args)

    def restore(self,archive_hash,**changes):
        args=dict(archive=self.archive,external_archive_sha=archive_hash,
                  key_file=self.key_file,new_directory=self.restored,
                  registry_file=self.policy_file,registry_sha=self.policy_pin,
                  account_sha=self.account_hash,snapshot_id="actual-https-flow")
        args.update(changes)
        return cold.restore_signed_snapshot(**args)

    def prepare_browser(self):
        browser=self.root/"independent-browser.json"
        data=json.loads((self.destination/"signed-board-export.json").read_text())
        data["source"]="cybra-ads/ledger/export-verified.json"
        data["receipt"].pop("attestation",None)
        browser.write_text(json.dumps(data),encoding="utf-8")
        return browser,hashlib.sha256(browser.read_bytes()).hexdigest()

    def restore_compare(self,archive_pin,browser,browser_pin):
        return cold.restore_and_reconcile(self.archive,archive_pin,self.key_file,
                  self.restored,self.policy_file,self.policy_pin,self.account_hash,
                  "actual-https-flow",browser,browser_pin)

    def prepare_v4_source(self):
        # Keep the existing fixture key/account and re-sign the v4 digest.
        doc=self.document
        orders=[]
        for page in doc["pages"]:
            page["schema"]=4
            page["orders"]=[{"id":o["id"],"listingId":"listing-"+o["id"],
                             "createdAt":o["createdAt"],"deliveryStatus":o["deliveryStatus"]}
                            for o in page["orders"]]
            orders.extend(page["orders"])
        compact=lambda x: json.dumps(x,ensure_ascii=False,separators=(",",":")).encode()
        pin=hashlib.sha256(compact({"schema":4,"role":"all","asOf":doc["asOf"],"orders":orders})).hexdigest()
        doc.update(schema=4,snapshotSha256=pin)
        for page in doc["pages"]:
            page["snapshotSha256"]=pin
        receipt=doc["receipt"]
        receipt.update(schema=4,snapshotSha256=pin)
        claims=json.loads(receipt["attestation"]["payload"])
        claims.update(domain="CYBRA_LEDGER_SOURCE_ATTESTATION_V2",version=2,snapshotSha256=pin)
        payload=compact(claims)
        receipt["attestation"].update(payload=payload.decode(),
            signatureBase64Url=base64.urlsafe_b64encode(self.secret.sign(payload)).decode().rstrip("="))
        self.destination=self.root/"v4-source"
        self.calls=[]
        self.pull(schema=4)
        self.assertTrue(all(call.get("schema")=="4" for call in self.calls))

    def test_v4_listing_id_survives_encrypted_restore_and_reconciliation(self):
        self.prepare_v4_source()
        browser,pin=self.prepare_browser()
        evidence=self.backup()
        report=self.restore_compare(evidence["encrypted_archive_sha256"],browser,pin)
        self.assertEqual(report["status"],"restored_v4_projection_matched")
        self.assertEqual(report["listing_id_gate"],"matched_restored_projection")
        self.assertEqual(report["restored_rows"],245)
        self.assertFalse(report["actual_v1_sync_confirmed"])
        records=[json.loads(line) for line in (self.restored/"snapshot"/"ledger"/"ledger.jsonl").read_text().splitlines()]
        self.assertEqual(records[0]["data"]["listing_id"],"listing-order-0244")
        self.assertEqual(set(records[0]["data"]),{"order_id","listing_id","created_at","delivery_status"})

    def test_v4_mutated_listing_id_blocks_reconciliation_even_with_new_file_pin(self):
        self.prepare_v4_source()
        browser,pin=self.prepare_browser()
        evidence=self.backup()
        doc=json.loads(browser.read_text())
        doc["pages"][0]["orders"][0]["listingId"]="wrong-listing"
        browser.write_text(json.dumps(doc))
        with self.assertRaises(ValueError):
            self.restore_compare(evidence["encrypted_archive_sha256"],browser,hashlib.sha256(browser.read_bytes()).hexdigest())
        self.assertFalse(self.restored.exists())

    def test_restored_nonempty_board_projection_and_private_receipt(self):
        browser,pin=self.prepare_browser()
        evidence=self.backup()
        report=self.restore_compare(evidence["encrypted_archive_sha256"],browser,pin)
        self.assertEqual(report["status"],"restored_v3_projection_matched")
        self.assertEqual(report["board_rows"],245)
        self.assertEqual(report["restored_rows"],245)
        self.assertFalse(report["actual_v1_sync_confirmed"])
        self.assertFalse(report["production_ready"])
        self.assertEqual(report["golden_smart_dump"],"NOT_PROMOTED")
        raw=(self.restored/"reconciliation.json").read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),report["evidence_sha256"])
        self.assertNotIn(b"PRIVATE AD NEVER JOURNAL",raw)
        self.assertNotIn(self.token.encode(),raw)
        self.assertTrue((self.restored/"snapshot"/"ledger"/"ledger.jsonl").is_file())
        with self.assertRaises(ValueError):
            self.restore_compare(evidence["encrypted_archive_sha256"],browser,pin)

    def test_restore_reconcile_bad_browser_pin_does_not_publish(self):
        browser,pin=self.prepare_browser()
        evidence=self.backup()
        with self.assertRaises(ValueError):
            self.restore_compare(evidence["encrypted_archive_sha256"],browser,"f"*64)
        self.assertFalse(self.restored.exists())

    def test_restore_reconcile_empty_account_does_not_publish(self):
        self.orders=[]
        self.build()
        self.destination=self.root/"empty-source"
        self.calls=[]
        self.pull()
        browser,pin=self.prepare_browser()
        evidence=self.backup()
        with self.assertRaisesRegex(ValueError,"nonempty"):
            self.restore_compare(evidence["encrypted_archive_sha256"],browser,pin)
        self.assertFalse(self.restored.exists())

    def test_245_orders_encrypted_snapshot_and_full_signed_journal_restore(self):
        evidence=self.backup()
        self.assertEqual(evidence["status"],"encrypted_offline_candidate")
        self.assertEqual(evidence["algorithm"],"AES-256-GCM")
        self.assertEqual(len(evidence["encrypted_archive_sha256"]),64)
        encrypted=self.archive.read_bytes()
        self.assertTrue(encrypted.startswith(cold.MAGIC))
        self.assertNotIn(b"PRIVATE AD NEVER JOURNAL",encrypted)
        self.assertNotIn(self.token.encode(),encrypted)
        self.assertNotIn(b"order-0244",encrypted)
        recovered=self.restore(evidence["encrypted_archive_sha256"])
        self.assertEqual(recovered["status"],"restored_and_independently_verified_offline")
        self.assertEqual(recovered["orders"],245)
        self.assertFalse(recovered["real_money_restored"])
        for name in cold.FILES:
            self.assertEqual((self.restored/name).read_bytes(),
                             (self.destination/name).read_bytes())
        if os.name=="posix":
            for name in cold.FILES:
                self.assertEqual((self.restored/name).stat().st_mode&0o777,0o600)
        self.assertNotIn(self.token,json.dumps(recovered))

    def test_aes_gcm_nonce_is_random_and_archive_cannot_be_precomputed(self):
        first=self.backup()["encrypted_archive_sha256"]
        second=self.root/"second-encrypted-backup.cybra"
        new=self.backup(new_archive=second)["encrypted_archive_sha256"]
        self.assertNotEqual(first,new)
        self.assertNotEqual(self.archive.read_bytes(),second.read_bytes())

    def test_wrong_vault_key_never_restores_plaintext(self):
        receipt=self.backup()
        other=self.root/"other-key.bin"
        cold.create_vault_key(other)
        with self.assertRaisesRegex(ValueError,"AEAD authentication"):
            self.restore(receipt["encrypted_archive_sha256"],key_file=other)
        self.assertFalse(self.restored.exists())

    def test_modified_ciphertext_and_recomputed_archive_hash_still_rejected(self):
        self.backup()
        data=bytearray(self.archive.read_bytes())
        data[-22]^=0x8f
        self.archive.write_bytes(data)
        digest=hashlib.sha256(data).hexdigest()
        with self.assertRaisesRegex(ValueError,"AEAD authentication"):
            self.restore(digest)
        self.assertFalse(self.restored.exists())

    def test_modified_archive_with_original_pinned_hash_fails_first(self):
        receipt=self.backup()
        self.archive.write_bytes(self.archive.read_bytes()+b"malicious trailing bytes")
        with self.assertRaisesRegex(ValueError,"external pin"):
            self.restore(receipt["encrypted_archive_sha256"])
        self.assertFalse(self.restored.exists())

    def test_existing_restored_directory_is_never_overwritten(self):
        receipt=self.backup()
        self.restored.mkdir()
        sentinel=self.restored/"keep.txt"
        sentinel.write_text("preserved")
        with self.assertRaisesRegex(ValueError,"must be new"):
            self.restore(receipt["encrypted_archive_sha256"])
        self.assertEqual(sentinel.read_text(),"preserved")

    def test_existing_encrypted_archive_not_overwritten(self):
        self.archive.write_bytes(b"untouched")
        with self.assertRaisesRegex(ValueError,"must be a new file"):
            self.backup()
        self.assertEqual(self.archive.read_bytes(),b"untouched")

    def test_vault_file_permissions_fail_closed(self):
        if os.name!="posix":
            self.skipTest("POSIX file permissions")
        self.key_file.chmod(0o644)
        with self.assertRaisesRegex(ValueError,"0600"):
            self.backup()
        self.assertFalse(self.archive.exists())

    def test_vault_file_symlink_and_hardlink_rejected(self):
        symlink=self.root/"vault-link"
        symlink.symlink_to(self.key_file)
        with self.assertRaisesRegex(ValueError,"private regular file"):
            self.backup(key_file=symlink)
        real_stat = Path.stat

        def linked_stat(path, *args, **kwargs):
            result = real_stat(path, *args, **kwargs)
            if path == self.key_file:
                fields = list(result)
                fields[3] = 2
                return os.stat_result(fields)
            return result

        with patch.object(Path,"stat",linked_stat):
            with self.assertRaisesRegex(ValueError,"hard links"):
                self.backup()
        self.assertFalse(self.archive.exists())

    def test_real_vault_hardlink_rejected(self):
        # Exercise the actual native operation, including Android builds
        # where Python does not expose os.link. A platform-enforced denial
        # is distinct from application rejection and is logged explicitly.
        import errno
        import ctypes
        android = sys.platform == "android" or hasattr(sys,"getandroidapilevel")
        other=self.root/"vault-hardlink"
        before=self.key_file.stat()
        key_digest=hashlib.sha256(self.key_file.read_bytes()).digest()
        try:
            if hasattr(os,"link"):
                os.link(self.key_file,other)
            else:
                libc=ctypes.CDLL(None,use_errno=True)
                link=getattr(libc,"link",None)
                if link is None:
                    self.fail("Native link interface unavailable")
                link.argtypes=[ctypes.c_char_p,ctypes.c_char_p]
                link.restype=ctypes.c_int
                ctypes.set_errno(0)
                if link(os.fsencode(self.key_file),os.fsencode(other))!=0:
                    code=ctypes.get_errno() or errno.EIO
                    raise OSError(code,os.strerror(code))
        except OSError as exc:
            if not android or exc.errno not in (errno.EPERM,errno.EACCES):
                raise
            self.assertFalse(os.path.lexists(other))
            after=self.key_file.stat()
            self.assertEqual((before.st_dev,before.st_ino,1),
                             (after.st_dev,after.st_ino,after.st_nlink))
            self.assertEqual(hashlib.sha256(self.key_file.read_bytes()).digest(),key_digest)
            self.assertFalse(self.archive.exists())
            # The existing separate simulated-link and symlink rejection test
            # still executes the application guard on this platform.
            print("HARDLINK_NATIVE_OS_DENIED errno=%d; actual linked-key rejection not exercised on this device" % exc.errno,file=sys.stderr)
            return
        original=self.key_file.stat()
        linked=other.stat()
        self.assertFalse(other.is_symlink())
        self.assertEqual((original.st_dev,original.st_ino),(linked.st_dev,linked.st_ino))
        self.assertGreaterEqual(original.st_nlink,2)
        self.assertEqual(original.st_nlink,linked.st_nlink)
        with self.assertRaisesRegex(ValueError,"hard links"):
            self.backup()
        self.assertFalse(self.archive.exists())
        print("HARDLINK_NATIVE_APPLICATION_REJECTED",file=sys.stderr)

    def test_original_signed_journal_corruption_cannot_be_sealed(self):
        journal=self.destination/"ledger"/"ledger.jsonl"
        journal.write_text(journal.read_text().replace("order-0244","order-9000"))
        with self.assertRaises(ValueError):
            self.backup()
        self.assertFalse(self.archive.exists())

    def test_external_revocation_after_sealing_blocks_trust_activation(self):
        receipt=self.backup()
        self.key_info["status"]="revoked"
        self.write_policy()
        # The archive is pinned to OLD policy; changing the external pin
        # is not permitted to silently authorize a historic source.
        with self.assertRaisesRegex(ValueError,"vault identity/trust differs"):
            self.restore(receipt["encrypted_archive_sha256"])
        self.assertFalse(self.restored.exists())

    def test_snapshot_account_rebinding_rejected_after_decryption(self):
        receipt=self.backup()
        with self.assertRaisesRegex(ValueError,"vault identity/trust differs"):
            self.restore(receipt["encrypted_archive_sha256"],account_sha="f"*64)
        self.assertFalse(self.restored.exists())

    def test_keygen_rejects_existing_key_and_permissive_parent(self):
        with self.assertRaises(ValueError):
            cold.create_vault_key(self.key_file)
        if os.name=="posix":
            world=self.root/"world"
            world.mkdir(mode=0o777)
            world.chmod(0o755)
            with self.assertRaisesRegex(ValueError,"private"):
                cold.create_vault_key(world/"unsafe-key")
            self.assertFalse((world/"unsafe-key").exists())

    def test_empty_order_source_can_be_sealed_and_restored_without_money(self):
        self.orders=[]
        self.build()
        self.destination=self.root/"separate-empty-snapshot"
        self.calls=[]
        self.assertEqual(self.pull()["orders"],0)
        receipt=self.backup()
        restored=self.restore(receipt["encrypted_archive_sha256"])
        self.assertEqual(restored["orders"],0)
        self.assertEqual((self.restored/"ledger"/"ledger.jsonl").read_bytes(),b"")

    def test_interrupted_publication_cleans_temporary_private_ciphertext(self):
        with patch.object(cold,"publish_noreplace",side_effect=OSError("injected filesystem fault")):
            with self.assertRaisesRegex(OSError,"injected filesystem fault"):
                self.backup()
        self.assertFalse(self.archive.exists())
        self.assertFalse(list(self.root.glob(".cybra-vault-stage-*")))
        self.assertEqual(self.backup()["status"],"encrypted_offline_candidate")

    def test_cli_keygen_backup_restore_with_no_secrets_in_output(self):
        new_dir=self.root/"extra-owner-private"
        new_dir.mkdir(mode=0o700)
        key=new_dir/"key"
        cmd=[sys.executable,str(ROOT/"qa/ledger_sealed_cold_snapshot.py")]
        created=subprocess.run(cmd+["keygen",str(key)],capture_output=True,text=True,timeout=25)
        self.assertEqual(created.returncode,0,created.stderr)
        self.assertEqual(key.stat().st_size,32)
        backup=subprocess.run(cmd+["backup",
          str(self.destination),str(self.archive),str(key),
          str(self.policy_file),self.policy_pin,self.account_hash,"actual-https-flow"],
          capture_output=True,text=True,timeout=35)
        self.assertEqual(backup.returncode,0,backup.stderr)
        meta=json.loads(backup.stdout)
        self.assertEqual(meta["status"],"encrypted_offline_candidate")
        restored=subprocess.run(cmd+["restore",
          str(self.archive),str(self.restored),str(key),
          str(self.policy_file),self.policy_pin,self.account_hash,
          "actual-https-flow","--externally-pinned-archive-sha256",
          meta["encrypted_archive_sha256"]],
          capture_output=True,text=True,timeout=35)
        self.assertEqual(restored.returncode,0,restored.stderr)
        self.assertEqual(json.loads(restored.stdout)["orders"],245)
        self.assertNotIn(self.token,backup.stdout+restored.stdout)


if __name__=="__main__":
    unittest.main()
