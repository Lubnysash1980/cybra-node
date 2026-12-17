"""G3 local encrypted fixture vault. No real bank keys, tokens or live adapter."""
import base64
import hashlib
import json
import os
import re
import stat
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import finance_gates
from finance_kill_switch import private_dir,read_private,exclusive_json,sync_dir

NAMES=frozenset({"monobank-token","webhook-fixture-key","hub-fixture-auth"})
VERSION=re.compile(r"[1-9][0-9]{0,8}")
KEY_NAME="finance-fixture-vault.key"

class SecretError(RuntimeError):
    pass

def guard():
    finance_gates.assert_sandbox_only()

def _path(root,name,version):
    if name not in NAMES or not isinstance(version,str) or not VERSION.fullmatch(version):
        raise SecretError("invalid fixture secret identifier")
    return root/(name+"."+version+".json")

def _aad(name,version):
    return ("CYBRA:finance-fixture-vault:v1:"+name+":"+version).encode()

def _key(path):
    if path.name!=KEY_NAME: raise SecretError("dedicated fixture vault key required")
    private_dir(path.parent)
    key=read_private(path,32)
    if len(key)!=32: raise SecretError("invalid fixture key")
    return key

def create_key(path):
    """Explicit initialization, never overwrite or reuse a different key."""
    guard()
    p=Path(path)
    if p.name!=KEY_NAME: raise SecretError("dedicated fixture vault key required")
    private_dir(p.parent)
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(os.urandom(32));f.flush();os.fsync(f.fileno())
    sync_dir(p.parent)
    return {"created":True,"mode":"fixture-only"}

def _decode(value):
    if not isinstance(value,str): raise SecretError("invalid envelope")
    return base64.b64decode(value,validate=True)

class FixtureVault:
    """Versioned fixture-only AES-GCM envelopes; no ambient env token fallback.
    Separate owner-private directories for key and ciphertext. Rotation is explicit
    version creation; no automatic activation, revocation or fallback.
    """
    def __init__(self,root,key_file):
        guard()
        self.root=private_dir(Path(root))
        self.key_file=Path(key_file)
        if self.key_file.parent.resolve()==self.root:
            raise SecretError("key and ciphertext directories must be separate")
        _key(self.key_file)

    def generate(self,name,version):
        guard()
        p=_path(self.root,name,version)
        # No caller-supplied secret, real PSP credential, stdin or env import.
        plaintext=b"CYBRA_FIXTURE_ONLY_"+os.urandom(32).hex().encode()
        nonce=os.urandom(12)
        ciphertext=AESGCM(_key(self.key_file)).encrypt(nonce,plaintext,_aad(name,version))
        envelope={"schema":1,"mode":"fixture-only","name":name,"version":version,
                  "nonce":base64.b64encode(nonce).decode(),
                  "ciphertext":base64.b64encode(ciphertext).decode()}
        exclusive_json(p,envelope)
        return {"name":name,"version":version,"mode":"fixture-only","created":True}

    def read_fixture(self,name,version):
        guard()
        p=_path(self.root,name,version)
        try:
            data=json.loads(read_private(p,8192))
            if set(data)!={"schema","mode","name","version","nonce","ciphertext"} or data["schema"]!=1 or data["mode"]!="fixture-only" or data["name"]!=name or data["version"]!=version:
                raise SecretError("invalid fixture envelope")
            nonce=_decode(data["nonce"])
            if len(nonce)!=12: raise SecretError("invalid fixture nonce")
            plaintext=AESGCM(_key(self.key_file)).decrypt(nonce,_decode(data["ciphertext"]),_aad(name,version))
            if not re.fullmatch(rb"CYBRA_FIXTURE_ONLY_[0-9a-f]{64}",plaintext):
                raise SecretError("nonfixture value rejected")
            return plaintext
        except Exception:
            # Never expose contents, key, filesystem paths or cryptographic exception details.
            raise SecretError("fixture unavailable or authentication failed") from None

    def status(self,name,version):
        """Metadata only; proves decryptability without returning the secret."""
        self.read_fixture(name,version)
        return {"name":name,"version":version,"mode":"fixture-only","verified":True,"live_allowed":False}

def reject_live_secret_use():
    raise SecretError("production vault and credential provisioning are not implemented")
