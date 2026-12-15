#!/usr/bin/env python3
"""Verify controlled changes to independently pinned CYBRA Ledger trust policies.

A trusted operator supplies SHA-256 for BOTH the previous and the candidate
policy through a separate channel. This is a local transition proof; it is
not an automatically updated remote revocation service or hardware rollback
protection. Never silently accept a signer revived from revocation.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from qa.ledger_source_trust import load_pinned_registry, _key_for_claim
from qa.verify_board_ledger_import import _load_json, _read_regular
from modules.smart_dump.golden_fixture_dump import _staged_destination

STATUSES={"active":0,"retired":1,"revoked":2}
RECEIPT_KEYS={
    "format","purpose","previous_policy_sha256","next_policy_sha256",
    "minimum_issued_at_before","minimum_issued_at_after",
    "added_key_ids","retired_key_ids","revoked_key_ids","unchanged_key_ids",
}
PURPOSE="CYBRA_LEDGER_TRUST_TRANSITION_V1"


def validate_transition(previous_file, previous_pin, next_file, next_pin):
    old,old_keys=load_pinned_registry(previous_file,previous_pin)
    current,new_keys=load_pinned_registry(next_file,next_pin)
    if previous_pin==next_pin:
        raise ValueError("no new trust policy revision to activate")
    if current["minimumIssuedAt"]<old["minimumIssuedAt"]:
        raise ValueError("trust policy replay floor cannot decrease")
    if not set(old_keys).issubset(new_keys):
        raise ValueError("trusted key ID or revoked tombstone removed")
    added=[];retired=[];revoked=[];unchanged=[]
    for key_id,entry in new_keys.items():
        if key_id not in old_keys:
            if entry["status"]!="active":
                raise ValueError("newly registered signing key must start active")
            if entry["notBefore"]<old["minimumIssuedAt"]:
                raise ValueError("new key validity begins before existing replay floor")
            added.append(key_id)
        else:
            earlier=old_keys[key_id]
            if entry["spkiSha256"]!=earlier["spkiSha256"]:
                raise ValueError("signer public key changed under existing key ID")
            if entry["notBefore"]<earlier["notBefore"]:
                raise ValueError("signer start time moved backward")
            if STATUSES[entry["status"]]<STATUSES[earlier["status"]]:
                raise ValueError("retired or revoked signing key revived")
            if earlier["notAfter"] is not None:
                if entry["notAfter"] is None or entry["notAfter"]>earlier["notAfter"]:
                    raise ValueError("existing signing key expiration was extended")
            if earlier["status"]=="active" and entry["status"]=="retired":
                retired.append(key_id)
            elif entry["status"]=="revoked" and earlier["status"]!="revoked":
                revoked.append(key_id)
            else:
                unchanged.append(key_id)
        # A revoked tombstone does not require retaining its PEM file, but
        # each nonrevoked key must exist locally and match its original SPKI.
        if entry["status"]!="revoked":
            _key_for_claim(next_file,entry)
    if not (added or retired or revoked or current["minimumIssuedAt"]>old["minimumIssuedAt"]):
        # A planned key expiration shortening counts as a valid policy change.
        if not any(new_keys[k]!=old_keys[k] for k in old_keys):
            raise ValueError("policy revision makes no trust-policy change")
    return {
        "format":1,"purpose":PURPOSE,
        "previous_policy_sha256":previous_pin,
        "next_policy_sha256":next_pin,
        "minimum_issued_at_before":old["minimumIssuedAt"],
        "minimum_issued_at_after":current["minimumIssuedAt"],
        "added_key_ids":sorted(added),
        "retired_key_ids":sorted(retired),
        "revoked_key_ids":sorted(revoked),
        "unchanged_key_ids":sorted(unchanged),
    }


def stage_transition(previous_file,previous_pin,next_file,next_pin,new_directory):
    report=validate_transition(previous_file,previous_pin,next_file,next_pin)
    destination=Path(new_directory)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("trust transition receipt destination already exists")
    if not destination.parent.is_dir():
        raise ValueError("new trust transition directory parent missing")
    if destination.resolve() in {Path(previous_file).resolve(),Path(next_file).resolve()}:
        raise ValueError("trust transition must not overwrite source policy")
    with _staged_destination(destination) as stage:
        evidence=stage/"transition.json"
        evidence.write_text(json.dumps(report,sort_keys=True,
                          separators=(",",":"))+"\n",encoding="utf-8")
        check=_load_json(_read_regular(evidence,8192))
        if check!=report:
            raise ValueError("transition receipt staged data changed")
    evidence_sha=hashlib.sha256((destination/"transition.json").read_bytes()).hexdigest()
    return {"status":"staged_offline_operator_review","receipt_sha256":evidence_sha,
            "previous_policy_sha256":previous_pin,"next_policy_sha256":next_pin,
            "destination":str(destination),"live_policy_activated":False}


def audit_transition(previous_file,previous_pin,next_file,next_pin,receipt_directory,
                     independently_pinned_receipt_sha):
    if not isinstance(independently_pinned_receipt_sha,str) or len(independently_pinned_receipt_sha)!=64:
        raise ValueError("independently pinned transition receipt SHA-256 required")
    folder=Path(receipt_directory)
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("trust transition directory unavailable")
    receipt=_read_regular(folder/"transition.json",8192)
    if hashlib.sha256(receipt).hexdigest()!=independently_pinned_receipt_sha:
        raise ValueError("trust transition receipt SHA-256 mismatch")
    found=_load_json(receipt)
    if found!=validate_transition(previous_file,previous_pin,next_file,next_pin):
        raise ValueError("trust transition receipt does not match source policies")
    return {"status":"verified_offline_transition",
            "receipt_sha256":independently_pinned_receipt_sha,
            "previous_policy_sha256":previous_pin,"next_policy_sha256":next_pin,
            "live_policy_activated":False}


def main():
    parser=argparse.ArgumentParser(description="Fail-closed CYBRA Ledger signer-trust transition review")
    parser.add_argument("operation",choices=("verify","stage","audit"))
    parser.add_argument("previous_policy")
    parser.add_argument("previous_sha256")
    parser.add_argument("candidate_policy")
    parser.add_argument("candidate_sha256")
    parser.add_argument("--new-directory")
    parser.add_argument("--receipt-sha256")
    args=parser.parse_args()
    try:
        if args.operation=="verify":
            result=validate_transition(args.previous_policy,args.previous_sha256,
                                       args.candidate_policy,args.candidate_sha256)
        elif args.operation=="stage":
            if not args.new_directory:
                raise ValueError("--new-directory required for staging")
            result=stage_transition(args.previous_policy,args.previous_sha256,
                                    args.candidate_policy,args.candidate_sha256,
                                    args.new_directory)
        else:
            if not args.new_directory or not args.receipt_sha256:
                raise ValueError("--new-directory and --receipt-sha256 required for audit")
            result=audit_transition(args.previous_policy,args.previous_sha256,
                                    args.candidate_policy,args.candidate_sha256,
                                    args.new_directory,args.receipt_sha256)
        print(json.dumps(result,sort_keys=True))
    except (ValueError,OSError,TypeError,UnicodeError,json.JSONDecodeError) as exc:
        print(json.dumps({"status":"blocked","reason":str(exc)}),file=sys.stderr)
        raise SystemExit(1)


if __name__=="__main__":
    main()
