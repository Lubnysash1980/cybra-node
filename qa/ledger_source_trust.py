#!/usr/bin/env python3
"""Operator-pinned Ed25519 trust registry for CYBRA Ledger order imports.

Keys are never learned from a downloaded bundle. A separately recorded SHA-256
pins the *entire local trust policy*; each listed public key is also pinned by
its DER SubjectPublicKeyInfo SHA-256. Revoked keys always fail closed.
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
from qa.verify_board_ledger_attested import verified_source,verify_signed_journal
from qa.board_ledger_attested_import import import_attested

from cryptography.hazmat.primitives.serialization import (
    load_pem_public_key, Encoding, PublicFormat
)
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

HASH=re.compile(r"[0-9a-f]{64}\Z")
KEY_ID=re.compile(r"[A-Za-z0-9._-]{1,64}\Z")
PUBLIC_FILE=re.compile(r"[A-Za-z0-9._-]{1,128}\.pem\Z")
POLICY_FIELDS={"format","purpose","minimumIssuedAt","keys"}
KEY_FIELDS={"keyId","publicPemFile","spkiSha256","status","notBefore","notAfter"}
PURPOSE="CYBRA_LEDGER_SOURCE_TRUST_V1"


def load_pinned_registry(path, expected_sha256):
    if not isinstance(expected_sha256,str) or not HASH.fullmatch(expected_sha256):
        raise ValueError("independently pinned trust policy SHA-256 required")
    source=Path(path)
    if source.is_symlink() or source.parent.is_symlink():
        raise ValueError("trust policy path is symbolic")
    raw=_read_regular(source,16384)
    if hashlib.sha256(raw).hexdigest()!=expected_sha256:
        raise ValueError("trust policy SHA-256 differs from independent pin")
    policy=_load_json(raw)
    if (type(policy) is not dict or set(policy)!=POLICY_FIELDS or
            type(policy["format"]) is not int or policy["format"]!=1 or
            policy["purpose"]!=PURPOSE or
            type(policy["minimumIssuedAt"]) is not int or
            not 0<=policy["minimumIssuedAt"]<2**53 or
            type(policy["keys"]) is not list or
            not 1<=len(policy["keys"])<=32):
        raise ValueError("invalid trust registry format")
    entries={}
    for key in policy["keys"]:
        if type(key) is not dict or set(key)!=KEY_FIELDS:
            raise ValueError("invalid trusted key policy entry")
        key_id=key["keyId"]
        if (not isinstance(key_id,str) or not KEY_ID.fullmatch(key_id) or
                key_id in entries or
                not isinstance(key["publicPemFile"],str) or
                not PUBLIC_FILE.fullmatch(key["publicPemFile"]) or
                not isinstance(key["spkiSha256"],str) or
                not HASH.fullmatch(key["spkiSha256"]) or
                key["status"] not in ("active","retired","revoked") or
                type(key["notBefore"]) is not int or
                not 0<=key["notBefore"]<2**53 or
                (key["notAfter"] is not None and (
                    type(key["notAfter"]) is not int or
                    not key["notBefore"]<=key["notAfter"]<2**53)) or
                (key["status"]=="retired" and key["notAfter"] is None)):
            raise ValueError("invalid or duplicated trusted key metadata")
        entries[key_id]=key
    return policy,entries


def _claimed_signature_metadata(bundle_file, bundle_sha256):
    if not isinstance(bundle_sha256,str) or not HASH.fullmatch(bundle_sha256):
        raise ValueError("signed Board source SHA-256 required")
    raw=_read_regular(bundle_file,16*1024*1024)
    if hashlib.sha256(raw).hexdigest()!=bundle_sha256:
        raise ValueError("signed bundle SHA-256 mismatch")
    doc=_load_json(raw)
    if type(doc) is not dict or type(doc.get("receipt")) is not dict:
        raise ValueError("missing signed Board source receipt")
    att=doc["receipt"].get("attestation")
    if type(att) is not dict or not isinstance(att.get("keyId"),str):
        raise ValueError("signed source key selector missing")
    # Untrusted identifier is used ONLY to look up a pre-pinned local key;
    # Ed25519 verifies the claim after selection, never trusts its content.
    return att["keyId"]


def _key_for_claim(registry_path, entry):
    pem_file=Path(registry_path).parent/entry["publicPemFile"]
    if pem_file.is_symlink():
        raise ValueError("trusted public PEM symlink not allowed")
    pem=_read_regular(pem_file,4096)
    public=load_pem_public_key(pem)
    if not isinstance(public,Ed25519PublicKey):
        raise ValueError("registry public key must be Ed25519")
    actual=hashlib.sha256(public.public_bytes(
        Encoding.DER, PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    if actual!=entry["spkiSha256"]:
        raise ValueError("registry public key fingerprint mismatch")
    return pem_file


def resolve_trusted_signed_source(bundle_file,bundle_sha256,registry_file,
                                  pinned_registry_sha256,expected_account_sha256):
    if not isinstance(expected_account_sha256,str) or not HASH.fullmatch(expected_account_sha256):
        raise ValueError("independently known account fingerprint required")
    policy,keys=load_pinned_registry(registry_file,pinned_registry_sha256)
    kid=_claimed_signature_metadata(bundle_file,bundle_sha256)
    if kid not in keys:
        raise ValueError("unknown source signer in pinned trust policy")
    entry=keys[kid]
    if entry["status"]=="revoked":
        raise ValueError("source signing key is revoked")
    pem=_key_for_claim(registry_file,entry)
    doc,rows,evidence=verified_source(
        bundle_file,bundle_sha256,pem,kid,expected_account_sha256,
        entry["spkiSha256"])
    claims=_load_json(doc["receipt"]["attestation"]["payload"].encode("utf-8"))
    issued=claims["issuedAt"]
    if (issued<policy["minimumIssuedAt"] or issued<entry["notBefore"] or
            (entry["notAfter"] is not None and issued>entry["notAfter"])):
        raise ValueError("source signature issuance outside trusted key lifetime")
    evidence["trust_registry_sha256"]=pinned_registry_sha256
    evidence["trust_key_status"]=entry["status"]
    evidence["source_issue_time"]=issued
    return pem,kid,entry,evidence


def verify_registry_source(bundle_file,bundle_sha256,registry_file,
                           registry_sha256,account_sha256):
    _,_,_,result=resolve_trusted_signed_source(
        bundle_file,bundle_sha256,registry_file,registry_sha256,account_sha256)
    return {"status":"trusted_source_verified_offline",
            "key_id":result["key_id"],
            "key_status":result["trust_key_status"],
            "source_issued_at":result["source_issue_time"],
            "registry_sha256":registry_sha256,
            "orders":result["orders"],
            "live_authenticated_transport":"unverified",
            "financial_posting":False}


def import_registry_source(bundle_file,bundle_sha256,registry_file,
                           registry_sha256,account_sha256,snapshot_id,destination):
    pem,key_id,entry,_=resolve_trusted_signed_source(
        bundle_file,bundle_sha256,registry_file,registry_sha256,account_sha256)
    output=import_attested(bundle_file,bundle_sha256,pem,key_id,
                           snapshot_id,destination,account_sha256,
                           entry["spkiSha256"])
    # Recheck the revocation policy and source signature after publication.
    # If the operator changes the trust policy, refuse success rather than
    # claiming a valid current authorization.
    resolve_trusted_signed_source(bundle_file,bundle_sha256,
                                  registry_file,registry_sha256,account_sha256)
    verify_signed_journal(bundle_file,bundle_sha256,pem,key_id,
                          snapshot_id,destination,account_sha256,
                          entry["spkiSha256"])
    output["trust_registry_sha256"]=registry_sha256
    output["trust_key_status"]=entry["status"]
    output["status"]="staged_pinned_trust_registry_offline"
    return output


def main():
    parser=argparse.ArgumentParser(description="Pinned Ed25519 trust and revocation gate for private Board exports")
    parser.add_argument("operation",choices=("verify","import","audit"))
    parser.add_argument("signed_bundle")
    parser.add_argument("bundle_sha256")
    parser.add_argument("trusted_policy_json")
    parser.add_argument("independently_pinned_policy_sha256")
    parser.add_argument("expected_account_sha256")
    parser.add_argument("--snapshot-id")
    parser.add_argument("--ledger-folder")
    args=parser.parse_args()
    try:
        if args.operation=="verify":
            result=verify_registry_source(args.signed_bundle,args.bundle_sha256,
                args.trusted_policy_json,args.independently_pinned_policy_sha256,
                args.expected_account_sha256)
        else:
            if not args.snapshot_id or not args.ledger_folder:
                raise ValueError("import/audit require --snapshot-id and --ledger-folder")
            if args.operation=="import":
                result=import_registry_source(args.signed_bundle,args.bundle_sha256,
                    args.trusted_policy_json,args.independently_pinned_policy_sha256,
                    args.expected_account_sha256,args.snapshot_id,args.ledger_folder)
            else:
                pem,key_id,entry,_=resolve_trusted_signed_source(
                    args.signed_bundle,args.bundle_sha256,args.trusted_policy_json,
                    args.independently_pinned_policy_sha256,args.expected_account_sha256)
                result=verify_signed_journal(args.signed_bundle,args.bundle_sha256,
                    pem,key_id,args.snapshot_id,args.ledger_folder,
                    args.expected_account_sha256,entry["spkiSha256"])
                result["trust_registry_sha256"]=args.independently_pinned_policy_sha256
        print(json.dumps(result,sort_keys=True))
    except (ValueError,OSError,TypeError,UnicodeError,json.JSONDecodeError) as exc:
        print(json.dumps({"status":"blocked","reason":str(exc)}),file=sys.stderr)
        raise SystemExit(1)


if __name__=="__main__":
    main()
