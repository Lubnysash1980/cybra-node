#!/usr/bin/env python3
"""Independent read-only SQLite snapshot verifier; does not import storage module."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3

def verify(path):
    p=Path(path)
    if not p.is_file() or p.is_symlink():
        return {"status":"failed","reason":"Missing or symbolic-link snapshot"}
    h=hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):
            h.update(chunk)
    try:
        with sqlite3.connect(f"file:{p.resolve().as_posix()}?mode=ro",uri=True) as db:
            result=db.execute("PRAGMA integrity_check").fetchone()[0]
            fk=db.execute("PRAGMA foreign_key_check").fetchall()
            return {"status":"verified" if result=="ok" and not fk else "failed",
                    "sqlite_integrity":result,"foreign_key_errors":len(fk),
                    "sha256":h.hexdigest(),"bytes":p.stat().st_size}
    except sqlite3.DatabaseError as e:
        return {"status":"failed","reason":str(e),"sha256":h.hexdigest()}

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("snapshot");p.add_argument("--expected-sha256")
    a=p.parse_args();result=verify(a.snapshot)
    if a.expected_sha256 and result.get("sha256")!=a.expected_sha256:
        result["status"]="failed";result["reason"]="SHA-256 mismatch"
    print(json.dumps(result,sort_keys=True))
    raise SystemExit(0 if result["status"]=="verified" else 1)
