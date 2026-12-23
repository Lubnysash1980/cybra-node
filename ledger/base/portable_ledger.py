#!/usr/bin/env python3
"""Portable CYBRA data Ledger. No wallet secrets, signing, network or payments."""
import argparse, getpass, hashlib, json, os, re, secrets, sqlite3, stat, subprocess, sys, tempfile, warnings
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

def load_base(root):
    # Existing Android cold-start source is the previously verified exact
    # candidate, not user-supplied arbitrary Python. No network or Git writes.
    root=Path(root).expanduser().resolve(strict=True)
    def git(*args):
        return subprocess.check_output(["git","-C",str(root),*args],text=True).strip()
    require(git("rev-parse","HEAD")==BASE_HEAD and git("rev-parse","HEAD^{tree}")==BASE_TREE,"base Ledger SHA/tree mismatch")
    require(git("status","--porcelain","--untracked-files=no")=="","tracked Ledger source changed")
    from importlib.util import spec_from_file_location,module_from_spec
    def module(name,path):
        p=root/path
        require(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root),"invalid source module")
        spec=spec_from_file_location(name,p);m=module_from_spec(spec);spec.loader.exec_module(m);return m
    sys.dont_write_bytecode=True
    source=module("cybra_base_ledger",Path("ledger/base/ledger_db.py"))
    verifier=module("cybra_base_verify",Path("ledger/base/verify_ledger_db.py"))
    from types import SimpleNamespace
    return SimpleNamespace(connect=source.connect,initialize=source.initialize,verify=verifier.verify,schema=source.SCHEMA,contract_schema=source.CONTRACT_SCHEMA,schema_objects=source._schema_objects)

def prompt(confirm=False):
    require(sys.stdin.isatty(),"use interactive terminal; no passphrase through command or pipe")
    with warnings.catch_warnings():
        warnings.simplefilter("error",getpass.GetPassWarning)
        p=getpass.getpass("Local CYBRA recovery passphrase (not wallet seed): ")
        if confirm:require(p==getpass.getpass("Repeat passphrase: "),"passphrases differ")
    return p

def main():
    parser=argparse.ArgumentParser(description="CYBRA portable encrypted data Ledger; no financial posting")
    parser.add_argument("--ledger-root",default=str(Path.home()/"cybra-cold-start-20261223"/"ledger"))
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
    args=parser.parse_args()
    os.umask(0o077)
    base=load_base(args.ledger_root)
    work=private_dir(Path.home()/".cybra-portable-ledger-private")
    password=prompt(args.action in ("init","seal"))
    if args.action in ("init","seal"):result=init_or_seal(base,work,args.root,args.name,args.target,password,getattr(args,"database",None))
    elif args.action=="verify":result=verify_package(base,work,args.package,args.sha256,password)
    elif args.action=="replicate":result=replicate(base,work,args.package,args.sha256,args.root,args.name,args.target,password)
    else:result=restore(base,work,args.package,args.sha256,args.name,password)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=="__main__":
    try:main()
    except Exception as e:
        print(json.dumps({"status":"PORTABLE_BLOCKED","error_type":type(e).__name__,"financial_posting":False}),file=sys.stderr)
        raise SystemExit(1)
