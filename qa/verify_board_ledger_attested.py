#!/usr/bin/env python3
"""Independent Ed25519 source-signature verification for CYBRA Board Ledger.

The trusted public key is an OPERATOR-PINNED local PEM, never obtained from
the user-provided Board JSON. Signing keys/credentials must stay off Git.
No financial settlement or live account synchronization is performed.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from qa.verify_board_ledger_import import _load_json,_read_regular
from qa.verify_board_ledger_verified import (
    project_verified_bundle,digest,_exact,
)

try:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.serialization import (load_pem_public_key, Encoding, PublicFormat)
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
except ImportError as exc:
    raise RuntimeError("Install qa/requirements-signed-export.txt to verify Ed25519") from exc

HEX=re.compile(r"[a-f0-9]{64}\Z")
KEY_ID=re.compile(r"[A-Za-z0-9._-]{1,64}\Z")
SIG=re.compile(r"[A-Za-z0-9_-]{86}\Z")
ROOT_FIELDS={"schema","source","role","asOf","snapshotSha256","pages","receipt"}
RECEIPT_FIELDS={"schema","role","asOf","snapshotSha256","verified","ordersCount","attestation"}
ATT_FIELDS={"format","algorithm","keyId","payload","signatureBase64Url"}
CLAIMS={"domain","version","alg","keyId","role","asOf","snapshotSha256",
        "ordersCount","accountSha256","issuedAt"}
TRUSTED_SOURCE="cybra-ads/ledger/export-attested.json"
DOMAIN="CYBRA_LEDGER_SOURCE_ATTESTATION_V1"


def verified_source(bundle_file,bundle_sha256,trusted_public_key,expected_key_id,
                    expected_account_sha256=None,expected_spki_sha256=None):
    if not isinstance(bundle_sha256,str) or not HEX.fullmatch(bundle_sha256):
        raise ValueError("separately recorded downloaded bundle SHA-256 required")
    if not isinstance(expected_key_id,str) or not KEY_ID.fullmatch(expected_key_id):
        raise ValueError("expected trusted signing key ID required")
    if expected_account_sha256 is not None and (
            not isinstance(expected_account_sha256,str) or
            not HEX.fullmatch(expected_account_sha256)):
        raise ValueError("invalid expected account fingerprint")
    if expected_spki_sha256 is not None and (
            not isinstance(expected_spki_sha256,str) or
            not HEX.fullmatch(expected_spki_sha256)):
        raise ValueError("invalid trusted public key fingerprint")
    raw=_read_regular(bundle_file,16*1024*1024)
    if digest(raw)!=bundle_sha256:
        raise ValueError("signed Board bundle SHA-256 mismatch")
    document=_load_json(raw)
    _exact(document,ROOT_FIELDS,"invalid source-signed Board bundle structure")
    if document["source"]!=TRUSTED_SOURCE:
        raise ValueError("source is not the Ed25519 Board export endpoint")
    schema=document["schema"]
    if type(schema) is not int or schema not in (3,4):
        raise ValueError("unsupported signed Board schema")
    receipt=document["receipt"]
    _exact(receipt,RECEIPT_FIELDS,"missing source signature on final receipt")
    att=receipt["attestation"]
    _exact(att,ATT_FIELDS,"invalid Ed25519 attestation schema")
    if (type(att["format"]) is not int or att["format"]!=1 or
            att["algorithm"]!="Ed25519" or att["keyId"]!=expected_key_id or
            not isinstance(att["payload"],str) or
            len(att["payload"].encode("utf-8"))>4096 or
            not isinstance(att["signatureBase64Url"],str) or
            not SIG.fullmatch(att["signatureBase64Url"])):
        raise ValueError("unknown signing key, algorithm or malformed signature")
    claims=_load_json(att["payload"].encode("utf-8"))
    _exact(claims,CLAIMS,"source attestation claim set mismatch")
    if (claims["domain"]!=(DOMAIN if schema==3 else "CYBRA_LEDGER_SOURCE_ATTESTATION_V2") or
            type(claims["version"]) is not int or claims["version"]!=(1 if schema==3 else 2) or
            claims["alg"]!="Ed25519" or claims["keyId"]!=expected_key_id or
            claims["role"]!=receipt["role"] or
            type(claims["asOf"]) is not int or claims["asOf"]!=receipt["asOf"] or
            claims["snapshotSha256"]!=receipt["snapshotSha256"] or
            type(claims["ordersCount"]) is not int or
            claims["ordersCount"]!=receipt["ordersCount"] or
            not isinstance(claims["accountSha256"],str) or
            not HEX.fullmatch(claims["accountSha256"]) or
            type(claims["issuedAt"]) is not int or
            not claims["asOf"]<=claims["issuedAt"]<2**53):
        raise ValueError("signed receipt claims do not match Board revision")
    if (expected_account_sha256 is not None and
            claims["accountSha256"]!=expected_account_sha256):
        raise ValueError("signed export is for a different account")
    path=Path(trusted_public_key)
    if path.is_symlink():
        raise ValueError("trusted public key must not be a symlink")
    pem=_read_regular(path,4096)
    key=load_pem_public_key(pem)
    if not isinstance(key,Ed25519PublicKey):
        raise ValueError("expected an Ed25519 public key")
    spki_sha256=hashlib.sha256(key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    if expected_spki_sha256 is not None and spki_sha256!=expected_spki_sha256:
        raise ValueError("trusted public key fingerprint mismatch")
    sig=base64.urlsafe_b64decode(att["signatureBase64Url"]+"==")
    if len(sig)!=64:
        raise ValueError("wrong Ed25519 signature length")
    try:
        key.verify(sig,att["payload"].encode("utf-8"))
    except InvalidSignature as exc:
        raise ValueError("Ed25519 source signature verification failed") from exc

    normalized={**document,"source":"cybra-ads/ledger/export-verified.json",
                "receipt":{k:v for k,v in receipt.items() if k!="attestation"}}
    _,orders=project_verified_bundle(normalized)
    return document,orders,{
        "status":"signed_source_verified_offline",
        "key_id":expected_key_id,
        "account_sha256":claims["accountSha256"],
        "snapshot_sha256":receipt["snapshotSha256"],
        "source_receipt_sha256":hashlib.sha256(att["payload"].encode()).hexdigest(),
        "public_key_spki_sha256":spki_sha256,
        "bundle_sha256":bundle_sha256,
        "orders":len(orders),
        "server_key_provisioning":"not_attested_by_local_test",
        "live_source_connection":"unverified",
        "financial_posting":False,
    }



def verify_signed_journal(bundle_file,bundle_sha256,trusted_public_key,
                          expected_key_id,snapshot_id,destination,
                          expected_account_sha256=None,expected_spki_sha256=None):
    """Prove that every signed Board order appears in the immutable Ledger."""
    from qa.verify_board_ledger_verified import validate_order_journal
    document,orders,proof=verified_source(
        bundle_file,bundle_sha256,trusted_public_key,expected_key_id,
        expected_account_sha256,expected_spki_sha256)
    if not isinstance(snapshot_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",snapshot_id):
        raise ValueError("invalid signed Ledger snapshot ID")
    target=Path(destination)
    if target.is_symlink() or not target.is_dir():
        raise ValueError("signed Ledger destination unavailable")
    manifest=_load_json(_read_regular(target/"manifest.json",8192))
    fields={"format","source","scope","snapshot_id","snapshot_sha256",
            "bundle_sha256","key_id","account_sha256","receipt_sha256",
            "orders","ledger_sha256","ledger_head_sha256"}
    _exact(manifest,fields,"signed Ledger manifest schema mismatch")
    if (type(manifest["format"]) is not int or manifest["format"]!=4 or
            manifest["source"]!=TRUSTED_SOURCE or
            manifest["scope"]!="offline_ed25519_attested" or
            manifest["snapshot_id"]!=snapshot_id or
            manifest["snapshot_sha256"]!=proof["snapshot_sha256"] or
            manifest["bundle_sha256"]!=bundle_sha256 or
            manifest["key_id"]!=expected_key_id or
            manifest["account_sha256"]!=proof["account_sha256"] or
            manifest["receipt_sha256"]!=proof["source_receipt_sha256"] or
            type(manifest["orders"]) is not int or
            manifest["orders"]!=len(orders) or
            not isinstance(manifest["ledger_sha256"],str) or
            not HEX.fullmatch(manifest["ledger_sha256"]) or
            not isinstance(manifest["ledger_head_sha256"],str) or
            not HEX.fullmatch(manifest["ledger_head_sha256"])):
        raise ValueError("signed Ledger manifest does not match trusted receipt")
    validate_order_journal(target,orders,manifest["ledger_sha256"],
                           manifest["ledger_head_sha256"])
    return {"status":"signed_source_and_ledger_verified_offline",
            "orders":len(orders),"key_id":expected_key_id,
            "snapshot_sha256":proof["snapshot_sha256"],
            "account_sha256":proof["account_sha256"],
            "live_authenticated_transport":"unverified",
            "server_private_key_provisioning":"unverified_in_ci",
            "real_money_posting":False}

def main():
    p=argparse.ArgumentParser(description="Verify Ed25519 CYBRA Board source receipt with a separately trusted PEM")
    for name in ("signed_bundle","recorded_bundle_sha256","trusted_public_key_pem","trusted_key_id"):
        p.add_argument(name)
    p.add_argument("--expected-account-sha256")
    p.add_argument("--ledger-snapshot")
    p.add_argument("--snapshot-id")
    a=p.parse_args()
    try:
        if a.ledger_snapshot:
            if not a.snapshot_id:
                raise ValueError("--snapshot-id is required with --ledger-snapshot")
            report=verify_signed_journal(
                a.signed_bundle,a.recorded_bundle_sha256,
                a.trusted_public_key_pem,a.trusted_key_id,
                a.snapshot_id,a.ledger_snapshot,a.expected_account_sha256)
        else:
            _,_,report=verified_source(a.signed_bundle,a.recorded_bundle_sha256,
                                       a.trusted_public_key_pem,a.trusted_key_id,
                                       a.expected_account_sha256)
        print(json.dumps(report,sort_keys=True))
    except (ValueError,OSError,TypeError,UnicodeError,json.JSONDecodeError) as exc:
        print(json.dumps({"status":"blocked","reason":str(exc)}),file=sys.stderr)
        raise SystemExit(1)


if __name__=="__main__":
    main()
