"""Encrypted LOCAL sandbox SQLite snapshots; existing Action Smart Dump stays unchanged.
No live financial records or keys uploaded. Consistent per DB, not a cross-DB transaction.
"""
import base64
import hashlib
import json
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
import finance_crypto
from finance_kill_switch import private_dir,read_private,exclusive_json,sync_dir
import finance_gates

AAD=b"CYBRA:finance-sandbox-dump:v1"
TABLES={"idem.sqlite":{"mono_operations","mono_invoice_ids","mono_create_intents","mono_escalation_events"},
        "risk.sqlite":{"risk_accounts","risk_provider_bindings","risk_limits","risk_rules","risk_blacklist","risk_intents","risk_audit","risk_events","risk_reviews","risk_delivery"}}
MAX=16*1024*1024

def _verify(path,name):
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()!=("ok",) or db.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("SQLite integrity failed")
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if {t for t in tables if not t.startswith("sqlite_")}!=TABLES[name]:
            raise ValueError("snapshot schema differs from sandbox allowlist")
        if name=="risk.sqlite":
            triggers={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
            if not {"risk_audit_no_update","risk_audit_no_delete"}<=triggers:
                raise ValueError("audit triggers missing")
    return True

def _key(path):
    if Path(path).name=='finance-fixture-vault.key': raise ValueError('separate snapshot key required')
    key=read_private(Path(path),32)
    if len(key)!=32: raise ValueError("32-byte private snapshot key required")
    return key

def create_snapshot(dest,key_file,idem_db,risk_db):
    finance_gates.assert_sandbox_only()
    dest=Path(dest)
    private_dir(dest.parent)
    if dest.suffix!=".json" or dest.exists(): raise ValueError("new archive path required")
    key=_key(key_file)
    files={}
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix=".snap-") as t:
        for name,src in (("idem.sqlite",idem_db),("risk.sqlite",risk_db)):
            path=Path(t)/name
            if src.in_transaction: raise ValueError("commit source transaction before snapshot")
            with closing(sqlite3.connect(path)) as target:
                src.backup(target)
            _verify(path,name)
            raw=path.read_bytes()
            if len(raw)>MAX: raise ValueError("snapshot exceeds sandbox size limit")
            files[name]={"sha256":hashlib.sha256(raw).hexdigest(),"data":base64.b64encode(raw).decode()}
    raw=json.dumps({"schema":1,"mode":"sandbox","files":files},sort_keys=True,separators=(",",":")).encode()
    nonce,ciphertext=finance_crypto.encrypt(key,raw,AAD)
    envelope={"v":1,"nonce":base64.b64encode(nonce).decode(),"ciphertext":base64.b64encode(ciphertext).decode()}
    digest=exclusive_json(dest,envelope)
    verify_snapshot(dest,key_file)
    return {"sha256":digest,"files":2,"mode":"sandbox","remote_uploaded":False}

def _decode(path,key_file):
    envelope=json.loads(read_private(Path(path),64*1024*1024))
    if set(envelope)!={"v","nonce","ciphertext"} or envelope["v"]!=1: raise ValueError("invalid envelope")
    raw=finance_crypto.decrypt(_key(key_file),base64.b64decode(envelope["nonce"],validate=True),base64.b64decode(envelope["ciphertext"],validate=True),AAD)
    payload=json.loads(raw)
    if payload.get("schema")!=1 or payload.get("mode")!="sandbox" or set(payload.get("files",{}))!=set(TABLES):
        raise ValueError("invalid snapshot")
    files={}
    for name,item in payload["files"].items():
        b=base64.b64decode(item["data"],validate=True)
        if len(b)>MAX or hashlib.sha256(b).hexdigest()!=item["sha256"]: raise ValueError("snapshot checksum mismatch")
        files[name]=b
    return files

def _write_db(path,data):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(data); f.flush(); os.fsync(f.fileno())

def verify_snapshot(path,key_file):
    files=_decode(path,key_file)
    with tempfile.TemporaryDirectory(dir=Path(path).parent,prefix=".verify-") as t:
        for name,data in files.items():
            p=Path(t)/name; _write_db(p,data); _verify(p,name)
    return {"verified":True,"files":len(files),"mode":"sandbox"}

def restore_isolated(path,key_file,dest):
    verify_snapshot(path,key_file)
    files=_decode(path,key_file)
    dest=Path(dest)
    private_dir(dest.parent)
    dest.mkdir(mode=0o700,exist_ok=False)
    for name,data in files.items():
        p=dest/name; _write_db(p,data); _verify(p,name)
    sync_dir(dest)
    return {"restored":len(files),"activated":False,"mode":"sandbox"}
