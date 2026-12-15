#!/usr/bin/env python3
"""Real local CYBRA Board v3 downloaded bundle -> immutable Ledger order journal.

No automated web session access, payment instructions, personal ad titles in
Ledger, real bank, token or key custody. The bundle is user-provided and pinned.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from modules.cybra_ledger.journal import Ledger
from modules.smart_dump.golden_fixture_dump import _staged_destination,sha256
from qa.verify_board_ledger_verified import source_projection,verify

SID=re.compile(r"[A-Za-z0-9_-]{1,64}\Z")


def import_verified(bundle_file,trusted_bundle_sha256,snapshot_id,destination):
    if not isinstance(snapshot_id,str) or not SID.fullmatch(snapshot_id):
        raise ValueError("immutable snapshot ID required")
    source,target=Path(bundle_file),Path(destination)
    if source.resolve()==target.resolve() or not target.parent.is_dir():
        raise ValueError("invalid source or target path")
    if target.exists() or target.is_symlink():
        raise FileExistsError("snapshot destination already exists")
    bundle,projection=source_projection(source,trusted_bundle_sha256)
    with _staged_destination(target) as stage:
        journal=stage/"ledger.jsonl"
        ledger=Ledger(journal)
        if not projection:
            journal.touch(mode=0o600)
        for item in projection:
            ledger.append("board_order_projection",item)
        verified=ledger.verify()
        head=verified[-1]["hash"] if verified else "0"*64
        manifest={
            "format":3,"source":bundle["source"],
            "scope":"offline_revision_checked_only",
            "snapshot_id":snapshot_id,"asOf":bundle["asOf"],
            "snapshot_sha256":bundle["snapshotSha256"],
            "bundle_sha256":trusted_bundle_sha256,
            "page_count":len(bundle["pages"]),
            "orders":len(projection),
            "ledger_sha256":sha256(journal),
            "ledger_head_sha256":head,
        }
        (stage/"manifest.json").write_text(
            json.dumps(manifest,sort_keys=True,ensure_ascii=False,separators=(",",":"))+"\n",
            encoding="utf-8")
        checked=verify(source,trusted_bundle_sha256,snapshot_id,stage)
        if checked["status"]!="verified_offline":
            raise ValueError("independent Board-Ledger revision validation failed")
    return {"status":"staged_offline_only","orders":len(projection),
            "snapshot_id":snapshot_id,"snapshot_sha256":bundle["snapshotSha256"],
            "ledger_head_sha256":head,
            "board_live_sync":"unverified",
            "server_signature":"unverified",
            "source_revision_check":"internally_consistent",
            "financial_posting":False,"destination":str(target)}


def main():
    p=argparse.ArgumentParser(description="Offline CYBRA Board v3 revision-pinned export to immutable Ledger order journal")
    for arg in ("board_bundle","trusted_bundle_sha256","snapshot_id","new_ledger_directory"):
        p.add_argument(arg)
    a=p.parse_args()
    try:
        print(json.dumps(import_verified(a.board_bundle,a.trusted_bundle_sha256,
                                         a.snapshot_id,a.new_ledger_directory),sort_keys=True))
    except (ValueError,OSError,UnicodeError,TypeError,json.JSONDecodeError) as exc:
        print(json.dumps({"status":"blocked","reason":str(exc)}),file=sys.stderr)
        raise SystemExit(1)


if __name__=="__main__":
    main()
