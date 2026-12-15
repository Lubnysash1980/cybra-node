#!/usr/bin/env python3
"""Independent read-only verifier for Board v2 page bundle and CYBRA Ledger.

Only local files; no personal customer data is logged or committed. Source
SHA pins ensure integrity but do not authenticate an independent Board server.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from qa.verify_board_ledger_import import _load_json, _source_projection, _read_regular

HEX=re.compile(r"[0-9a-f]{64}\Z")
SID=re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
PAGE_NAME=re.compile(r"page-[0-9]{4}\.json\Z")
MANIFEST={"format","source","role","asOf","pages"}
PAGE={"schema","role","limit","asOf","cursor","nextCursor","hasMore","orders"}
OUT={"format","source","scope","snapshot_id","asOf","page_manifest_sha256",
     "page_count","orders","projection_sha256","ledger_sha256","ledger_head_sha256"}


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _file(path, limit=2*1024*1024):
    return _read_regular(path,limit)


def verify_pages(folder, manifest_path, manifest_sha, snapshot_id, destination):
    folder,manifest_path,destination=map(Path,(folder,manifest_path,destination))
    if (not isinstance(manifest_sha,str) or not HEX.fullmatch(manifest_sha)
            or not isinstance(snapshot_id,str) or not SID.fullmatch(snapshot_id)
            or folder.is_symlink() or not folder.is_dir()
            or destination.is_symlink() or not destination.is_dir()):
        raise ValueError("untrusted page bundle references")
    b=_file(manifest_path)
    if _sha(b)!=manifest_sha:
        raise ValueError("Board page manifest SHA-256 mismatch")
    m=_load_json(b)
    if (type(m) is not dict or set(m)!=MANIFEST
            or type(m["format"]) is not int or m["format"]!=1
            or m["source"]!="cybra-ads/ledger/export-page.json"
            or m["role"]!="all"
            or type(m["asOf"]) is not int or not 0<=m["asOf"]<2**53
            or type(m["pages"]) is not list or not 1<=len(m["pages"])<=1000):
        raise ValueError("invalid Board pagination manifest")
    previous=None;rows=[];seen=set()
    for index,ref in enumerate(m["pages"]):
        name=f"page-{index:04d}.json"
        if (type(ref) is not dict or set(ref)!={"name","sha256"} or ref["name"]!=name
                or not isinstance(ref["sha256"],str) or not HEX.fullmatch(ref["sha256"])):
            raise ValueError("missing or reordered manifest page")
        content=_file(folder/name)
        if _sha(content)!=ref["sha256"]:
            raise ValueError("page file does not match independent hash manifest")
        p=_load_json(content)
        if (type(p) is not dict or set(p)!=PAGE
                or type(p["schema"]) is not int or p["schema"]!=2
                or p["role"]!="all" or type(p["limit"]) is not int or p["limit"]!=100
                or type(p["asOf"]) is not int or p["asOf"]!=m["asOf"]
                or p["cursor"]!=previous or type(p["hasMore"]) is not bool
                or p["hasMore"]!=(index<len(m["pages"])-1)):
            raise ValueError("missing, truncated or contradictory page continuation")
        # Independently validate every Board row against the actual schema.
        test_doc={"schema":1,"role":"all","limit":100,"hasMore":False,"orders":p["orders"]}
        batch=_source_projection(json.dumps(test_doc,separators=(",",":"),ensure_ascii=False).encode())
        if p["hasMore"] and len(batch)!=100:
            raise ValueError("short intermediate Board page")
        for row in batch:
            if row["order_id"] in seen or row["created_at"]>m["asOf"]:
                raise ValueError("duplicate or post-cutoff Board order")
            if rows and not (row["created_at"],row["order_id"])<(
                    rows[-1]["created_at"],rows[-1]["order_id"]):
                raise ValueError("Board pages not globally sorted")
            seen.add(row["order_id"]);rows.append(row)
        after=(f'{batch[-1]["created_at"]}.{batch[-1]["order_id"]}'
               if p["hasMore"] else None)
        if p["nextCursor"]!=after:
            raise ValueError("invalid expected next cursor")
        previous=after
    actual={f.name for f in folder.iterdir() if f.is_file() and PAGE_NAME.fullmatch(f.name)}
    if actual!={ref["name"] for ref in m["pages"]}:
        raise ValueError("unlisted page file in snapshot")
    rendered=json.dumps(rows,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()
    projection_sha=_sha(rendered)
    md=_load_json(_file(destination/"manifest.json",8192))
    if (type(md) is not dict or set(md)!=OUT or
            type(md["format"]) is not int or md["format"]!=2
            or md["source"]!=m["source"] or md["scope"]!="offline_paged_board_only"
            or md["snapshot_id"]!=snapshot_id
            or type(md["asOf"]) is not int or md["asOf"]!=m["asOf"]
            or md["page_manifest_sha256"]!=manifest_sha
            or type(md["page_count"]) is not int or md["page_count"]!=len(m["pages"])
            or type(md["orders"]) is not int or md["orders"]!=len(rows)
            or md["projection_sha256"]!=projection_sha
            or not isinstance(md["ledger_sha256"],str) or not HEX.fullmatch(md["ledger_sha256"])
            or not isinstance(md["ledger_head_sha256"],str) or not HEX.fullmatch(md["ledger_head_sha256"])):
        raise ValueError("Ledger page-import manifest inconsistent with source")
    journal=_file(destination/"ledger.jsonl",100*1024*1024)
    if _sha(journal)!=md["ledger_sha256"]:
        raise ValueError("Ledger journal bytes differ from manifest")
    entries=journal.decode("utf-8").splitlines()
    if len(entries)!=len(rows):
        raise ValueError("Ledger and Board record counts differ")
    head="0"*64
    for seq,(line,row) in enumerate(zip(entries,rows),1):
        record=_load_json(line)
        if (type(record) is not dict or set(record)!={"id","timestamp","kind","data","previous","hash"}
                or type(record["id"]) is not int or record["id"]!=seq
                or not isinstance(record["timestamp"],str) or not record["timestamp"]
                or record["kind"]!="board_order_projection"
                or record["previous"]!=head
                or record["data"]!=row or type(record["data"]) is not dict
                or set(record["data"])!={"order_id","created_at","role","delivery_status"}):
            raise ValueError("Ledger page import ID/sequence/content mismatch")
        expected=_sha(json.dumps({k:v for k,v in record.items() if k!="hash"},
                                 sort_keys=True,ensure_ascii=False,separators=(",",":")).encode())
        if record["hash"]!=expected:
            raise ValueError("Ledger journal hash-chain integrity violated")
        head=expected
    if head!=md["ledger_head_sha256"]:
        raise ValueError("Ledger final head differs from trusted manifest")
    return {"status":"verified_offline","order_count":len(rows),"page_count":len(m["pages"]),
            "snapshot_id":snapshot_id,"asOf":m["asOf"],"ledger_head_sha256":head,
            "live_sync":"unverified","source_consistency":"not_transactional",
            "financial_posting":False}


def main():
    p=argparse.ArgumentParser(description="Read-only validation of Board v2 offline pages and Ledger immutable snapshot")
    for name in ("page_folder","page_manifest","manifest_sha256","snapshot_id","ledger_snapshot"):
        p.add_argument(name)
    a=p.parse_args()
    try:
        print(json.dumps(verify_pages(a.page_folder,a.page_manifest,a.manifest_sha256,
                                      a.snapshot_id,a.ledger_snapshot),sort_keys=True))
    except (ValueError,OSError,UnicodeError,TypeError,json.JSONDecodeError) as exc:
        print(json.dumps({"status":"blocked","reason":str(exc)}),file=sys.stderr)
        raise SystemExit(1)


if __name__=="__main__":
    main()
