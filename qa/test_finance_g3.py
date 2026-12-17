"""G3 fixture vault verification. No real credentials or network."""
import base64
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ledger/base"))
import finance_secrets as secrets

class G3Tests(unittest.TestCase):
    def setUp(self):
        env=patch.dict(os.environ,{"FINANCE_UAH_LIVE":"false","FINANCE_BSC_LIVE":"false"})
        env.start(); self.addCleanup(env.stop)
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        self.keys=self.root/"keys"; self.keys.mkdir(mode=0o700)
        self.store=self.root/"cipher"; self.store.mkdir(mode=0o700)
        self.key=self.keys/secrets.KEY_NAME
        secrets.create_key(self.key)
        self.vault=secrets.FixtureVault(self.store,self.key)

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
        raw=self.vault.read_fixture("monobank-token","1")
        envelope=(self.store/"monobank-token.1.json").read_bytes()
        self.assertNotIn(raw,envelope)
        self.assertNotIn(raw.decode(),json.dumps(m))
        self.assertTrue(self.vault.status("monobank-token","1")["verified"])
        self.assertFalse(self.vault.status("monobank-token","1")["live_allowed"])
    def test_explicit_versions_no_overwrite(self):
        self.generate()
        first=self.vault.read_fixture("monobank-token","1")
        with self.assertRaises(FileExistsError): self.generate()
        self.generate(version="2")
        self.assertNotEqual(first,self.vault.read_fixture("monobank-token","2"))
        self.assertEqual(first,self.vault.read_fixture("monobank-token","1"))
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
            secrets.FixtureVault(self.store,otherkey).read_fixture("monobank-token","1")
    def test_insecure_permissions_rejected(self):
        self.generate()
        p=self.store/"monobank-token.1.json";p.chmod(0o644)
        with self.assertRaises(secrets.SecretError): self.vault.read_fixture("monobank-token","1")
        self.key.chmod(0o644)
        with self.assertRaises(PermissionError): secrets.FixtureVault(self.store,self.key)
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
            secrets.FixtureVault(self.keys,self.key)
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

if __name__=="__main__": unittest.main()
