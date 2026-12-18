#!/usr/bin/env python3
"""Reconcile CYBRA Board's independently downloaded browser export against
the machine-agent Ed25519-signed immutable Ledger snapshot.

Two access channels must be captured independently by the owner. Because both
channels normally read the same Board database, the result proves a cross-
channel CONTENT match, not independent database provenance or live settlement.
No order titles, user IDs, tokens, keys or private data are printed or stored
in the optional immutable evidence receipt.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from qa.verify_board_ledger_import import _load_json,_read_regular
from qa.verify_board_ledger_verified import source_projection,_exact,HEX
from qa.verify_board_ledger_attested import verify_signed_journal
from qa.ledger_source_trust import resolve_trusted_signed_source
from modules.smart_dump.golden_fixture_dump import _staged_destination

TRANSPORT_FIELDS={
    "format","source_origin","transport","snapshot_id","source_bundle_sha256",
    "trust_registry_sha256","expected_account_sha256","orders","financial_posting",
    "production_server_deployment_verified_by_ci",
}
SNAPSHOT_ID=re.compile(r"[A-Za-z0-9_-]{1,64}\Z")


def _exact_orders(bundle):
    """Compare private titles in memory but never include them in the report."""
    return [row for page in bundle["pages"] for row in page["orders"]]


def reconcile_two_channels(snapshot_directory, browser_bundle,
                           externally_pinned_browser_sha256,
                           registry_file,registry_sha256,expected_account_sha256,
                           snapshot_id):
    snapshot=Path(snapshot_directory)
    if snapshot.is_symlink() or not snapshot.is_dir():
        raise ValueError("private Ledger snapshot is unavailable")
    if not isinstance(snapshot_id,str) or not SNAPSHOT_ID.fullmatch(snapshot_id):
        raise ValueError("invalid Ledger snapshot ID")
    if not isinstance(registry_sha256,str) or not HEX.fullmatch(registry_sha256):
        raise ValueError("independently trusted registry SHA-256 required")
    if not isinstance(expected_account_sha256,str) or not HEX.fullmatch(expected_account_sha256):
        raise ValueError("known account SHA-256 required")

    meta=_load_json(_read_regular(snapshot/"transport.json",8192))
    _exact(meta,TRANSPORT_FIELDS,"unexpected Ledger HTTPS transport metadata")
    if (type(meta["format"]) is not int or meta["format"]!=1 or
            meta["transport"]!="https_read_only_agent" or
            meta["snapshot_id"]!=snapshot_id or
            meta["trust_registry_sha256"]!=registry_sha256 or
            meta["expected_account_sha256"]!=expected_account_sha256 or
            not isinstance(meta["source_bundle_sha256"],str) or
            not HEX.fullmatch(meta["source_bundle_sha256"]) or
            type(meta["orders"]) is not int or not 0<=meta["orders"]<=2000 or
            meta["financial_posting"] is not False or
            meta["production_server_deployment_verified_by_ci"] is not False or
            not isinstance(meta["source_origin"],str) or
            not meta["source_origin"].startswith("https://")):
        raise ValueError("Ledger transport manifest not pinned to source and account")

    signed_file=snapshot/"signed-board-export.json"
    pem,kid,entry,proof=resolve_trusted_signed_source(
        signed_file,meta["source_bundle_sha256"],registry_file,
        registry_sha256,expected_account_sha256)
    independent=verify_signed_journal(
        signed_file,meta["source_bundle_sha256"],pem,kid,snapshot_id,
        snapshot/"ledger",expected_account_sha256,entry["spkiSha256"])
    if independent["status"]!="signed_source_and_ledger_verified_offline":
        raise ValueError("Ledger independent signed source audit failed")

    # Browser file is another independently authenticated path, with its own
    # owner-recorded SHA-256. Reusing the signed agent file as input fails
    # its different source format and absence of the unsigned receipt.
    browser_doc,browser_projection=source_projection(
        browser_bundle,externally_pinned_browser_sha256)
    signed_doc=_load_json(_read_regular(signed_file,16*1024*1024))

    if browser_doc["schema"]!=signed_doc["schema"]:
        raise ValueError("Board export versions differ")
    if (len(browser_projection)!=meta["orders"] or
            proof["orders"]!=meta["orders"]):
        raise ValueError("different Board order counts between access channels")
    if _exact_orders(browser_doc)!=_exact_orders(signed_doc):
        raise ValueError("Board order IDs, order, status, role, time or private title differ")
    if browser_projection!=[
            {"order_id":o["id"],"created_at":o["createdAt"],
             **({"listing_id":o["listingId"]} if signed_doc["schema"]==4 else {"role":o["role"]}),
             "delivery_status":o["deliveryStatus"]}
            for o in _exact_orders(signed_doc)]:
        raise ValueError("Ledger and browser order projections differ")

    return {
        "format":1,
        "status":"cross_channel_content_matched",
        "snapshot_id":snapshot_id,
        "orders":meta["orders"],
        "signed_source_sha256":meta["source_bundle_sha256"],
        "browser_source_sha256":externally_pinned_browser_sha256,
        "trusted_policy_sha256":registry_sha256,
        "account_sha256":expected_account_sha256,
        "source_origin":meta["source_origin"],
        "same_underlying_database":"not_independently_excluded",
        "signed_machine_source":"ed25519_verified",
        "browser_source_authorization":"owner_obtained_externally_not_proven_by_hash",
        "money_moved":False,
        "production_golden_smart_dump":"unverified",
    }


def stage_reconciliation(snapshot_directory,browser_bundle,
                         browser_sha256,registry_file,registry_sha256,
                         account_sha256,snapshot_id,new_evidence_directory):
    report=reconcile_two_channels(
        snapshot_directory,browser_bundle,browser_sha256,
        registry_file,registry_sha256,account_sha256,snapshot_id)
    new_dir=Path(new_evidence_directory)
    if new_dir.exists() or new_dir.is_symlink() or not new_dir.parent.is_dir():
        raise ValueError("new reconciliation evidence directory must not already exist")
    with _staged_destination(new_dir) as staging:
        raw=json.dumps(report,sort_keys=True,ensure_ascii=False,
                       separators=(",",":")).encode("utf-8")+b"\n"
        (staging/"reconciliation.json").write_bytes(raw)
        if _load_json(_read_regular(staging/"reconciliation.json",8192))!=report:
            raise ValueError("staged reconciliation evidence differs")
    digest=hashlib.sha256((new_dir/"reconciliation.json").read_bytes()).hexdigest()
    return {"status":"staged_cross_channel_evidence","orders":report["orders"],
            "evidence_sha256":digest,"destination":str(new_dir),
            "source_provenance":"two_channels_one_underlying_board_database",
            "live_financial_settlement":False}


def main():
    p=argparse.ArgumentParser(description="Independently cross-check private Board browser full export against signed Ledger HTTP snapshot")
    for a in ("signed_https_ledger_snapshot","separately_downloaded_browser_bundle",
              "browser_bundle_sha256","trusted_registry_json","trusted_registry_sha256",
              "known_account_sha256","snapshot_id"):
        p.add_argument(a)
    p.add_argument("--new-evidence-directory")
    args=p.parse_args()
    try:
        a=(args.signed_https_ledger_snapshot,args.separately_downloaded_browser_bundle,
           args.browser_bundle_sha256,args.trusted_registry_json,
           args.trusted_registry_sha256,args.known_account_sha256,args.snapshot_id)
        result=(stage_reconciliation(*a,args.new_evidence_directory)
                if args.new_evidence_directory else reconcile_two_channels(*a))
        print(json.dumps(result,sort_keys=True))
    except (OSError,ValueError,TypeError,UnicodeError,json.JSONDecodeError) as exc:
        print(json.dumps({"status":"blocked","reason":str(exc)}),file=sys.stderr)
        raise SystemExit(1)


if __name__=="__main__":
    main()
