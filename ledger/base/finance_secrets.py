"""G3 encrypted fixture vault. No actual bank credentials or production adapter."""
import base64
from contextlib import closing
import json
import os
import re
from pathlib import Path
import finance_crypto
import finance_audit
import finance_gates
import finance_kill_switch as kill
from finance_kill_switch import private_dir,read_private,exclusive_json,sync_dir

NAMES=frozenset({"monobank-token","webhook-fixture-key","hub-fixture-auth"})
VERSION=re.compile(r"[1-9][0-9]{0,8}")
KEY_NAME="finance-fixture-vault.key"

class SecretError(RuntimeError):
    pass

def guard():
    finance_gates.assert_sandbox_only()
    if os.environ.get("FINANCE_ENV","sandbox")!="sandbox":
        raise SecretError("non-sandbox environment rejected")
    kill.require_mutation("secret.access")

def _path(root,name,version):
    if not isinstance(name,str) or name not in NAMES or not isinstance(version,str) or not VERSION.fullmatch(version):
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

class Secret:
    """Redacted handle, not a plaintext cache. Explicit reveal rechecks control and audit.
    This is not a security boundary against other code running under the same UID.
    """
    __slots__=("_vault","_name","_version")
    def __init__(self,vault,name,version):
        self._vault=vault
        self._name=name
        self._version=version
    def __repr__(self): return "<Secret:REDACTED>"
    __str__=__repr__
    def __format__(self,spec): return "<Secret:REDACTED>"
    def __reduce_ex__(self,protocol): raise TypeError("secret serialization blocked")
    def reveal(self):
        return self._vault._read(self._name,self._version,operation="secret.reveal")

class FixtureVault:
    """Explicit per-secret versions. No implicit activation, old-key fallback or plaintext cache.
    Audit path must be an owner-private risk-sandbox.sqlite DB.
    """
    def __init__(self,root,key_file,audit_path):
        guard()
        self.root=private_dir(Path(root))
        self.key_file=Path(key_file)
        self.audit_path=Path(audit_path)
        if self.key_file.parent.resolve()==self.root:
            raise SecretError("key and ciphertext directories must be separate")
        _key(self.key_file)
        with closing(finance_audit.connect(self.audit_path)): pass

    def _audit(self,operation,name,version,decision,code):
        # Only fixed metadata, not arbitrary caller input, exception text or secret bytes.
        with closing(finance_audit.connect(self.audit_path)) as db:
            with db:
                finance_audit.append(db,operation,name+":"+version,decision,code,
                                     payload={"reader":"fixture-vault","environment":"sandbox"})

    def generate(self,name,version):
        guard()
        private_dir(self.root)
        p=_path(self.root,name,version)
        plaintext=b"CYBRA_FIXTURE_ONLY_"+os.urandom(32).hex().encode()
        nonce,ciphertext=finance_crypto.encrypt(_key(self.key_file),plaintext,_aad(name,version))
        envelope={"schema":1,"mode":"fixture-only","name":name,"version":version,
                  "nonce":base64.b64encode(nonce).decode(),
                  "ciphertext":base64.b64encode(ciphertext).decode()}
        # An interrupted exclusive create can leave a partial *new* version.
        # It is never selected implicitly, and older versions are unchanged.
        exclusive_json(p,envelope)
        return {"name":name,"version":version,"mode":"fixture-only","created":True}

    def _read(self,name,version,*,operation):
        p=_path(self.root,name,version)
        try:
            guard()
            private_dir(self.root)
            data=json.loads(read_private(p,8192))
            if set(data)!={"schema","mode","name","version","nonce","ciphertext"} or data["schema"]!=1 or data["mode"]!="fixture-only" or data["name"]!=name or data["version"]!=version:
                raise SecretError("invalid fixture envelope")
            plaintext=finance_crypto.decrypt(_key(self.key_file),_decode(data["nonce"]),_decode(data["ciphertext"]),_aad(name,version))
            if not re.fullmatch(rb"CYBRA_FIXTURE_ONLY_[0-9a-f]{64}",plaintext):
                raise SecretError("nonfixture value rejected")
            guard()
            self._audit(operation,name,version,"allow","FIXTURE_ACCESS")
            guard()
            return plaintext
        except Exception:
            try: self._audit(operation,name,version,"deny","FIXTURE_ACCESS_DENIED")
            except Exception: pass
            raise SecretError("fixture unavailable or authentication failed") from None

    def read_fixture(self,name,version):
        self._read(name,version,operation="secret.read")
        return Secret(self,name,version)

    def status(self,name,version):
        self._read(name,version,operation="secret.status")
        return {"name":name,"version":version,"mode":"fixture-only","verified":True,"live_allowed":False}

def reject_live_secret_use():
    raise SecretError("production vault and credential provisioning are not implemented")
