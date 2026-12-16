#!/usr/bin/env python3
"""Independent, read-only validation of CYBRA Board v3 downloaded bundle and Ledger.

Original user-scoped source: cybra-ads GET /ledger/export-verified.json.
This proves internal consistency of a locally pinned JSON export and Ledger
projection. It DOES NOT verify server signatures, payment settlement or custody.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from qa.verify_board_ledger_import import _load_json, _read_regular

HEX=re.compile(r"[0-9a-f]{64}\Z")
SID=re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
ORDER_ID=re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
BUNDLE_FIELDS={"schema","source","role","asOf","snapshotSha256","pages","receipt"}
PAGE_FIELDS={"schema","role","limit","asOf","snapshotSha256","cursor","nextCursor","hasMore","orders"}
RECEIPT_FIELDS={"schema","role","asOf","snapshotSha256","verified","ordersCount"}
ORDER_FIELDS={"id","title","createdAt","role","deliveryStatus"}
V4_ORDER_FIELDS={"id","listingId","createdAt","deliveryStatus"}
OUT_FIELDS={"format","source","scope","snapshot_id","asOf",
           "snapshot_sha256","bundle_sha256","page_count","orders",
           "ledger_sha256","ledger_head_sha256"}
ALLOWED_STATUSES={"requested","arranged","picked_up","delivered","canceled",None}
MAX_BUNDLE=16*1024*1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _exact(data, keys, message):
    if type(data) is not dict or set(data)!=keys:
        raise ValueError(message)


def source_projection(path, trusted_bundle_sha):
    if not isinstance(trusted_bundle_sha,str) or not HEX.fullmatch(trusted_bundle_sha):
        raise ValueError("independently pinned bundle SHA-256 required")
    raw=_read_regular(path,MAX_BUNDLE)
    if digest(raw)!=trusted_bundle_sha:
        raise ValueError("downloaded Board bundle SHA-256 mismatch")
    bundle=_load_json(raw)
    return project_verified_bundle(bundle)


def project_verified_bundle(bundle):
    """Reuse exact v3 order/cursor/receipt validation for signed-source wrapper."""
    _exact(bundle,BUNDLE_FIELDS,"invalid verified export bundle envelope")
    if (type(bundle["schema"]) is not int or bundle["schema"] not in (3,4)
            or bundle["source"]!="cybra-ads/ledger/export-verified.json"
            or bundle["role"]!="all"
            or type(bundle["asOf"]) is not int or not 0<=bundle["asOf"]<2**53
            or not isinstance(bundle["snapshotSha256"],str)
            or not HEX.fullmatch(bundle["snapshotSha256"])):
        raise ValueError("unrecognized or filtered verified Board export")
    schema=bundle["schema"]
    pages=bundle["pages"]
    if type(pages) is not list or not 1<=len(pages)<=20:
        raise ValueError("missing, too many or invalid export pages")
    all_orders=[];seen=set();cursor=None;previous=None
    for idx,page in enumerate(pages):
        _exact(page,PAGE_FIELDS,"Board v3 page contract mismatch")
        if (type(page["schema"]) is not int or page["schema"]!=schema
                or page["role"]!="all"
                or type(page["limit"]) is not int or page["limit"]!=100
                or type(page["asOf"]) is not int or page["asOf"]!=bundle["asOf"]
                or page["snapshotSha256"]!=bundle["snapshotSha256"]
                or page["cursor"]!=cursor or type(page["hasMore"]) is not bool
                or page["hasMore"]!=(idx<len(pages)-1)):
            raise ValueError("Board page SHA marker, cursor or continuation differs")
        rows=page["orders"]
        if type(rows) is not list or len(rows)>100:
            raise ValueError("invalid Board page length")
        if page["hasMore"] and len(rows)!=100:
            raise ValueError("truncated nonterminal Board page")
        if not rows and (idx!=0 or len(pages)!=1):
            raise ValueError("unexpected empty Board page")
        for row in rows:
            _exact(row,V4_ORDER_FIELDS if schema==4 else ORDER_FIELDS,"invalid Board order fields")
            ident=row["id"]
            if not isinstance(ident,str) or not ORDER_ID.fullmatch(ident) or ident in seen:
                raise ValueError("duplicate or invalid Board order ID")
            if (type(row["createdAt"]) is not int or
                    not 0<=row["createdAt"]<2**53 or row["createdAt"]>bundle["asOf"]):
                raise ValueError("invalid Board order timestamp")
            if schema==4:
                if not isinstance(row["listingId"],str) or not ORDER_ID.fullmatch(row["listingId"]):
                    raise ValueError("invalid Board listing ID")
            elif (not isinstance(row["title"],str) or not row["title"] or
                  len(row["title"])>10000 or row["role"] not in ("buyer","seller")):
                raise ValueError("invalid private Board title or role")
            if row["deliveryStatus"] not in ALLOWED_STATUSES:
                raise ValueError("invalid Board delivery status")
            key=(row["createdAt"],ident)
            if previous is not None and not key<previous:
                raise ValueError("out-of-order Board pages")
            previous=key;seen.add(ident)
            # Reconstruct EXACT ECMAScript JSON.stringify key order.
            all_orders.append(
                {"id":ident,"listingId":row["listingId"],"createdAt":row["createdAt"],
                 "deliveryStatus":row["deliveryStatus"]} if schema==4 else
                {"id":ident,"title":row["title"],"createdAt":row["createdAt"],
                 "role":row["role"],"deliveryStatus":row["deliveryStatus"]})
        expected=(str(rows[-1]["createdAt"])+"."+rows[-1]["id"]) if page["hasMore"] else None
        if page["nextCursor"]!=expected:
            raise ValueError("forged or missing continuation cursor")
        cursor=expected
    if len(all_orders)>2000:
        raise ValueError("Board verified export exceeds safe 2000-order bound")
    receipt=bundle["receipt"]
    _exact(receipt,RECEIPT_FIELDS,"missing or invalid final source receipt")
    if (type(receipt["schema"]) is not int or receipt["schema"]!=schema
            or receipt["role"]!="all"
            or type(receipt["asOf"]) is not int or receipt["asOf"]!=bundle["asOf"]
            or receipt["snapshotSha256"]!=bundle["snapshotSha256"]
            or receipt["verified"] is not True
            or type(receipt["ordersCount"]) is not int
            or receipt["ordersCount"]!=len(all_orders)):
        raise ValueError("final Board revision recheck receipt mismatch")
    payload={"role":"all","asOf":bundle["asOf"],"orders":all_orders}
    if schema==4:
        payload={"schema":4,**payload}
    canonical=json.dumps(payload,ensure_ascii=False,separators=(",",":")).encode("utf-8")
    if digest(canonical)!=bundle["snapshotSha256"]:
        raise ValueError("Board source revision SHA-256 does not match complete pages")
    projections=[{"order_id":o["id"],"created_at":o["createdAt"],
                  **({"listing_id":o["listingId"]} if schema==4 else {"role":o["role"]}),
                  "delivery_status":o["deliveryStatus"]} for o in all_orders]
    return bundle,projections


def validate_order_journal(output,projection,ledger_sha256,ledger_head_sha256):
    """Independent audit of a real hash-chained Ledger order projection."""
    journal=_read_regular(output/"ledger.jsonl",100*1024*1024)
    if digest(journal)!=ledger_sha256:
        raise ValueError("Ledger journal SHA-256 mismatch")
    lines=journal.decode("utf-8").splitlines()
    if len(lines)!=len(projection):
        raise ValueError("Ledger record count differs from Board")
    previous="0"*64
    for i,(line,row) in enumerate(zip(lines,projection),1):
        record=_load_json(line)
        _exact(record,{"id","timestamp","kind","data","previous","hash"},
               "invalid Ledger journal schema")
        if (type(record["id"]) is not int or record["id"]!=i or
                not isinstance(record["timestamp"],str) or not record["timestamp"]
                or record["kind"]!="board_order_projection"
                or record["previous"]!=previous
                or type(record["data"]) is not dict
                or set(record["data"])!=set(row)
                or record["data"]!=row):
            raise ValueError("Ledger Board order ID, sequence or content mismatch")
        payload={k:v for k,v in record.items() if k!="hash"}
        expected=digest(json.dumps(payload,sort_keys=True,ensure_ascii=False,
                                   separators=(",",":")).encode("utf-8"))
        if record["hash"]!=expected:
            raise ValueError("Ledger order hash-chain verification failed")
        previous=expected
    if previous!=ledger_head_sha256:
        raise ValueError("Ledger journal head does not match output manifest")


def verify(bundle_file, trusted_bundle_sha, snapshot_id, destination):
    if not isinstance(snapshot_id,str) or not SID.fullmatch(snapshot_id):
        raise ValueError("invalid immutable snapshot ID")
    bundle,projection=source_projection(bundle_file,trusted_bundle_sha)
    output=Path(destination)
    if output.is_symlink() or not output.is_dir():
        raise ValueError("Ledger output must be a real directory")
    manifest=_load_json(_read_regular(output/"manifest.json",8192))
    _exact(manifest,OUT_FIELDS,"Ledger verified-source manifest mismatch")
    if (type(manifest["format"]) is not int or manifest["format"]!=3
            or manifest["source"]!=bundle["source"] or
            manifest["scope"]!="offline_revision_checked_only"
            or manifest["snapshot_id"]!=snapshot_id
            or type(manifest["asOf"]) is not int or manifest["asOf"]!=bundle["asOf"]
            or manifest["snapshot_sha256"]!=bundle["snapshotSha256"]
            or manifest["bundle_sha256"]!=trusted_bundle_sha
            or type(manifest["page_count"]) is not int
            or manifest["page_count"]!=len(bundle["pages"])
            or type(manifest["orders"]) is not int or manifest["orders"]!=len(projection)
            or not isinstance(manifest["ledger_sha256"],str) or
            not HEX.fullmatch(manifest["ledger_sha256"])
            or not isinstance(manifest["ledger_head_sha256"],str) or
            not HEX.fullmatch(manifest["ledger_head_sha256"])):
        raise ValueError("Ledger export manifest differs from Board revision")
    validate_order_journal(output,projection,manifest["ledger_sha256"],
                           manifest["ledger_head_sha256"])
    return {"status":"verified_offline","orders":len(projection),
            "pages":len(bundle["pages"]),"snapshot_sha256":bundle["snapshotSha256"],
            "source":"board_v3_downloaded_bundle","server_signature":"unverified",
            "account_live_sync":"unverified","real_money_posting":False}


def main():
    parser=argparse.ArgumentParser(description="Read-only validation of private v3 CYBRA Board revision bundle and Ledger")
    for arg in ("board_bundle","trusted_bundle_sha256","snapshot_id","ledger_snapshot"):
        parser.add_argument(arg)
    a=parser.parse_args()
    try:
        print(json.dumps(verify(a.board_bundle,a.trusted_bundle_sha256,
                                a.snapshot_id,a.ledger_snapshot),sort_keys=True))
    except (ValueError,OSError,UnicodeError,TypeError,json.JSONDecodeError) as exc:
        print(json.dumps({"status":"blocked","reason":str(exc)}),file=sys.stderr)
        raise SystemExit(1)


if __name__=="__main__":
    main()
