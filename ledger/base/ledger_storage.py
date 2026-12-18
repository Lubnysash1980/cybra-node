#!/usr/bin/env python3
"""SQLite backup/restore for CYBRA Ledger. Exclusive publication, no overwrite."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile

if __package__:
    from .atomic_publish import publish_noreplace
else:
    from atomic_publish import publish_noreplace

def digest(path):
    h=hashlib.sha256()
    with open(path,"rb") as stream:
        for block in iter(lambda:stream.read(1024*1024),b""):
            h.update(block)
    return h.hexdigest()

def _validate(source,destination):
    src,dst=Path(source).resolve(),Path(destination).absolute()
    if src==dst or src==dst.resolve():
        raise ValueError("Source and destination must differ")
    if not src.is_file():
        raise FileNotFoundError(src)
    if not dst.parent.is_dir():
        raise FileNotFoundError(dst.parent)
    if dst.exists() or dst.is_symlink():
        raise FileExistsError(dst)
    return src,dst

def _publish(staging,dst):
    # Atomic publication refuses an existing destination.
    publish_noreplace(staging,dst)
    return {"status":"created","path":str(dst),"sha256":digest(dst),"bytes":dst.stat().st_size}

def snapshot(source,destination):
    src,dst=_validate(source,destination)
    fd,tmp=tempfile.mkstemp(prefix=".cybra-snapshot-",suffix=".sqlite3",dir=dst.parent)
    os.close(fd)
    staging=Path(tmp)
    try:
        # Opening in read-only mode avoids accidentally creating a missing source.
        with sqlite3.connect(f"file:{src.as_posix()}?mode=ro",uri=True,timeout=20) as live:
            with sqlite3.connect(staging) as backup:
                live.backup(backup)
                result=backup.execute("PRAGMA integrity_check").fetchone()[0]
                if result!="ok":
                    raise ValueError("Snapshot SQLite integrity failed")
        return _publish(staging,dst)
    finally:
        staging.unlink(missing_ok=True)

def restore(source,destination):
    src,dst=_validate(source,destination)
    # Independent SQLite consistency check before copying.
    try:
        with closing(sqlite3.connect(src.as_uri()+"?mode=ro",uri=True)) as check:
            if check.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
                raise ValueError("Source SQLite integrity failed")
            if check.execute("PRAGMA foreign_key_check").fetchall():
                raise ValueError("Source SQLite foreign key integrity failed")
    except sqlite3.DatabaseError as exc:
        raise ValueError("Source SQLite integrity failed") from exc
    fd,tmp=tempfile.mkstemp(prefix=".cybra-restore-",suffix=".sqlite3",dir=dst.parent)
    staging=Path(tmp)
    try:
        with os.fdopen(fd,"wb") as out,open(src,"rb") as inp:
            for block in iter(lambda:inp.read(1024*1024),b""):
                out.write(block)
            out.flush()
            os.fsync(out.fileno())
        if digest(src)!=digest(staging):
            raise ValueError("Restore SHA-256 mismatch")
        return _publish(staging,dst)
    finally:
        staging.unlink(missing_ok=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("operation",choices=["snapshot","restore"])
    p.add_argument("source");p.add_argument("destination")
    args=p.parse_args()
    try:
        print(json.dumps((snapshot if args.operation=="snapshot" else restore)(args.source,args.destination),sort_keys=True))
    except (OSError,sqlite3.Error,ValueError) as e:
        print(json.dumps({"status":"failed","reason":str(e)}))
        raise SystemExit(1)
