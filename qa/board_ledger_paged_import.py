#!/usr/bin/env python3
"""Offline import of complete paged CYBRA Board order exports into a new Ledger.

Uses the actual cybra-ads /ledger/export-page.json schema=2. Inputs MUST be
obtained with the user's authenticated Board session and remain outside Git;
a local SHA-256 PIN is not proof of origin or a transactional DB snapshot.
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
from modules.smart_dump.golden_fixture_dump import _staged_destination, sha256
from qa.board_ledger_import import parse_board, _unique_dict
from qa.verify_board_ledger_pages import verify_pages

HEX=re.compile(r"[0-9a-f]{64}\Z")
SID=re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
PAGE=re.compile(r"page-[0-9]{4}\.json\Z")
MAX_PAGES=1000
MAX_BYTES=2*1024*1024


def read_bounded(path, limit=MAX_BYTES):
    file=Path(path)
    if not file.is_file() or file.is_symlink() or file.stat().st_size>limit:
        raise ValueError("missing, symbolic or oversized source file")
    return file.read_bytes()


def load_pages(folder, manifest_path, manifest_pin):
    if not isinstance(manifest_pin,str) or not HEX.fullmatch(manifest_pin):
        raise ValueError("trusted external manifest SHA-256 pin required")
    folder,manifest_path=Path(folder),Path(manifest_path)
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Board page folder not found or symbolic")
    mblob=read_bounded(manifest_path, MAX_BYTES)
    if hashlib.sha256(mblob).hexdigest()!=manifest_pin:
        raise ValueError("Board page manifest checksum differs from external pin")
    manifest=json.loads(mblob,object_pairs_hook=_unique_dict)
    if type(manifest) is not dict or set(manifest)!={"format","source","role","asOf","pages"}:
        raise ValueError("invalid page manifest structure")
    if (type(manifest["format"]) is not int or manifest["format"]!=1
            or manifest["source"]!="cybra-ads/ledger/export-page.json"
            or manifest["role"]!="all"
            or type(manifest["asOf"]) is not int
            or not 0<=manifest["asOf"]<2**53):
        raise ValueError("invalid page manifest contract")
    refs=manifest["pages"]
    if type(refs) is not list or not 1<=len(refs)<=MAX_PAGES:
        raise ValueError("invalid or missing Board pages")
    rows=[];ids=set();cursor=None;previous_key=None
    for i,ref in enumerate(refs):
        filename=f"page-{i:04d}.json"
        if type(ref) is not dict or set(ref)!={"name","sha256"} or ref["name"]!=filename or (
                not isinstance(ref["sha256"],str) or not HEX.fullmatch(ref["sha256"])):
            raise ValueError("page path/order/sha256 invalid")
        data=read_bounded(folder/filename)
        if hashlib.sha256(data).hexdigest()!=ref["sha256"]:
            raise ValueError("Board page SHA-256 mismatch")
        page=json.loads(data,object_pairs_hook=_unique_dict)
        if type(page) is not dict or set(page)!={"schema","role","limit","asOf","cursor","nextCursor","hasMore","orders"}:
            raise ValueError("unexpected Board page envelope")
        if (type(page["schema"]) is not int or page["schema"]!=2 or page["role"]!="all"
                or type(page["limit"]) is not int or page["limit"]!=100
                or type(page["asOf"]) is not int or page["asOf"]!=manifest["asOf"]
                or page["cursor"]!=cursor or type(page["hasMore"]) is not bool):
            raise ValueError("Board page marker/cursor/asOf mismatch")
        if page["hasMore"]!=(i<len(refs)-1):
            raise ValueError("missing, truncated, or unexpected Board page continuation")
        # Reuse the existing actual schema-1 order validator for every page;
        # individual pages always contain <=100 rows and have exact row fields.
        v1={"schema":1,"role":"all","limit":100,"hasMore":False,"orders":page["orders"]}
        projected=parse_board(json.dumps(v1,ensure_ascii=False,separators=(",",":")).encode())
        if page["hasMore"] and len(projected)!=100:
            raise ValueError("nonterminal Board page is short")
        for row in projected:
            key=(row["created_at"],row["order_id"])
            if row["order_id"] in ids or row["created_at"]>manifest["asOf"]:
                raise ValueError("duplicate ID or beyond Board page asOf")
            if previous_key is not None and not key<previous_key:
                raise ValueError("cross-page Board order mismatch")
            ids.add(row["order_id"]);rows.append(row);previous_key=key
        expected=(str(projected[-1]["created_at"])+"."+projected[-1]["order_id"]) if page["hasMore"] else None
        if page["nextCursor"]!=expected:
            raise ValueError("incorrect Board continuation cursor")
        cursor=expected
    if {p.name for p in folder.iterdir() if p.is_file() and PAGE.fullmatch(p.name)}!={r["name"] for r in refs}:
        raise ValueError("unlisted Board page file")
    return manifest,rows


def import_pages(folder, manifest_path, manifest_pin, snapshot_id, destination):
    if not isinstance(snapshot_id,str) or not SID.fullmatch(snapshot_id):
        raise ValueError("invalid snapshot ID")
    dest=Path(destination)
    if dest.exists() or dest.is_symlink():
        raise FileExistsError("snapshot destination already exists")
    if not dest.parent.is_dir():
        raise ValueError("destination parent missing")
    folder=Path(folder)
    if dest.resolve()==folder.resolve() or dest.resolve()==Path(manifest_path).resolve():
        raise ValueError("source/destination path collision")
    original,rows=load_pages(folder,manifest_path,manifest_pin)
    projection_sha=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    with _staged_destination(dest) as staging:
        path=staging/"ledger.jsonl"
        ledger=Ledger(path)
        for row in rows:
            ledger.append("board_order_projection",row)
        head=ledger.verify()[-1]["hash"]
        metadata={"format":2,"source":original["source"],"scope":"offline_paged_board_only",
                  "snapshot_id":snapshot_id,"asOf":original["asOf"],
                  "page_manifest_sha256":manifest_pin,"page_count":len(original["pages"]),
                  "orders":len(rows),"projection_sha256":projection_sha,
                  "ledger_sha256":sha256(path),"ledger_head_sha256":head}
        (staging/"manifest.json").write_text(json.dumps(metadata,sort_keys=True,separators=(",",":"))+"\n")
        result=verify_pages(folder,manifest_path,manifest_pin,snapshot_id,staging)
        if result["status"]!="verified_offline":
            raise ValueError("independent Board page / Ledger snapshot mismatch")
    return {"status":"staged_offline_only","pages":len(original["pages"]),"orders":len(rows),
            "snapshot_id":snapshot_id,"asOf":original["asOf"],"ledger_head_sha256":head,
            "board_live_sync":"unverified","snapshot_consistency":"unverified_cross_request",
            "real_money_postings":False,"destination":str(dest)}


def main():
    p=argparse.ArgumentParser(description="Import locally downloaded authenticated Board pages to immutable Ledger order journal")
    for name in ("page_folder","page_manifest","trusted_manifest_sha256","snapshot_id","new_destination"):
        p.add_argument(name)
    a=p.parse_args()
    try:
        output=import_pages(a.page_folder,a.page_manifest,a.trusted_manifest_sha256,a.snapshot_id,a.new_destination)
        print(json.dumps(output,sort_keys=True))
    except (ValueError,OSError,UnicodeError,json.JSONDecodeError) as exc:
        print(json.dumps({"status":"blocked","reason":str(exc)}),file=sys.stderr)
        raise SystemExit(1)


if __name__=="__main__":
    main()
