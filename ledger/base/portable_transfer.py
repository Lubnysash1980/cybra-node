#!/usr/bin/env python3
"""Portable CYBRA data Ledger. No wallet secrets, signing, network or payments."""
import argparse, getpass, hashlib, json, os, re, secrets, sqlite3, stat, subprocess, sys, tempfile, warnings, base64, zipfile
from pathlib import Path
from contextlib import closing
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

BASE_HEAD="ed5fa241bd9a68bf7740f3943dd7c3839d39d255"
BASE_TREE="b946e6206aa7fe4415a5d55b90614feb34a19566"
TARGETS=("device","sd","usb","cloud","pool")
MAGIC=b"CYBRA_PORTABLE_LEDGER_V1\x00"
MAX_DB=64*1024*1024
MAX_ARCHIVE=MAX_DB+128
NAME=re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}\Z")
HEX=re.compile(r"[a-f0-9]{64}\Z")

def require(value,message):
    if not value: raise ValueError(message)

def hash_bytes(b): return hashlib.sha256(b).hexdigest()

def private_dir(p):
    p=Path(p)
    require(not p.is_symlink(),"private directory symbolic link")
    p.mkdir(mode=0o700,parents=False,exist_ok=True)
    st=p.stat()
    require(p.is_dir() and st.st_uid==os.getuid() and not st.st_mode&0o077,"private directory must be owned with mode 0700")
    return p.resolve(strict=True)

def target_root(p):
    p=Path(p).expanduser()
    require(p.is_dir() and not p.is_symlink(),"select an existing accessible canonical directory (resolve Android storage link first)")
    return p.resolve(strict=True)

def read_regular(p,maximum):
    p=Path(p)
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        info=os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_size<=maximum,"not a bounded regular file")
        with os.fdopen(fd,"rb",closefd=False) as f:
            data=f.read(maximum+1)
        require(len(data)==info.st_size and len(data)<=maximum,"file changed or too large")
        return data
    finally:os.close(fd)

def write_exclusive(p,data):
    fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(data);f.flush();os.fsync(f.fileno())

def key_for(password,salt):
    require(isinstance(password,str) and 12<=len(password)<=256,"use 12–256 character local recovery passphrase")
    return Scrypt(salt=salt,length=32,n=2**15,r=8,p=1).derive(password.encode("utf-8"))

def encrypt(data,password):
    require(0<len(data)<=MAX_DB,"database size invalid")
    salt=secrets.token_bytes(16);nonce=secrets.token_bytes(12)
    header=MAGIC+salt+nonce
    return header+AESGCM(key_for(password,salt)).encrypt(nonce,data,header)

def decrypt(blob,password):
    require(blob.startswith(MAGIC) and len(MAGIC)+16+12+16<len(blob)<=MAX_ARCHIVE,"archive envelope invalid")
    n=len(MAGIC);salt=blob[n:n+16];nonce=blob[n+16:n+28];header=blob[:n+28]
    data=AESGCM(key_for(password,salt)).decrypt(nonce,blob[n+28:],header)
    require(0<len(data)<=MAX_DB,"archive payload invalid")
    return data

def package(root,name,target,blob):
    require(target in TARGETS and NAME.fullmatch(name),"invalid target or package name")
    root=target_root(root);out=root/name
    # mkdir + O_EXCL is usable on FAT/exFAT and refuses overwrite. READY is
    # written only after byte readback. A crash leaves an invalid incomplete
    # package; never silently deletes or overwrites anything on removable media.
    out.mkdir(mode=0o700)
    write_exclusive(out/"ledger.cybra",blob)
    h=hash_bytes(blob)
    require(hash_bytes(read_regular(out/"ledger.cybra",MAX_ARCHIVE))==h,"encrypted media readback failed")
    record={"format":1,"scope":"CYBRA encrypted SQLite journal data only","target_label":target,"sha256":h,"bytes":len(blob),"financial_posting":False,"wallet_key_backup":False}
    write_exclusive(out/"READY.json",(json.dumps(record,sort_keys=True)+"\n").encode())
    require(load_package(out,h)[0]==blob,"package readback failed")
    return {"status":"PORTABLE_PACKAGE_READY","path":str(out),"target_label":target,"sha256":h,"bytes":len(blob),"physical_media_identity_verified":False,"financial_posting":False}

def load_package(path,expected):
    require(isinstance(expected,str) and HEX.fullmatch(expected),"exact external SHA-256 checkpoint required")
    path=Path(path).expanduser()
    require(path.is_dir() and not path.is_symlink(),"invalid package path")
    marker=json.loads(read_regular(path/"READY.json",4096))
    keys={"format","scope","target_label","sha256","bytes","financial_posting","wallet_key_backup"}
    require(type(marker) is dict and set(marker)==keys and type(marker["format"]) is int and marker["format"]==1 and marker["scope"]=="CYBRA encrypted SQLite journal data only" and marker["target_label"] in TARGETS and marker["sha256"]==expected and marker["financial_posting"] is False and marker["wallet_key_backup"] is False,"missing/invalid READY or mismatched checkpoint")
    blob=read_regular(path/"ledger.cybra",MAX_ARCHIVE)
    require(type(marker["bytes"]) is int and marker["bytes"]==len(blob) and hash_bytes(blob)==expected,"archive bytes mismatch")
    return blob,marker

def verify_sqlite(base,path):
    # Independent mapped verifier, current pristine source only.
    result=base.verify(path)
    require(result.get("status")=="verified","Ledger journal integrity failure")
    with closing(sqlite3.connect(":memory:")) as expected:
        expected.executescript(base.schema)
        basic=base.schema_objects(expected)
        expected.executescript(base.contract_schema)
        extended=base.schema_objects(expected)
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True)) as db:
        require(base.schema_objects(db) in (basic,extended),"unsupported Ledger schema or additional tables")

def initialize(base,path):
    with closing(base.connect(path)) as db:
        base.initialize(db)
        # The new ledger is an empty local database, not a financial account.
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    verify_sqlite(base,path)

def snapshot(base,source,destination):
    src=Path(source)
    require(src.is_file() and not src.is_symlink(),"explicit local SQLite source required")
    require(src.stat().st_size<=MAX_DB,"source too large")
    with closing(sqlite3.connect(src.resolve().as_uri()+"?mode=ro",uri=True,timeout=10)) as original:
        with closing(sqlite3.connect(destination,timeout=10)) as dest:
            original.backup(dest);dest.commit()
    verify_sqlite(base,destination)

def private_plaintext(base,blob,password,work):
    data=decrypt(blob,password)
    # Never decrypt to removable/cloud/pool directories. Only the owner
    # private working directory; fresh temp cleaned on both success/failure.
    with tempfile.TemporaryDirectory(prefix="verify-",dir=work) as d:
        db=Path(d)/"ledger.sqlite3";write_exclusive(db,data)
        verify_sqlite(base,db)
    return data

def init_or_seal(base,work,root,name,target,password,source=None):
    with tempfile.TemporaryDirectory(prefix="create-",dir=work) as d:
        db=Path(d)/"ledger.sqlite3"
        if source is None:initialize(base,db)
        else:snapshot(base,source,db)
        blob=encrypt(read_regular(db,MAX_DB),password)
        private_plaintext(base,blob,password,work)
        return package(root,name,target,blob)

def verify_package(base,work,path,expected,password):
    blob,marker=load_package(path,expected)
    private_plaintext(base,blob,password,work)
    return {"status":"PORTABLE_VERIFY_PASS","sha256":expected,"target_label_recorded":marker["target_label"],"financial_posting":False,"physical_media_identity_verified":False}

def replicate(base,work,source,expected,root,name,target,password):
    blob,_=load_package(source,expected)
    private_plaintext(base,blob,password,work)
    return package(root,name,target,blob)

def restore(base,work,source,expected,name,password):
    require(NAME.fullmatch(name),"invalid restore name")
    blob,_=load_package(source,expected)
    data=private_plaintext(base,blob,password,work)
    output=work/name;output.mkdir(mode=0o700)
    db=output/"ledger.sqlite3";write_exclusive(db,data)
    verify_sqlite(base,db);require(read_regular(db,MAX_DB)==data,"restore readback mismatch")
    return {"status":"PORTABLE_RESTORE_PASS","path":str(db),"source_sha256":expected,"sqlite_sha256":hash_bytes(data),"financial_posting":False,"live_database_modified":False}

# These two exact source blobs from PR86 were independently compared against
# GitHub. Their SHA-256 values are pinned; no dynamic download/import.
EMBEDDED_BASE = [('ledger_db.py', 'e736a84e7e34befef1dfc27685051b07eae8691f6eba0cc97e599e6a256e10fe', 'IyEvdXNyL2Jpbi9lbnYgcHl0aG9uMwoiIiJDWUJSQSBMZWRnZXIgVjEgbG9jYWwgZHVyYWJsZSBkYXRhYmFzZS4gTm8gbmV0d29yayBvciBwYXltZW50IGV4ZWN1dGlvbi4iIiIKaW1wb3J0IGFyZ3BhcnNlCmZyb20gY29udGV4dGxpYiBpbXBvcnQgY2xvc2luZwppbXBvcnQgaGFzaGxpYgppbXBvcnQganNvbgppbXBvcnQgc3FsaXRlMwppbXBvcnQgc3lzCmltcG9ydCB0aW1lCmZyb20gcGF0aGxpYiBpbXBvcnQgUGF0aAoKU0NIRU1BID0gIiIiCkNSRUFURSBUQUJMRSBJRiBOT1QgRVhJU1RTIGFjY291bnRzICgKICBhY2NvdW50X2lkIFRFWFQgUFJJTUFSWSBLRVkgTk9UIE5VTEwgQ0hFQ0sobGVuZ3RoKGFjY291bnRfaWQpPjApLAogIGN1cnJlbmN5IFRFWFQgTk9UIE5VTEwgQ0hFQ0sobGVuZ3RoKGN1cnJlbmN5KT4wKSwKICBjcmVhdGVkX2F0IFRFWFQgTk9UIE5VTEwgREVGQVVMVCBDVVJSRU5UX1RJTUVTVEFNUAopOwpDUkVBVEUgVEFCTEUgSUYgTk9UIEVYSVNUUyBlbnRyaWVzICgKICBlbnRyeV9pZCBURVhUIFBSSU1BUlkgS0VZIE5PVCBOVUxMIENIRUNLKGxlbmd0aChlbnRyeV9pZCk+MCksCiAgYWNjb3VudF9pZCBURVhUIE5PVCBOVUxMIFJFRkVSRU5DRVMgYWNjb3VudHMoYWNjb3VudF9pZCksCiAgYW1vdW50X21pbm9yIElOVEVHRVIgTk9UIE5VTEwgQ0hFQ0soYW1vdW50X21pbm9yICE9IDApLAogIGV2ZW50X2lkIFRFWFQgTk9UIE5VTEwgQ0hFQ0sobGVuZ3RoKGV2ZW50X2lkKT4wKSwKICBjcmVhdGVkX2F0IFRFWFQgTk9UIE5VTEwgREVGQVVMVCBDVVJSRU5UX1RJTUVTVEFNUAopOwpDUkVBVEUgSU5ERVggSUYgTk9UIEVYSVNUUyBlbnRyaWVzX2FjY291bnQgT04gZW50cmllcyhhY2NvdW50X2lkKTsKQ1JFQVRFIElOREVYIElGIE5PVCBFWElTVFMgZW50cmllc19ldmVudCBPTiBlbnRyaWVzKGV2ZW50X2lkKTsKQ1JFQVRFIFRBQkxFIElGIE5PVCBFWElTVFMgZXZlbnRzICgKICBldmVudF9pZCBURVhUIFBSSU1BUlkgS0VZLAogIGRpZ2VzdCBURVhUIE5PVCBOVUxMLAogIGNyZWF0ZWRfYXQgVEVYVCBOT1QgTlVMTCBERUZBVUxUIENVUlJFTlRfVElNRVNUQU1QCik7CiIiIgoKZGVmIGNvbm5lY3QocGF0aCk6CiAgICBwID0gUGF0aChwYXRoKQogICAgaWYgbm90IHAucGFyZW50LmlzX2RpcigpOgogICAgICAgIHJhaXNlIFZhbHVlRXJyb3IoIkRhdGFiYXNlIHBhcmVudCBkaXJlY3RvcnkgZG9lcyBub3QgZXhpc3QiKQogICAgZGIgPSBzcWxpdGUzLmNvbm5lY3Qoc3RyKHApLCB0aW1lb3V0PTIwKQogICAgdHJ5OgogICAgICAgIGRiLmV4ZWN1dGUoIlBSQUdNQSBmb3JlaWduX2tleXM9T04iKQogICAgICAgIGRiLmV4ZWN1dGUoIlBSQUdNQSBidXN5X3RpbWVvdXQ9MjAwMDAiKQogICAgICAgIGRlYWRsaW5lID0gdGltZS5tb25vdG9uaWMoKSArIDIwCiAgICAgICAgIyBDb25jdXJyZW50IGZpcnN0LW9wZW4gbWF5IHJldHVybiBTUUxJVEVfQlVTWSBpbW1lZGlhdGVseSB3aGVuCiAgICAgICAgIyBuZWdvdGlhdGluZyB0aGUgcGVyc2lzdGVudCBXQUwgam91cm5hbCBtb2RlLgogICAgICAgIHdoaWxlIFRydWU6CiAgICAgICAgICAgIHRyeToKICAgICAgICAgICAgICAgIG1vZGUgPSBkYi5leGVjdXRlKCJQUkFHTUEgam91cm5hbF9tb2RlIikuZmV0Y2hvbmUoKVswXQogICAgICAgICAgICAgICAgaWYgbW9kZS5sb3dlcigpID09ICJ3YWwiOgogICAgICAgICAgICAgICAgICAgIGJyZWFrCiAgICAgICAgICAgICAgICBpZiBkYi5leGVjdXRlKCJQUkFHTUEgam91cm5hbF9tb2RlPVdBTCIpLmZldGNob25lKClbMF0ubG93ZXIoKSA9PSAid2FsIjoKICAgICAgICAgICAgICAgICAgICBicmVhawogICAgICAgICAgICAgICAgcmFpc2Ugc3FsaXRlMy5PcGVyYXRpb25hbEVycm9yKCJXQUwgam91cm5hbCBtb2RlIHVuYXZhaWxhYmxlIikKICAgICAgICAgICAgZXhjZXB0IHNxbGl0ZTMuT3BlcmF0aW9uYWxFcnJvciBhcyBleGM6CiAgICAgICAgICAgICAgICBjb2RlID0gZ2V0YXR0cihleGMsICJzcWxpdGVfZXJyb3Jjb2RlIiwgMCkgJiAyNTUKICAgICAgICAgICAgICAgIGlmIGNvZGUgbm90IGluIChzcWxpdGUzLlNRTElURV9CVVNZLCBzcWxpdGUzLlNRTElURV9MT0NLRUQpIG9yIHRpbWUubW9ub3RvbmljKCkgPj0gZGVhZGxpbmU6CiAgICAgICAgICAgICAgICAgICAgcmFpc2UKICAgICAgICAgICAgICAgIHRpbWUuc2xlZXAoMC4wNSkKICAgICAgICByZXR1cm4gZGIKICAgIGV4Y2VwdCBCYXNlRXhjZXB0aW9uOgogICAgICAgIGRiLmNsb3NlKCkKICAgICAgICByYWlzZQoKIyBPcHRpb25hbCBhZGRpdGl2ZSB2MSBzZXJ2aWNlIHRhYmxlczogYmFzZSB2MSBkYXRhYmFzZXMgcmVtYWluIHZhbGlkLgojIE9ubHkgdGhlc2UgZXhhY3QgZGVmaW5pdGlvbnMgYXJlIHBlcm1pdHRlZCBieSB0aGUgYmFzZSBzY2hlbWEgaW50ZWdyaXR5IGdhdGUuCkNPTlRSQUNUX1NDSEVNQSA9ICIiIgpDUkVBVEUgVEFCTEUgSUYgTk9UIEVYSVNUUyBlc2Nyb3dfaG9sZHMgKAogIGhvbGRfaWQgVEVYVCBQUklNQVJZIEtFWSBOT1QgTlVMTCwKICBwYXllcl9pZCBURVhUIE5PVCBOVUxMIFJFRkVSRU5DRVMgYWNjb3VudHMoYWNjb3VudF9pZCksCiAgYmVuZWZpY2lhcnlfaWQgVEVYVCBOT1QgTlVMTCBSRUZFUkVOQ0VTIGFjY291bnRzKGFjY291bnRfaWQpLAogIGVzY3Jvd19hY2NvdW50IFRFWFQgTk9UIE5VTEwgVU5JUVVFIFJFRkVSRU5DRVMgYWNjb3VudHMoYWNjb3VudF9pZCksCiAgYW1vdW50X21pbm9yIElOVEVHRVIgTk9UIE5VTEwgQ0hFQ0soYW1vdW50X21pbm9yID4gMCksCiAgY3VycmVuY3kgVEVYVCBOT1QgTlVMTCwKICBleHBpcmVzX2F0IElOVEVHRVIgTk9UIE5VTEwsCiAgc3RhdHVzIFRFWFQgTk9UIE5VTEwgQ0hFQ0soc3RhdHVzIElOICgnaGVsZCcsJ3JlbGVhc2VkJywncmVmdW5kZWQnKSkKKTsKQ1JFQVRFIFRBQkxFIElGIE5PVCBFWElTVFMgYmFua19tb2NrX3BheW1lbnRzICgKICBwYXltZW50X2lkIFRFWFQgUFJJTUFSWSBLRVkgTk9UIE5VTEwsCiAgZGlyZWN0aW9uIFRFWFQgTk9UIE5VTEwgQ0hFQ0soZGlyZWN0aW9uIElOICgnaW5ib3VuZCcsJ291dGJvdW5kJykpLAogIGFjY291bnRfaWQgVEVYVCBOT1QgTlVMTCBSRUZFUkVOQ0VTIGFjY291bnRzKGFjY291bnRfaWQpLAogIGFtb3VudF9taW5vciBJTlRFR0VSIE5PVCBOVUxMIENIRUNLKGFtb3VudF9taW5vciA+IDApLAogIGN1cnJlbmN5IFRFWFQgTk9UIE5VTEwsCiAgc3RhdHVzIFRFWFQgTk9UIE5VTEwgQ0hFQ0soc3RhdHVzIElOICgncGVuZGluZycsJ2NvbmZpcm1lZCcsJ3JlamVjdGVkJykpLAogIHdlYmhvb2tfaWQgVEVYVCBVTklRVUUKKTsKQ1JFQVRFIFRBQkxFIElGIE5PVCBFWElTVFMgcXJfaW50ZW50cyAoCiAgaW50ZW50X2lkIFRFWFQgUFJJTUFSWSBLRVkgTk9UIE5VTEwsCiAgYWNjb3VudF9pZCBURVhUIE5PVCBOVUxMIFJFRkVSRU5DRVMgYWNjb3VudHMoYWNjb3VudF9pZCksCiAgYW1vdW50X21pbm9yIElOVEVHRVIgTk9UIE5VTEwgQ0hFQ0soYW1vdW50X21pbm9yID4gMCksCiAgY3VycmVuY3kgVEVYVCBOT1QgTlVMTCwKICBwYXlsb2FkIFRFWFQgTk9UIE5VTEwsCiAgc3RhdHVzIFRFWFQgTk9UIE5VTEwgQ0hFQ0soc3RhdHVzIElOICgncGVuZGluZycsJ2NvbmZpcm1lZCcpKSwKICBwYXltZW50X2lkIFRFWFQgVU5JUVVFIFJFRkVSRU5DRVMgYmFua19tb2NrX3BheW1lbnRzKHBheW1lbnRfaWQpCik7CiIiIgoKU0NIRU1BX1ZFUlNJT04gPSAxClNDSEVNQV9PQkpFQ1RTID0geyJhY2NvdW50cyIsICJlbnRyaWVzIiwgImV2ZW50cyIsICJlbnRyaWVzX2FjY291bnQiLCAiZW50cmllc19ldmVudCJ9CgpkZWYgX3NjaGVtYV9vYmplY3RzKGRiKToKICAgIHJldHVybiB7bmFtZTogKGtpbmQsICIgIi5qb2luKHNxbC5zcGxpdCgpKSkKICAgICAgICAgICAgZm9yIG5hbWUsIGtpbmQsIHNxbCBpbiBkYi5leGVjdXRlKAogICAgICAgICAgICAgICAgIlNFTEVDVCBuYW1lLHR5cGUsc3FsIEZST00gc3FsaXRlX21hc3RlciBXSEVSRSBuYW1lIE5PVCBMSUtFICdzcWxpdGVfJScgQU5EIHNxbCBJUyBOT1QgTlVMTCIpfQoKZGVmIGluaXRpYWxpemUoZGIpOgogICAgIiIiQXRvbWljLCByZXBlYXRhYmxlIGluaXRpYWxpemF0aW9uOyByZWZ1c2UgaW5jb21wbGV0ZSBvciBpbmNvbXBhdGlibGUgc3RhdGUuIiIiCiAgICB3aXRoIGNsb3Npbmcoc3FsaXRlMy5jb25uZWN0KCI6bWVtb3J5OiIpKSBhcyBleHBlY3RlZDoKICAgICAgICBleHBlY3RlZC5leGVjdXRlc2NyaXB0KFNDSEVNQSkKICAgICAgICBjb250cmFjdCA9IF9zY2hlbWFfb2JqZWN0cyhleHBlY3RlZCkKICAgICAgICBleHBlY3RlZC5leGVjdXRlc2NyaXB0KENPTlRSQUNUX1NDSEVNQSkKICAgICAgICBleHRlbmRlZF9jb250cmFjdCA9IF9zY2hlbWFfb2JqZWN0cyhleHBlY3RlZCkKICAgIGRiLmV4ZWN1dGUoIkJFR0lOIElNTUVESUFURSIpCiAgICB0cnk6CiAgICAgICAgdmVyc2lvbiA9IGRiLmV4ZWN1dGUoIlBSQUdNQSB1c2VyX3ZlcnNpb24iKS5mZXRjaG9uZSgpWzBdCiAgICAgICAgaWYgdmVyc2lvbiBub3QgaW4gKDAsIFNDSEVNQV9WRVJTSU9OKToKICAgICAgICAgICAgcmFpc2UgVmFsdWVFcnJvcigiVW5zdXBwb3J0ZWQgTGVkZ2VyIHNjaGVtYSB2ZXJzaW9uIikKICAgICAgICBhY3R1YWwgPSBfc2NoZW1hX29iamVjdHMoZGIpCiAgICAgICAgaWYgbm90IGFjdHVhbCBhbmQgdmVyc2lvbiA9PSAwOgogICAgICAgICAgICBmb3Igc3RhdGVtZW50IGluIFNDSEVNQS5zcGxpdCgiOyIpOgogICAgICAgICAgICAgICAgaWYgc3RhdGVtZW50LnN0cmlwKCk6CiAgICAgICAgICAgICAgICAgICAgZGIuZXhlY3V0ZShzdGF0ZW1lbnQpCiAgICAgICAgZWxpZiBhY3R1YWwgIT0gY29udHJhY3QgYW5kIGFjdHVhbCAhPSBleHRlbmRlZF9jb250cmFjdDoKICAgICAgICAgICAgcmFpc2UgVmFsdWVFcnJvcigiSW5jb21wbGV0ZSBvciBpbmNvbXBhdGlibGUgTGVkZ2VyIHNjaGVtYTsgcmVzdG9yZSBmcm9tIHZlcmlmaWVkIGJhY2t1cCIpCiAgICAgICAgaWYgX3NjaGVtYV9vYmplY3RzKGRiKSBub3QgaW4gKGNvbnRyYWN0LCBleHRlbmRlZF9jb250cmFjdCk6CiAgICAgICAgICAgIHJhaXNlIFZhbHVlRXJyb3IoIkxlZGdlciBzY2hlbWEgdmVyaWZpY2F0aW9uIGZhaWxlZCIpCiAgICAgICAgaWYgZGIuZXhlY3V0ZSgiUFJBR01BIGludGVncml0eV9jaGVjayIpLmZldGNob25lKClbMF0gIT0gIm9rIiBvciBkYi5leGVjdXRlKCJQUkFHTUEgZm9yZWlnbl9rZXlfY2hlY2siKS5mZXRjaGFsbCgpOgogICAgICAgICAgICByYWlzZSBWYWx1ZUVycm9yKCJMZWRnZXIgZGF0YWJhc2UgaW50ZWdyaXR5IGZhaWxlZCIpCiAgICAgICAgZGIuZXhlY3V0ZSgiUFJBR01BIHVzZXJfdmVyc2lvbiA9IDEiKQogICAgICAgIGRiLmNvbW1pdCgpCiAgICBleGNlcHQgQmFzZUV4Y2VwdGlvbjoKICAgICAgICBkYi5yb2xsYmFjaygpCiAgICAgICAgcmFpc2UKCmRlZiByZXF1aXJlX2V4dGVybmFsX2FjY291bnQoYWNjb3VudF9pZCk6CiAgICBpZiB0eXBlKGFjY291bnRfaWQpIGlzIG5vdCBzdHIgb3Igbm90IGFjY291bnRfaWQgb3IgYWNjb3VudF9pZC5zdGFydHN3aXRoKCJlc2Nyb3c6Iik6CiAgICAgICAgcmFpc2UgVmFsdWVFcnJvcigiSW52YWxpZCBvciByZXNlcnZlZCBhY2NvdW50IikKCgpkZWYgY2hlY2tfY3JlZGl0KGRiLCBhY2NvdW50X2lkLCBhbW91bnRfbWlub3IpOgogICAgIyBNdXN0IHJ1biB1bmRlciB0aGUgd3JpdGVyJ3MgQkVHSU4gSU1NRURJQVRFLCBhZnRlciBpZGVtcG90ZW5jeSBjaGVja3MuCiAgICBjdXJyZW50ID0gYmFsYW5jZShkYiwgYWNjb3VudF9pZCkKICAgIGlmIHR5cGUoY3VycmVudCkgaXMgbm90IGludCBvciBjdXJyZW50ID4gOTIyMzM3MjAzNjg1NDc3NTgwNyAtIGFtb3VudF9taW5vcjoKICAgICAgICByYWlzZSBWYWx1ZUVycm9yKCJJbnZhbGlkIG9yIG92ZXJmbG93aW5nIGNyZWRpdCBiYWxhbmNlIikKCgpkZWYgY3JlYXRlX2FjY291bnQoZGIsIGFjY291bnRfaWQsIGN1cnJlbmN5KToKICAgIHJlcXVpcmVfZXh0ZXJuYWxfYWNjb3VudChhY2NvdW50X2lkKQogICAgaWYgbm90IGFjY291bnRfaWQgb3Igbm90IGN1cnJlbmN5OgogICAgICAgIHJhaXNlIFZhbHVlRXJyb3IoIkFjY291bnQgYW5kIGN1cnJlbmN5IGFyZSByZXF1aXJlZCIpCiAgICB3aXRoIGRiOgogICAgICAgIGRiLmV4ZWN1dGUoIklOU0VSVCBJTlRPIGFjY291bnRzKGFjY291bnRfaWQsY3VycmVuY3kpIFZBTFVFUyAoPyw/KSIsIChhY2NvdW50X2lkLGN1cnJlbmN5KSkKCmRlZiB0cmFuc2ZlcihkYiwgZXZlbnRfaWQsIGRlYml0X2lkLCBjcmVkaXRfaWQsIGFtb3VudF9taW5vcik6CiAgICByZXF1aXJlX2V4dGVybmFsX2FjY291bnQoZGViaXRfaWQpCiAgICByZXF1aXJlX2V4dGVybmFsX2FjY291bnQoY3JlZGl0X2lkKQogICAgaWYgdHlwZShldmVudF9pZCkgaXMgbm90IHN0ciBvciBldmVudF9pZC5zdGFydHN3aXRoKCgiaG9sZDoiLCAicmVsZWFzZWQ6IiwgInJlZnVuZGVkOiIsICJiYW5rOiIpKToKICAgICAgICByYWlzZSBWYWx1ZUVycm9yKCJJbnZhbGlkIG9yIHJlc2VydmVkIGV2ZW50IGlkIikKICAgIGlmIG5vdCBldmVudF9pZCBvciBub3QgZGViaXRfaWQgb3Igbm90IGNyZWRpdF9pZCBvciBkZWJpdF9pZCA9PSBjcmVkaXRfaWQ6CiAgICAgICAgcmFpc2UgVmFsdWVFcnJvcigiRGlzdGluY3QgYWNjb3VudHMgYW5kIGV2ZW50IGlkIHJlcXVpcmVkIikKICAgIGlmIHR5cGUoYW1vdW50X21pbm9yKSBpcyBub3QgaW50IG9yIGFtb3VudF9taW5vciA8PSAwIG9yIGFtb3VudF9taW5vciA+IDkyMjMzNzIwMzY4NTQ3NzU4MDc6CiAgICAgICAgcmFpc2UgVmFsdWVFcnJvcigiUG9zaXRpdmUgaW50ZWdlciBhbW91bnQgaW4gbWlub3IgdW5pdHMgcmVxdWlyZWQiKQogICAgcGF5bG9hZCA9IGpzb24uZHVtcHMoW2V2ZW50X2lkLGRlYml0X2lkLGNyZWRpdF9pZCxhbW91bnRfbWlub3JdLHNlcGFyYXRvcnM9KCcsJywnOicpKQogICAgZGlnZXN0ID0gaGFzaGxpYi5zaGEyNTYocGF5bG9hZC5lbmNvZGUoKSkuaGV4ZGlnZXN0KCkKICAgIGRiLmV4ZWN1dGUoIkJFR0lOIElNTUVESUFURSIpCiAgICB0cnk6CiAgICAgICAgcHJldmlvdXMgPSBkYi5leGVjdXRlKCJTRUxFQ1QgZGlnZXN0IEZST00gZXZlbnRzIFdIRVJFIGV2ZW50X2lkPT8iLCAoZXZlbnRfaWQsKSkuZmV0Y2hvbmUoKQogICAgICAgIGlmIHByZXZpb3VzOgogICAgICAgICAgICBpZiBwcmV2aW91c1swXSAhPSBkaWdlc3Q6CiAgICAgICAgICAgICAgICByYWlzZSBWYWx1ZUVycm9yKCJDb25mbGljdGluZyBldmVudCBpZCIpCiAgICAgICAgICAgIGRiLnJvbGxiYWNrKCkKICAgICAgICAgICAgcmV0dXJuICJhbHJlYWR5X2FwcGxpZWQiCiAgICAgICAgYWNjb3VudHMgPSBkYi5leGVjdXRlKCJTRUxFQ1QgYWNjb3VudF9pZCxjdXJyZW5jeSBGUk9NIGFjY291bnRzIFdIRVJFIGFjY291bnRfaWQgSU4gKD8sPykiLChkZWJpdF9pZCxjcmVkaXRfaWQpKS5mZXRjaGFsbCgpCiAgICAgICAgaWYgbGVuKGFjY291bnRzKSE9MiBvciBhY2NvdW50c1swXVsxXSE9YWNjb3VudHNbMV1bMV06CiAgICAgICAgICAgIHJhaXNlIFZhbHVlRXJyb3IoIkFjY291bnRzIG1pc3Npbmcgb3IgY3VycmVuY2llcyBkaWZmZXIiKQogICAgICAgIGN1cnJlbnQgPSBkYi5leGVjdXRlKCJTRUxFQ1QgQ09BTEVTQ0UoU1VNKGFtb3VudF9taW5vciksMCkgRlJPTSBlbnRyaWVzIFdIRVJFIGFjY291bnRfaWQ9PyIsKGRlYml0X2lkLCkpLmZldGNob25lKClbMF0KICAgICAgICBpZiB0eXBlKGN1cnJlbnQpIGlzIG5vdCBpbnQgb3IgY3VycmVudCA8IGFtb3VudF9taW5vcjoKICAgICAgICAgICAgcmFpc2UgVmFsdWVFcnJvcigiSW5zdWZmaWNpZW50IGJhbGFuY2UiKQogICAgICAgIGNoZWNrX2NyZWRpdChkYiwgY3JlZGl0X2lkLCBhbW91bnRfbWlub3IpCiAgICAgICAgZGIuZXhlY3V0ZSgiSU5TRVJUIElOVE8gZXZlbnRzKGV2ZW50X2lkLGRpZ2VzdCkgVkFMVUVTICg/LD8pIiwoZXZlbnRfaWQsZGlnZXN0KSkKICAgICAgICBkYi5leGVjdXRlbWFueSgiSU5TRVJUIElOVE8gZW50cmllcyhlbnRyeV9pZCxhY2NvdW50X2lkLGFtb3VudF9taW5vcixldmVudF9pZCkgVkFMVUVTICg/LD8sPyw/KSIsWwogICAgICAgICAgICAoZXZlbnRfaWQrJzpkZWJpdCcsZGViaXRfaWQsLWFtb3VudF9taW5vcixldmVudF9pZCksCiAgICAgICAgICAgIChldmVudF9pZCsnOmNyZWRpdCcsY3JlZGl0X2lkLGFtb3VudF9taW5vcixldmVudF9pZCkKICAgICAgICBdKQogICAgICAgIGRiLmNvbW1pdCgpCiAgICAgICAgcmV0dXJuICJhcHBsaWVkIgogICAgZXhjZXB0IEJhc2VFeGNlcHRpb246CiAgICAgICAgZGIucm9sbGJhY2soKQogICAgICAgIHJhaXNlCgpkZWYgYmFsYW5jZShkYiwgYWNjb3VudF9pZCk6CiAgICByZXR1cm4gZGIuZXhlY3V0ZSgiU0VMRUNUIENPQUxFU0NFKFNVTShhbW91bnRfbWlub3IpLDApIEZST00gZW50cmllcyBXSEVSRSBhY2NvdW50X2lkPT8iLChhY2NvdW50X2lkLCkpLmZldGNob25lKClbMF0KCmRlZiBhdWRpdChkYik6CiAgICBpbnZhbGlkID0gZGIuZXhlY3V0ZSgiIiIKICAgIFNFTEVDVCBldmVudF9pZCBGUk9NIGVudHJpZXMgR1JPVVAgQlkgZXZlbnRfaWQKICAgIEhBVklORyBDT1VOVCgqKSE9MiBPUiBTVU0oYW1vdW50X21pbm9yKSE9MAogICAgT1IgU1VNKENBU0UgV0hFTiBhbW91bnRfbWlub3I+MCBUSEVOIDEgRUxTRSAwIEVORCkhPTEKICAgICIiIikuZmV0Y2hhbGwoKQogICAgb3JwaGFuID0gZGIuZXhlY3V0ZSgiU0VMRUNUIENPVU5UKCopIEZST00gZXZlbnRzIFdIRVJFIGV2ZW50X2lkIE5PVCBJTiAoU0VMRUNUIGV2ZW50X2lkIEZST00gZW50cmllcykiKS5mZXRjaG9uZSgpWzBdCiAgICBmb3JlaWduID0gZGIuZXhlY3V0ZSgiUFJBR01BIGZvcmVpZ25fa2V5X2NoZWNrIikuZmV0Y2hhbGwoKQogICAgaW50ZWdyaXR5ID0gZGIuZXhlY3V0ZSgiUFJBR01BIGludGVncml0eV9jaGVjayIpLmZldGNob25lKClbMF0KICAgIHJldHVybiB7InN0YXR1cyI6InZlcmlmaWVkIiBpZiBub3QgaW52YWxpZCBhbmQgbm90IG9ycGhhbiBhbmQgbm90IGZvcmVpZ24gYW5kIGludGVncml0eT09Im9rIiBlbHNlICJmYWlsZWQiLAogICAgICAgICAgICAic3FsaXRlX2ludGVncml0eSI6aW50ZWdyaXR5LCJpbnZhbGlkX2V2ZW50cyI6bGVuKGludmFsaWQpLCJvcnBoYW5fZXZlbnRzIjpvcnBoYW4sImZvcmVpZ25fa2V5X2Vycm9ycyI6bGVuKGZvcmVpZ24pLAogICAgICAgICAgICAiYWNjb3VudHMiOmRiLmV4ZWN1dGUoIlNFTEVDVCBDT1VOVCgqKSBGUk9NIGFjY291bnRzIikuZmV0Y2hvbmUoKVswXSwKICAgICAgICAgICAgImV2ZW50cyI6ZGIuZXhlY3V0ZSgiU0VMRUNUIENPVU5UKCopIEZST00gZXZlbnRzIikuZmV0Y2hvbmUoKVswXX0KCmRlZiBtYWluKCk6CiAgICBwYXJzZXI9YXJncGFyc2UuQXJndW1lbnRQYXJzZXIoKQogICAgcGFyc2VyLmFkZF9hcmd1bWVudCgiZGF0YWJhc2UiKQogICAgc3ViPXBhcnNlci5hZGRfc3VicGFyc2VycyhkZXN0PSJjb21tYW5kIixyZXF1aXJlZD1UcnVlKQogICAgc3ViLmFkZF9wYXJzZXIoImluaXQiKQogICAgYWNjb3VudD1zdWIuYWRkX3BhcnNlcigiYWNjb3VudCIpO2FjY291bnQuYWRkX2FyZ3VtZW50KCJpZCIpO2FjY291bnQuYWRkX2FyZ3VtZW50KCJjdXJyZW5jeSIpCiAgICB0eG49c3ViLmFkZF9wYXJzZXIoInRyYW5zZmVyIik7dHhuLmFkZF9hcmd1bWVudCgiZXZlbnQiKTt0eG4uYWRkX2FyZ3VtZW50KCJmcm9tX2FjY291bnQiKTt0eG4uYWRkX2FyZ3VtZW50KCJ0b19hY2NvdW50Iik7dHhuLmFkZF9hcmd1bWVudCgiYW1vdW50Iix0eXBlPWludCkKICAgIGJhbD1zdWIuYWRkX3BhcnNlcigiYmFsYW5jZSIpO2JhbC5hZGRfYXJndW1lbnQoImFjY291bnQiKQogICAgc3ViLmFkZF9wYXJzZXIoImF1ZGl0IikKICAgIGFyZ3M9cGFyc2VyLnBhcnNlX2FyZ3MoKQogICAgd2l0aCBjbG9zaW5nKGNvbm5lY3QoYXJncy5kYXRhYmFzZSkpIGFzIGRiOgogICAgICAgIGlmIGFyZ3MuY29tbWFuZD09ImluaXQiOmluaXRpYWxpemUoZGIpO3Jlc3VsdD17InN0YXR1cyI6ImluaXRpYWxpemVkIn0KICAgICAgICBlbGlmIGFyZ3MuY29tbWFuZD09ImFjY291bnQiOmNyZWF0ZV9hY2NvdW50KGRiLGFyZ3MuaWQsYXJncy5jdXJyZW5jeSk7cmVzdWx0PXsic3RhdHVzIjoiY3JlYXRlZCJ9CiAgICAgICAgZWxpZiBhcmdzLmNvbW1hbmQ9PSJ0cmFuc2ZlciI6cmVzdWx0PXsic3RhdHVzIjp0cmFuc2ZlcihkYixhcmdzLmV2ZW50LGFyZ3MuZnJvbV9hY2NvdW50LGFyZ3MudG9fYWNjb3VudCxhcmdzLmFtb3VudCl9CiAgICAgICAgZWxpZiBhcmdzLmNvbW1hbmQ9PSJiYWxhbmNlIjpyZXN1bHQ9eyJhY2NvdW50IjphcmdzLmFjY291bnQsImJhbGFuY2VfbWlub3IiOmJhbGFuY2UoZGIsYXJncy5hY2NvdW50KX0KICAgICAgICBlbHNlOnJlc3VsdD1hdWRpdChkYikKICAgIHByaW50KGpzb24uZHVtcHMocmVzdWx0LHNvcnRfa2V5cz1UcnVlKSkKCmlmIF9fbmFtZV9fPT0iX19tYWluX18iOgogICAgdHJ5Om1haW4oKQogICAgZXhjZXB0IChzcWxpdGUzLkVycm9yLFZhbHVlRXJyb3IpIGFzIGV4YzoKICAgICAgICBwcmludChqc29uLmR1bXBzKHsic3RhdHVzIjoiZXJyb3IiLCJyZWFzb24iOnN0cihleGMpfSksZmlsZT1zeXMuc3RkZXJyKQogICAgICAgIHN5cy5leGl0KDEpCg=='), ('verify_ledger_db.py', '997ca49505ba0919f90c832f7e72c93663223b3476f1ef1c89be2629a49ae3b4', 'IyEvdXNyL2Jpbi9lbnYgcHl0aG9uMwoiIiJJbmRlcGVuZGVudCByZWFkLW9ubHkgU1FMaXRlIExlZGdlciBiYXNlIHZlcmlmaWVyOyBkb2VzIG5vdCBpbXBvcnQgbGVkZ2VyX2RiLiIiIgppbXBvcnQgYXJncGFyc2UKaW1wb3J0IGpzb24KaW1wb3J0IHNxbGl0ZTMKaW1wb3J0IHN5cwpmcm9tIHBhdGhsaWIgaW1wb3J0IFBhdGgKCmRlZiB2ZXJpZnkocGF0aCk6CiAgICB1cmkgPSBQYXRoKHBhdGgpLnJlc29sdmUoKS5hc191cmkoKSArICI/bW9kZT1ybyIKICAgIGRiID0gc3FsaXRlMy5jb25uZWN0KHVyaSwgdXJpPVRydWUpCiAgICB0cnk6CiAgICAgICAgaW50ZWdyaXR5ID0gZGIuZXhlY3V0ZSgiUFJBR01BIGludGVncml0eV9jaGVjayIpLmZldGNob25lKClbMF0KICAgICAgICBmayA9IGRiLmV4ZWN1dGUoIlBSQUdNQSBmb3JlaWduX2tleV9jaGVjayIpLmZldGNoYWxsKCkKICAgICAgICBtaXNzaW5nID0gW25hbWUgZm9yIG5hbWUgaW4gKCJhY2NvdW50cyIsImVudHJpZXMiLCJldmVudHMiKSBpZiBub3QgZGIuZXhlY3V0ZSgKICAgICAgICAgICAgIlNFTEVDVCAxIEZST00gc3FsaXRlX21hc3RlciBXSEVSRSB0eXBlPSd0YWJsZScgQU5EIG5hbWU9PyIsKG5hbWUsKSkuZmV0Y2hvbmUoKV0KICAgICAgICBpZiBtaXNzaW5nOgogICAgICAgICAgICByZXR1cm4geyJzdGF0dXMiOiJmYWlsZWQiLCJyZWFzb24iOiJNaXNzaW5nIHRhYmxlcyIsInRhYmxlcyI6bWlzc2luZ30KICAgICAgICB2ZXJzaW9uID0gZGIuZXhlY3V0ZSgiUFJBR01BIHVzZXJfdmVyc2lvbiIpLmZldGNob25lKClbMF0KICAgICAgICBpbmRleGVzID0ge3JbMF0gZm9yIHIgaW4gZGIuZXhlY3V0ZSgiU0VMRUNUIG5hbWUgRlJPTSBzcWxpdGVfbWFzdGVyIFdIRVJFIHR5cGU9J2luZGV4JyIpfQogICAgICAgIHNjaGVtYV92ZXJzaW9uX2Vycm9ycyA9IGludCh2ZXJzaW9uICE9IDEpCiAgICAgICAgbWlzc2luZ19pbmRleGVzID0gbGVuKHsiZW50cmllc19hY2NvdW50IiwgImVudHJpZXNfZXZlbnQifSAtIGluZGV4ZXMpCiAgICAgICAgbWFsZm9ybWVkID0gZGIuZXhlY3V0ZSgiIiIKICAgICAgICAgICAgU0VMRUNUIGUuZXZlbnRfaWQgRlJPTSBlbnRyaWVzIGUgR1JPVVAgQlkgZS5ldmVudF9pZAogICAgICAgICAgICBIQVZJTkcgQ09VTlQoKikgIT0gMiBPUiBTVU0oZS5hbW91bnRfbWlub3IpICE9IDAKICAgICAgICAgICAgT1IgU1VNKENBU0UgV0hFTiBlLmFtb3VudF9taW5vcj4wIFRIRU4gMSBFTFNFIDAgRU5EKSE9MQogICAgICAgICIiIikuZmV0Y2hhbGwoKQogICAgICAgIG1pc3NpbmdfZXZlbnRzPWRiLmV4ZWN1dGUoIiIiCiAgICAgICAgICAgIFNFTEVDVCBDT1VOVCgqKSBGUk9NIGV2ZW50cyB2IFdIRVJFIE5PVCBFWElTVFMKICAgICAgICAgICAgKFNFTEVDVCAxIEZST00gZW50cmllcyBlIFdIRVJFIGUuZXZlbnRfaWQ9di5ldmVudF9pZCkKICAgICAgICAiIiIpLmZldGNob25lKClbMF0KICAgICAgICB1bmtub3duX2V2ZW50cz1kYi5leGVjdXRlKCIiIgogICAgICAgICAgICBTRUxFQ1QgQ09VTlQoKikgRlJPTSBlbnRyaWVzIGUgV0hFUkUgTk9UIEVYSVNUUwogICAgICAgICAgICAoU0VMRUNUIDEgRlJPTSBldmVudHMgdiBXSEVSRSB2LmV2ZW50X2lkPWUuZXZlbnRfaWQpCiAgICAgICAgIiIiKS5mZXRjaG9uZSgpWzBdCiAgICAgICAgbWl4ZWRfY3VycmVuY3k9ZGIuZXhlY3V0ZSgiIiIKICAgICAgICAgICAgU0VMRUNUIENPVU5UKCopIEZST00gKAogICAgICAgICAgICAgIFNFTEVDVCBlLmV2ZW50X2lkIEZST00gZW50cmllcyBlIEpPSU4gYWNjb3VudHMgYSBPTiBhLmFjY291bnRfaWQ9ZS5hY2NvdW50X2lkCiAgICAgICAgICAgICAgR1JPVVAgQlkgZS5ldmVudF9pZCBIQVZJTkcgQ09VTlQoRElTVElOQ1QgYS5jdXJyZW5jeSkhPTEKICAgICAgICAgICAgKQogICAgICAgICIiIikuZmV0Y2hvbmUoKVswXQogICAgICAgIG5lZ2F0aXZlX2JhbGFuY2VzPWRiLmV4ZWN1dGUoIiIiCiAgICAgICAgICAgIFNFTEVDVCBDT1VOVCgqKSBGUk9NICgKICAgICAgICAgICAgICBTRUxFQ1QgYWNjb3VudF9pZCBGUk9NIGVudHJpZXMgR1JPVVAgQlkgYWNjb3VudF9pZCBIQVZJTkcgU1VNKGFtb3VudF9taW5vcik8MAogICAgICAgICAgICApCiAgICAgICAgIiIiKS5mZXRjaG9uZSgpWzBdCiAgICAgICAgZXJyb3JzPXsic2NoZW1hX3ZlcnNpb25fZXJyb3JzIjpzY2hlbWFfdmVyc2lvbl9lcnJvcnMsIm1pc3NpbmdfaW5kZXhlcyI6bWlzc2luZ19pbmRleGVzLCJpbnZhbGlkX3BhaXJzIjpsZW4obWFsZm9ybWVkKSwibWlzc2luZ19ldmVudF9lbnRyaWVzIjptaXNzaW5nX2V2ZW50cywKICAgICAgICAgICAgICAgICJ1bmtub3duX2V2ZW50cyI6dW5rbm93bl9ldmVudHMsIm1peGVkX2N1cnJlbmN5X2V2ZW50cyI6bWl4ZWRfY3VycmVuY3ksCiAgICAgICAgICAgICAgICAibmVnYXRpdmVfYmFsYW5jZXMiOm5lZ2F0aXZlX2JhbGFuY2VzLCJmb3JlaWduX2tleV9lcnJvcnMiOmxlbihmayl9CiAgICAgICAgb2s9aW50ZWdyaXR5PT0ib2siIGFuZCBhbGwodj09MCBmb3IgdiBpbiBlcnJvcnMudmFsdWVzKCkpCiAgICAgICAgcmV0dXJuIHsic3RhdHVzIjoidmVyaWZpZWQiIGlmIG9rIGVsc2UgImZhaWxlZCIsInNxbGl0ZV9pbnRlZ3JpdHkiOmludGVncml0eSwic2NoZW1hX3ZlcnNpb24iOnZlcnNpb24sKiplcnJvcnN9CiAgICBmaW5hbGx5OmRiLmNsb3NlKCkKCmlmIF9fbmFtZV9fPT0iX19tYWluX18iOgogICAgcD1hcmdwYXJzZS5Bcmd1bWVudFBhcnNlcigpO3AuYWRkX2FyZ3VtZW50KCJkYXRhYmFzZSIpO2FyZ3M9cC5wYXJzZV9hcmdzKCkKICAgIHRyeToKICAgICAgICByZXN1bHQ9dmVyaWZ5KGFyZ3MuZGF0YWJhc2UpCiAgICAgICAgcHJpbnQoanNvbi5kdW1wcyhyZXN1bHQsc29ydF9rZXlzPVRydWUpKQogICAgICAgIHN5cy5leGl0KDAgaWYgcmVzdWx0WyJzdGF0dXMiXT09InZlcmlmaWVkIiBlbHNlIDEpCiAgICBleGNlcHQgKE9TRXJyb3Isc3FsaXRlMy5FcnJvcikgYXMgZToKICAgICAgICBwcmludChqc29uLmR1bXBzKHsic3RhdHVzIjoiZmFpbGVkIiwicmVhc29uIjpzdHIoZSl9KSxmaWxlPXN5cy5zdGRlcnIpCiAgICAgICAgc3lzLmV4aXQoMSkK')]

def load_base(root=None):
    from types import ModuleType, SimpleNamespace
    mods=[]
    for name,expected,encoded in EMBEDDED_BASE:
        data=base64.b64decode(encoded,validate=True)
        require(hash_bytes(data)==expected,"bundled source integrity failure")
        mod=ModuleType("cybra_embedded_"+name)
        exec(compile(data,name,"exec"),mod.__dict__)
        mods.append(mod)
    source,verifier=mods
    return SimpleNamespace(connect=source.connect,initialize=source.initialize,verify=verifier.verify,schema=source.SCHEMA,contract_schema=source.CONTRACT_SCHEMA,schema_objects=source._schema_objects)

def export_zip(package_path,expected,output):
    blob,marker=load_package(package_path,expected)
    output=Path(output).expanduser()
    require(output.parent.is_dir() and not output.is_symlink(),"invalid output path")
    # Exclusively create a small transport ZIP; it contains only ciphertext and READY.
    with zipfile.ZipFile(output,"x",compression=zipfile.ZIP_STORED) as z:
        z.writestr("ledger.cybra",blob)
        z.writestr("READY.json",(json.dumps(marker,sort_keys=True)+"\n").encode())
    with zipfile.ZipFile(output,"r") as z:
        require(hash_bytes(z.read("ledger.cybra"))==expected,"ZIP readback mismatch")
    return {"status":"PORTABLE_ZIP_READY","path":str(output),"archive_sha256":expected,"financial_posting":False,"contains_wallet_key":False}

def import_zip(base,work,archive,expected,root,name,target,password):
    archive=Path(archive).expanduser()
    raw=read_regular(archive,MAX_ARCHIVE+8192)
    import io
    with zipfile.ZipFile(io.BytesIO(raw),"r") as z:
        infos=z.infolist()
        require(len(infos)==2 and {i.filename for i in infos}=={"ledger.cybra","READY.json"},"unexpected ZIP contents")
        require(all(i.compress_type==zipfile.ZIP_STORED and i.file_size<=(MAX_ARCHIVE if i.filename=="ledger.cybra" else 4096) for i in infos),"ZIP size or compression not allowed")
        with tempfile.TemporaryDirectory(prefix="import-",dir=work) as d:
            stage=Path(d)
            for i in infos:
                # Never extract an arbitrary ZIP path.
                require(i.filename in {"ledger.cybra","READY.json"},"invalid filename")
                write_exclusive(stage/i.filename,z.read(i))
            blob,_=load_package(stage,expected)
            private_plaintext(base,blob,password,work)
            return package(root,name,target,blob)

def prompt(confirm=False):
    require(sys.stdin.isatty(),"use interactive terminal; no passphrase through command or pipe")
    with warnings.catch_warnings():
        warnings.simplefilter("error",getpass.GetPassWarning)
        p=getpass.getpass("Local CYBRA recovery passphrase (not wallet seed): ")
        if confirm:require(p==getpass.getpass("Repeat passphrase: "),"passphrases differ")
    return p

def main():
    parser=argparse.ArgumentParser(description="CYBRA portable encrypted data Ledger; no financial posting")
    
    sub=parser.add_subparsers(dest="action",required=True)
    def destination(p):
        p.add_argument("--root",required=True);p.add_argument("--name",required=True);p.add_argument("--target",choices=TARGETS,required=True)
    def source(p):
        p.add_argument("--package",required=True);p.add_argument("--sha256",required=True)
    for op in ("init","seal"):
        p=sub.add_parser(op);destination(p)
        if op=="seal":p.add_argument("--database",required=True)
    p=sub.add_parser("verify");source(p)
    p=sub.add_parser("replicate");source(p);destination(p)
    p=sub.add_parser("restore");source(p);p.add_argument("--name",required=True)
    p=sub.add_parser("export-zip");source(p);p.add_argument("--output",required=True)
    p=sub.add_parser("import-zip");p.add_argument("--zip",required=True);p.add_argument("--sha256",required=True);destination(p)
    args=parser.parse_args()
    os.umask(0o077)
    if args.action=="export-zip":
        print(json.dumps(export_zip(args.package,args.sha256,args.output),ensure_ascii=False,indent=2));return
    base=load_base()
    work=private_dir(Path.home()/".cybra-portable-ledger-private")
    password=prompt(args.action in ("init","seal"))
    if args.action in ("init","seal"):result=init_or_seal(base,work,args.root,args.name,args.target,password,getattr(args,"database",None))
    elif args.action=="verify":result=verify_package(base,work,args.package,args.sha256,password)
    elif args.action=="replicate":result=replicate(base,work,args.package,args.sha256,args.root,args.name,args.target,password)
    elif args.action=="import-zip":result=import_zip(base,work,args.zip,args.sha256,args.root,args.name,args.target,password)
    else:result=restore(base,work,args.package,args.sha256,args.name,password)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=="__main__":
    try:main()
    except Exception as e:
        print(json.dumps({"status":"PORTABLE_BLOCKED","error_type":type(e).__name__,"financial_posting":False}),file=sys.stderr)
        raise SystemExit(1)
