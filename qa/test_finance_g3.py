"""G3 fixture vault verification. No real credentials or network."""
import base64
import json
import os
import io
import logging
import pickle
import traceback
import sqlite3
from contextlib import closing
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ledger/base"))
import finance_secrets as secrets
import finance_crypto as crypto
import finance_smart_dump as dump
import finance_kill_switch as kill
from cryptography.exceptions import InvalidTag

class G3Tests(unittest.TestCase):
    def setUp(self):
        env=patch.dict(os.environ,{"FINANCE_UAH_LIVE":"false","FINANCE_BSC_LIVE":"false","FINANCE_ENV":"sandbox","FINANCE_KILL_SWITCH":"0"})
        env.start(); self.addCleanup(env.stop)
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        switch=patch("finance_kill_switch.default_root",return_value=self.root)
        switch.start(); self.addCleanup(switch.stop)
        self.audit_path=self.root/"risk-sandbox.sqlite"
        self.keys=self.root/"keys"; self.keys.mkdir(mode=0o700)
        self.store=self.root/"cipher"; self.store.mkdir(mode=0o700)
        self.key=self.keys/secrets.KEY_NAME
        secrets.create_key(self.key)
        self.vault=secrets.FixtureVault(self.store,self.key,self.audit_path)

    def generate(self,name="monobank-token",version="1"):
        return self.vault.generate(name,version)
    def test_key_private_and_exclusive(self):
        self.assertEqual(self.key.stat().st_mode&0o777,0o600)
        raw=self.key.read_bytes()
        self.assertEqual(len(raw),32)
        with self.assertRaises(FileExistsError): secrets.create_key(self.key)
        self.assertEqual(self.key.read_bytes(),raw)
    def test_encrypt_roundtrip_metadata_only(self):
        m=self.generate()
        raw=self.vault.read_fixture("monobank-token","1").reveal()
        envelope=(self.store/"monobank-token.1.json").read_bytes()
        self.assertNotIn(raw,envelope)
        self.assertNotIn(raw.decode(),json.dumps(m))
        self.assertTrue(self.vault.status("monobank-token","1")["verified"])
        self.assertFalse(self.vault.status("monobank-token","1")["live_allowed"])
    def test_explicit_versions_no_overwrite(self):
        self.generate()
        first=self.vault.read_fixture("monobank-token","1").reveal()
        with self.assertRaises(FileExistsError): self.generate()
        self.generate(version="2")
        self.assertNotEqual(first,self.vault.read_fixture("monobank-token","2").reveal())
        self.assertEqual(first,self.vault.read_fixture("monobank-token","1").reveal())
    def test_missing_no_environment_fallback(self):
        with patch.dict(os.environ,{"MONOBANK_TOKEN":"not-a-real-token"}):
            with self.assertRaises(secrets.SecretError): self.vault.read_fixture("monobank-token","1")
    def test_ciphertext_tampering_rejected(self):
        self.generate()
        p=self.store/"monobank-token.1.json"
        data=json.loads(p.read_text())
        raw=bytearray(base64.b64decode(data["ciphertext"]))
        raw[0]^=1
        data["ciphertext"]=base64.b64encode(raw).decode()
        p.write_text(json.dumps(data))
        with self.assertRaisesRegex(secrets.SecretError,"authentication failed"):
            self.vault.read_fixture("monobank-token","1")
    def test_name_version_binding(self):
        self.generate()
        p=self.store/"monobank-token.1.json"
        data=json.loads(p.read_text())
        data.update(name="hub-fixture-auth",version="2")
        dest=self.store/"hub-fixture-auth.2.json"
        dest.write_text(json.dumps(data));dest.chmod(0o600)
        with self.assertRaises(secrets.SecretError): self.vault.read_fixture("hub-fixture-auth","2")
    def test_wrong_key_rejected(self):
        self.generate()
        other=self.root/"other";other.mkdir(mode=0o700)
        otherkey=other/secrets.KEY_NAME
        secrets.create_key(otherkey)
        with self.assertRaises(secrets.SecretError):
            secrets.FixtureVault(self.store,otherkey,self.audit_path).read_fixture("monobank-token","1")
    def test_insecure_permissions_rejected(self):
        self.generate()
        p=self.store/"monobank-token.1.json";p.chmod(0o644)
        with self.assertRaises(secrets.SecretError): self.vault.read_fixture("monobank-token","1")
        self.key.chmod(0o644)
        with self.assertRaises(PermissionError): secrets.FixtureVault(self.store,self.key,self.audit_path)
    def test_symlink_rejected(self):
        self.generate()
        p=self.store/"monobank-token.1.json"
        link=self.store/"monobank-token.2.json"
        link.symlink_to(p)
        with self.assertRaises(secrets.SecretError): self.vault.read_fixture("monobank-token","2")
        with self.assertRaises(FileExistsError): self.generate(version="2")
    def test_invalid_names_and_separate_key(self):
        for name,version in (("../secret","1"),("monobank-token","../2"),("monobank-token","0"),("unknown","1")):
            with self.subTest(name=name,version=version):
                with self.assertRaises(secrets.SecretError): self.generate(name,version)
        with self.assertRaises(secrets.SecretError):
            secrets.FixtureVault(self.keys,self.key,self.audit_path)
    def test_live_blocked(self):
        with patch.dict(os.environ,{"FINANCE_UAH_LIVE":"true"}):
            with self.assertRaises(RuntimeError): self.generate()
        with self.assertRaises(secrets.SecretError): secrets.reject_live_secret_use()
    def test_nonfixture_plaintext_rejected(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        self.generate()
        p=self.store/"monobank-token.1.json"
        data=json.loads(p.read_text())
        nonce=os.urandom(12)
        data["nonce"]=base64.b64encode(nonce).decode()
        data["ciphertext"]=base64.b64encode(AESGCM(self.key.read_bytes()).encrypt(nonce,b"NOT_A_FIXTURE",secrets._aad("monobank-token","1"))).decode()
        p.write_text(json.dumps(data))
        with self.assertRaises(secrets.SecretError): self.vault.read_fixture("monobank-token","1")

    def test_nonce_sample_unique(self):
        key=os.urandom(32)
        seen=set()
        for _ in range(1000):
            nonce,ct=crypto.encrypt(key,b"fixture",b"test-domain")
            self.assertEqual(len(nonce),12)
            self.assertNotIn(nonce,seen)
            seen.add(nonce)
            self.assertEqual(crypto.decrypt(key,nonce,ct,b"test-domain"),b"fixture")

    def test_cross_domain_g8_compatibility(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        key=os.urandom(32)
        nonce=os.urandom(12)
        old=AESGCM(key).encrypt(nonce,b"old-fixture-archive",dump.AAD)
        self.assertEqual(crypto.decrypt(key,nonce,old,dump.AAD),b"old-fixture-archive")
        with self.assertRaises(InvalidTag):
            crypto.decrypt(key,nonce,old,secrets._aad("monobank-token","1"))
        with self.assertRaises(ValueError):
            dump._key(self.key)

    def test_prod_environment_and_names_blocked(self):
        self.generate()
        handle=self.vault.read_fixture("monobank-token","1")
        with patch.dict(os.environ,{"FINANCE_ENV":"prod"}):
            with self.assertRaises(secrets.SecretError): handle.reveal()
            with self.assertRaises(secrets.SecretError): self.generate(version="2")
        with self.assertRaises(secrets.SecretError):
            self.vault.read_fixture("monobank.token.prod","1")

    def test_kill_switch_denies_existing_handle(self):
        self.generate()
        handle=self.vault.read_fixture("monobank-token","1")
        kill.KillSwitch().engage("owner","fixture incident","inc1")
        with self.assertRaises(secrets.SecretError): handle.reveal()
        with self.assertRaises(secrets.SecretError): self.vault.read_fixture("monobank-token","1")
        with self.assertRaises(kill.KillSwitchActive): self.generate(version="2")

    def test_audit_read_reveal_status_and_denied(self):
        self.generate()
        handle=self.vault.read_fixture("monobank-token","1")
        raw=handle.reveal().decode()
        self.vault.status("monobank-token","1")
        with self.assertRaises(secrets.SecretError): self.vault.read_fixture("monobank-token","2")
        with closing(sqlite3.connect(self.audit_path)) as db:
            rows=db.execute("SELECT op,subject,decision,payload_json FROM risk_audit ORDER BY id").fetchall()
        self.assertEqual([(r[0],r[2]) for r in rows],[("secret.read","allow"),("secret.reveal","allow"),("secret.status","allow"),("secret.read","deny")])
        self.assertNotIn(raw,repr(rows))

    def test_redaction_in_logs_and_format(self):
        self.generate()
        handle=self.vault.read_fixture("monobank-token","1")
        value=handle.reveal().decode()
        logger=logging.getLogger("cybra.fixture.redaction")
        with self.assertLogs(logger,level="INFO") as captured:
            logger.info("secret=%s dict=%r format=%s",handle,{"secret":handle},f"{handle:>20}")
        self.assertNotIn(value," ".join(captured.output))
        self.assertIn("REDACTED",repr(handle))
        self.assertIn("REDACTED",str(handle))

    def test_redaction_in_normal_traceback(self):
        self.generate()
        handle=self.vault.read_fixture("monobank-token","1")
        value=handle.reveal().decode()
        try:
            raise RuntimeError(f"fixture error: {handle!r}")
        except RuntimeError as exc:
            rendered=traceback.format_exc()
            self.assertNotIn(value,str(exc))
            self.assertNotIn(value,rendered)
            self.assertIn("REDACTED",rendered)

    def test_missing_key_fail_closed_existing_handle(self):
        self.generate()
        handle=self.vault.read_fixture("monobank-token","1")
        self.key.unlink()
        with self.assertRaises(secrets.SecretError): handle.reveal()
        with self.assertRaises(secrets.SecretError): self.vault.status("monobank-token","1")

    def test_interrupted_version_preserves_previous(self):
        self.generate()
        first=self.vault.read_fixture("monobank-token","1").reveal()
        def interrupted(path,obj):
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,"wb") as f: f.write(b"{")
            raise OSError("simulated interrupted new version")
        with patch("finance_secrets.exclusive_json",side_effect=interrupted):
            with self.assertRaises(OSError): self.generate(version="2")
        self.assertEqual(self.vault.read_fixture("monobank-token","1").reveal(),first)
        with self.assertRaises(secrets.SecretError): self.vault.read_fixture("monobank-token","2")
        with self.assertRaises(FileExistsError): self.generate(version="2")

    def test_shared_crypto_invalid_parameters(self):
        with self.assertRaises(ValueError): crypto.encrypt(b"short",b"fixture",b"domain")
        with self.assertRaises(ValueError): crypto.encrypt(os.urandom(32),b"fixture",b"")
        with self.assertRaises(ValueError): crypto.decrypt(os.urandom(32),b"bad",b"x"*16,b"domain")

    def test_audit_unavailable_denies_release(self):
        self.generate()
        handle=self.vault.read_fixture("monobank-token","1")
        with patch("finance_audit.connect",side_effect=OSError("fixture audit unavailable")):
            with self.assertRaises(secrets.SecretError): handle.reveal()

    def test_handle_not_serializable(self):
        self.generate()
        handle=self.vault.read_fixture("monobank-token","1")
        with self.assertRaises(TypeError): pickle.dumps(handle)
        with self.assertRaises(TypeError): json.dumps(handle)

if __name__=="__main__": unittest.main()

