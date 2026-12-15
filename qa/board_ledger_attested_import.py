#!/usr/bin/env python3
"""Import independently signed CYBRA Board export to an immutable local Ledger.

Requires an operator-pinned Ed25519 PEM PUBLIC key; never accepts a public key
supplied inside the same untrusted Board bundle. No private credentials or
financial balances are stored in the order journal.
"""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from modules.cybra_ledger.journal import Ledger
from modules.smart_dump.golden_fixture_dump import _staged_destination,sha256
from qa.verify_board_ledger_attested import verified_source,verify_signed_journal

SID=re.compile(r"[A-Za-z0-9_-]{1,64}\Z")


def import_attested(bundle_file,bundle_sha256,trusted_public_key,expected_key_id,
                    snapshot_id,destination,expected_account_sha256=None,
                    expected_spki_sha256=None):
    if not isinstance(snapshot_id,str) or not SID.fullmatch(snapshot_id):
        raise ValueError("invalid new signed Ledger snapshot ID")
    source,target=Path(bundle_file),Path(destination)
    if source.resolve()==target.resolve() or not target.parent.is_dir():
        raise ValueError("source and target must be separate private local files")
    if target.exists() or target.is_symlink():
        raise FileExistsError("immutable signed Ledger snapshot already exists")
    source_document,orders,proof=verified_source(
        source,bundle_sha256,trusted_public_key,expected_key_id,
        expected_account_sha256,expected_spki_sha256)
    with _staged_destination(target) as stage:
        journal=stage/"ledger.jsonl"
        ledger=Ledger(journal)
        if not orders:
            journal.touch(mode=0o600)
        for order in orders:
            ledger.append("board_order_projection",order)
        entries=ledger.verify()
        manifest={
            "format":4,
            "source":"cybra-ads/ledger/export-attested.json",
            "scope":"offline_ed25519_attested",
            "snapshot_id":snapshot_id,
            "snapshot_sha256":proof["snapshot_sha256"],
            "bundle_sha256":bundle_sha256,
            "key_id":expected_key_id,
            "account_sha256":proof["account_sha256"],
            "receipt_sha256":proof["source_receipt_sha256"],
            "orders":len(orders),
            "ledger_sha256":sha256(journal),
            "ledger_head_sha256":entries[-1]["hash"] if entries else "0"*64,
        }
        (stage/"manifest.json").write_text(
            json.dumps(manifest,sort_keys=True,ensure_ascii=False,separators=(",",":"))+"\n",
            encoding="utf-8")
        verified=verify_signed_journal(
            source,bundle_sha256,trusted_public_key,expected_key_id,
            snapshot_id,stage,expected_account_sha256,expected_spki_sha256)
        if verified["status"]!="signed_source_and_ledger_verified_offline":
            raise ValueError("Ed25519 source and Ledger validation did not pass")
    return {"status":"staged_signed_source_offline","orders":len(orders),
            "snapshot_sha256":proof["snapshot_sha256"],
            "key_id":expected_key_id,"destination":str(target),
            "server_key_provisioning":"not_verified_by_ci",
            "live_board_sync":"unverified",
            "bank_settlement":False}


def main():
    p=argparse.ArgumentParser(description="Import signed CYBRA Board JSON into immutable local Ledger")
    for name in ("signed_bundle","recorded_sha256","trusted_ed25519_public_pem",
                 "trusted_key_id","new_snapshot_id","new_snapshot_directory"):
        p.add_argument(name)
    p.add_argument("--expected-account-sha256")
    a=p.parse_args()
    try:
        result=import_attested(a.signed_bundle,a.recorded_sha256,
            a.trusted_ed25519_public_pem,a.trusted_key_id,
            a.new_snapshot_id,a.new_snapshot_directory,a.expected_account_sha256)
        print(json.dumps(result,sort_keys=True))
    except (ValueError,OSError,TypeError,UnicodeError,json.JSONDecodeError) as exc:
        print(json.dumps({"status":"blocked","reason":str(exc)}),file=sys.stderr)
        raise SystemExit(1)


if __name__=="__main__":
    main()
