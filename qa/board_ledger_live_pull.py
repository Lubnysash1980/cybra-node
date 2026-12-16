#!/usr/bin/env python3
"""Read-only, authenticated HTTPS CYBRA Board -> signed, immutable Ledger.

No oai-authenticated-user-id spoofing, no fiat/token transfers, and no live
bank settlement. The remote server must have an owner-configured account-bound
read token AND an Ed25519 signing key; the Ledger device must independently pin
the current signer trust registry and expected account fingerprint.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import ssl
import stat
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from modules.smart_dump.golden_fixture_dump import _staged_destination
from qa.ledger_source_trust import import_registry_source,load_pinned_registry,resolve_trusted_signed_source
from qa.verify_board_ledger_import import _load_json, _read_regular
from qa.verify_board_ledger_attested import verify_signed_journal

HEX=re.compile(r"[a-f0-9]{64}\Z")
SID=re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
AGENT_PATH="/ledger/agent/export-attested.json"
MAX_PAGE_BYTES=2*1024*1024
MAX_PAGES=20


def validate_origin(origin):
    """Do not permit HTTP, embedded credentials, URLs with query or path."""
    if not isinstance(origin,str) or not origin or any(x in origin for x in "\r\n\t"):
        raise ValueError("HTTPS Board origin required")
    parsed=urllib.parse.urlsplit(origin)
    try:
        port=parsed.port
    except ValueError as exc:
        raise ValueError("invalid HTTPS Board port") from exc
    if (parsed.scheme!="https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.path not in ("","/")
            or parsed.query or parsed.fragment or port not in (None,443)):
        raise ValueError("Board source must be an HTTPS origin on port 443 without credentials")
    if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}",parsed.hostname):
        raise ValueError("invalid HTTPS Board hostname")
    return "https://"+parsed.hostname.lower()


def read_secret_token(path):
    source=Path(path)
    if source.is_symlink() or not source.is_file():
        raise ValueError("read-only token must be a regular private file")
    if os.name=="posix" and stat.S_IMODE(source.stat().st_mode)&0o077:
        raise ValueError("Ledger agent token file permissions must be 0600")
    raw=_read_regular(source,256)
    token=raw.decode("ascii").strip()
    if not HEX.fullmatch(token):
        raise ValueError("invalid Ledger agent token format")
    return token


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,request,fp,code,msg,headers,newurl):
        return None


def https_page(origin,token,params):
    """Strict HTTPS, no redirects (which could expose bearer tokens)."""
    if not HEX.fullmatch(token):
        raise ValueError("invalid agent token")
    if not isinstance(params,dict):
        raise ValueError("invalid export query")
    url=origin+AGENT_PATH+"?"+urllib.parse.urlencode(params)
    request=urllib.request.Request(url,headers={
        "Authorization":"Bearer "+token,
        "Accept":"application/json",
        "Cache-Control":"no-store",
        "User-Agent":"CYBRA-Ledger-ReadOnly/1",
    },method="GET")
    opener=urllib.request.build_opener(
        NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    try:
        with opener.open(request,timeout=12) as response:
            if response.status!=200:
                raise ValueError("Ledger signed source HTTP status not 200")
            if response.headers.get_content_type()!="application/json":
                raise ValueError("Ledger signed source returned non-JSON")
            payload=response.read(MAX_PAGE_BYTES+1)
    except urllib.error.HTTPError as exc:
        raise ValueError("Signed Board export rejected with HTTP "+str(exc.code)) from None
    except (urllib.error.URLError,TimeoutError) as exc:
        # Never include requests, auth headers or token values in error logs.
        raise ValueError("Signed Board HTTPS transport unavailable") from None
    if len(payload)>MAX_PAGE_BYTES:
        raise ValueError("Ledger export page exceeded safe byte limit")
    try:
        return _load_json(payload)
    except (ValueError,UnicodeError,json.JSONDecodeError) as exc:
        raise ValueError("Invalid signed Board HTTP JSON") from None


def gather_signed_export(origin,token,fetch=https_page,schema=3):
    """Gather a single revision. Never resume an interrupted/different revision."""
    if type(schema) is not int or schema not in (3,4):
        raise ValueError("unsupported Board schema")
    first=None
    pages=[]
    cursor=None
    complete=False
    for index in range(MAX_PAGES):
        query={"role":"all"}
        if schema==4:
            query["schema"]="4"
        if first is not None:
            query.update({
                "asOf":str(first["asOf"]),
                "snapshot":first["snapshotSha256"],
                "before":cursor,
            })
        page=fetch(origin,token,query)
        if type(page) is not dict or set(page)!={
                "schema","role","limit","asOf","snapshotSha256",
                "cursor","nextCursor","hasMore","orders"}:
            raise ValueError("source page response has an unexpected contract")
        if (type(page["schema"]) is not int or page["schema"]!=schema or
                page["role"]!="all" or type(page["limit"]) is not int or
                page["limit"]!=100 or
                type(page["asOf"]) is not int or page["asOf"]<0 or
                not isinstance(page["snapshotSha256"],str) or
                not HEX.fullmatch(page["snapshotSha256"]) or
                page["cursor"]!=cursor or
                type(page["hasMore"]) is not bool or
                type(page["orders"]) is not list or len(page["orders"])>100):
            raise ValueError("untrusted page cursor, role or SHA revision")
        if first is None:
            first=page
        if (page["asOf"]!=first["asOf"] or
                page["snapshotSha256"]!=first["snapshotSha256"]):
            raise ValueError("Board source revision changed between HTTPS requests")
        pages.append(page)
        if page["hasMore"] is False:
            if page["nextCursor"] is not None:
                raise ValueError("terminal Board page returned a cursor")
            complete=True
            break
        if len(page["orders"])!=100 or not isinstance(page["nextCursor"],str) or not page["nextCursor"]:
            raise ValueError("Board source page is truncated")
        cursor=page["nextCursor"]
    if not complete:
        raise ValueError("Board export exceeds safe 20-page / 2000-order bound")
    final_query={"role":"all","asOf":str(first["asOf"]),
                 "snapshot":first["snapshotSha256"],"finalize":"1"}
    if schema==4:
        final_query["schema"]="4"
    receipt=fetch(origin,token,final_query)
    if (type(receipt) is not dict or
            set(receipt)!={"schema","role","asOf","snapshotSha256",
                          "verified","ordersCount","attestation"} or
            type(receipt["schema"]) is not int or receipt["schema"]!=schema or
            receipt["role"]!="all" or receipt["verified"] is not True or
            type(receipt["asOf"]) is not int or receipt["asOf"]!=first["asOf"] or
            receipt["snapshotSha256"]!=first["snapshotSha256"] or
            type(receipt["ordersCount"]) is not int or
            receipt["ordersCount"]!=sum(len(p["orders"]) for p in pages) or
            type(receipt["attestation"]) is not dict):
        raise ValueError("complete signed Board source receipt mismatch")
    return {
        "schema":schema,"source":"cybra-ads/ledger/export-attested.json",
        "role":"all","asOf":first["asOf"],
        "snapshotSha256":first["snapshotSha256"],
        "pages":pages,"receipt":receipt,
    }


def pull_signed_ledger(origin,token_file,registry_file,registry_sha,
                       known_account_sha,snapshot_id,new_directory,fetch=https_page,schema=3):
    origin=validate_origin(origin)
    if not isinstance(registry_sha,str) or not HEX.fullmatch(registry_sha):
        raise ValueError("trusted policy SHA-256 required")
    if not isinstance(known_account_sha,str) or not HEX.fullmatch(known_account_sha):
        raise ValueError("owner-provided known account SHA-256 required")
    if not isinstance(snapshot_id,str) or not SID.fullmatch(snapshot_id):
        raise ValueError("new snapshot ID must be safe and unique")
    # Fail before network if the owner trust policy or destination is bad.
    load_pinned_registry(registry_file,registry_sha)
    token=read_secret_token(token_file)
    target=Path(new_directory)
    if target.exists() or target.is_symlink():
        raise FileExistsError("immutable Ledger output already exists")
    if not target.parent.is_dir():
        raise ValueError("Ledger destination parent directory missing")
    bundle=gather_signed_export(origin,token,fetch,schema)
    source_bytes=json.dumps(bundle,ensure_ascii=False,separators=(",",":")).encode("utf-8")
    source_pin=hashlib.sha256(source_bytes).hexdigest()
    with _staged_destination(target) as stage:
        source=stage/"signed-board-export.json"
        source.write_bytes(source_bytes)
        if os.name=="posix":
            source.chmod(0o600)
        # Pin all actual source rows against the operator's KEY/ACCOUNT policy.
        resolve_trusted_signed_source(source,source_pin,registry_file,registry_sha,
                                      known_account_sha)
        journal_dir=stage/"ledger"
        report=import_registry_source(source,source_pin,registry_file,registry_sha,
                                      known_account_sha,snapshot_id,journal_dir)
        # Re-open source and published Ledger from independent verifier.
        pem,kid,entry,_=resolve_trusted_signed_source(
            source,source_pin,registry_file,registry_sha,known_account_sha)
        independent=verify_signed_journal(
            source,source_pin,pem,kid,snapshot_id,journal_dir,
            known_account_sha,entry["spkiSha256"])
        if independent["status"]!="signed_source_and_ledger_verified_offline":
            raise ValueError("read-only HTTPS Board source / Ledger verification failed")
        metadata={
            "format":1,"source_origin":origin,
            "transport":"https_read_only_agent",
            "snapshot_id":snapshot_id,
            "source_bundle_sha256":source_pin,
            "trust_registry_sha256":registry_sha,
            "expected_account_sha256":known_account_sha,
            "orders":report["orders"],
            "financial_posting":False,
            "production_server_deployment_verified_by_ci":False,
        }
        (stage/"transport.json").write_text(
            json.dumps(metadata,sort_keys=True,separators=(",",":"))+"\n",
            encoding="utf-8")
    return {
        "status":"signed_source_and_ledger_staged",
        "source_origin":origin,
        "orders":report["orders"],
        "source_sha256":source_pin,
        "snapshot_id":snapshot_id,
        "destination":str(target),
        "signature_verified":True,
        "read_only":True,
        "financial_posting":False,
        "production_access_provisioning":"not_checked_by_ci",
    }


def main():
    p=argparse.ArgumentParser(description="Fetch authenticated, signed CYBRA Board orders to a new immutable Ledger snapshot")
    for name in ("https_board_origin","private_agent_token_file",
                 "trusted_policy_json","independent_policy_sha256",
                 "expected_account_sha256","snapshot_id","new_output_directory"):
        p.add_argument(name)
    p.add_argument("--schema",type=int,choices=(3,4),default=3)
    a=p.parse_args()
    try:
        print(json.dumps(pull_signed_ledger(a.https_board_origin,
            a.private_agent_token_file,a.trusted_policy_json,
            a.independent_policy_sha256,a.expected_account_sha256,
            a.snapshot_id,a.new_output_directory,schema=a.schema),sort_keys=True))
    except (ValueError,OSError,UnicodeError,TypeError,json.JSONDecodeError) as exc:
        print(json.dumps({"status":"blocked","reason":str(exc)}),file=sys.stderr)
        raise SystemExit(1)


if __name__=="__main__":
    main()
