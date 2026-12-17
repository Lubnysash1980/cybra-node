#!/usr/bin/env python3
"""CYBRA Ledger sealed cold-copy rehearsal with real AES-256-GCM encryption.

Encrypts an independently verified, signed Board -> Ledger snapshot without
bank operations, token transfers, network calls, or a production Golden claim.
The 32-byte vault key is kept in a separate local mode-0600 file and NEVER
included in Git, the archive, CLI arguments, manifests, or output logs.

Restoration publishes a NEW directory only after authenticated decryption,
externally SHA-pinned archive verification, source Ed25519 verification under
the CURRENT independent trust policy, and a full Ledger journal audit.
"""
import argparse
from datetime import datetime, timezone
import subprocess
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import tempfile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from modules.smart_dump.golden_fixture_dump import _staged_destination
from ledger.base.atomic_publish import publish_noreplace
from qa.verify_board_ledger_import import _load_json,_read_regular
from qa.ledger_source_trust import resolve_trusted_signed_source
from qa.verify_board_ledger_attested import verify_signed_journal

MAGIC=b"CYBRA_COLD_LEDGER_V1\x00"
FILES={
    "signed-board-export.json":16*1024*1024,
    "transport.json":8192,
    "ledger/manifest.json":8192,
    "ledger/ledger.jsonl":24*1024*1024,
}
ARCHIVE_MAX=56*1024*1024
HEX=re.compile(r"[a-f0-9]{64}\Z")
SNAP=re.compile(r"[A-Za-z0-9_-]{1,64}\Z")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _safe_local_file(path,limit):
    file=Path(path)
    if file.is_symlink() or not file.is_file() or file.stat().st_size>limit:
        raise ValueError("cold-copy source file is missing, symbolic or too large")
    return _read_regular(file,limit)


def read_vault_key(path):
    file=Path(path)
    if file.is_symlink() or not file.is_file() or file.stat().st_nlink!=1:
        raise ValueError("vault key must be a private regular file without hard links")
    if os.name=="posix" and stat.S_IMODE(file.stat().st_mode)&0o077:
        raise ValueError("vault key must have mode 0600")
    key=_safe_local_file(file,32)
    if len(key)!=32:
        raise ValueError("AES-256-GCM vault key must contain exactly 32 raw bytes")
    return key


def create_vault_key(new_key_file):
    """One-off owner-owned key; NEVER print bytes or overwrite existing key."""
    target=Path(new_key_file)
    if not target.parent.is_dir() or target.exists() or target.is_symlink():
        raise ValueError("vault key parent must exist and key file must be new")
    if os.name=="posix" and stat.S_IMODE(target.parent.stat().st_mode)&0o077:
        raise ValueError("vault key parent must be private (0700)")
    flags=os.O_CREAT|os.O_EXCL|os.O_WRONLY
    if hasattr(os,"O_NOFOLLOW"):
        flags|=os.O_NOFOLLOW
    fd=os.open(target,flags,0o600)
    try:
        with os.fdopen(fd,"wb") as handle:
            handle.write(AESGCM.generate_key(bit_length=256))
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return {"status":"private_key_created","key_file":str(target),
            "key_bytes":32,"key_printed":False}


def _verify_signed_snapshot(snapshot,registry_file,registry_sha,account_sha,snapshot_id):
    """Re-check external trust pins and every row, not just stored SHA hashes."""
    base=Path(snapshot)
    if base.is_symlink() or not base.is_dir() or not SNAP.fullmatch(snapshot_id):
        raise ValueError("invalid private Ledger source snapshot")
    if not all(isinstance(x,str) and HEX.fullmatch(x) for x in (registry_sha,account_sha)):
        raise ValueError("external trust registry and account SHA-256 pins required")
    if any(p.is_symlink() for p in (base/"ledger",)):
        raise ValueError("symlink in private Ledger snapshot")
    transport=_load_json(_safe_local_file(base/"transport.json",8192))
    required={"format","source_origin","transport","snapshot_id","source_bundle_sha256",
              "trust_registry_sha256","expected_account_sha256","orders",
              "financial_posting","production_server_deployment_verified_by_ci"}
    if (type(transport) is not dict or set(transport)!=required or
            type(transport["format"]) is not int or transport["format"]!=1 or
            transport["transport"]!="https_read_only_agent" or
            transport["snapshot_id"]!=snapshot_id or
            transport["trust_registry_sha256"]!=registry_sha or
            transport["expected_account_sha256"]!=account_sha or
            not isinstance(transport["source_bundle_sha256"],str) or
            not HEX.fullmatch(transport["source_bundle_sha256"]) or
            type(transport["orders"]) is not int or
            not 0<=transport["orders"]<=2000 or
            transport["financial_posting"] is not False or
            transport["production_server_deployment_verified_by_ci"] is not False):
        raise ValueError("Ledger cold-copy source transport is not trusted")
    source_file=base/"signed-board-export.json"
    source=_safe_local_file(source_file,FILES["signed-board-export.json"])
    if digest(source)!=transport["source_bundle_sha256"]:
        raise ValueError("source bundle differs from signed transport SHA-256")
    pem,kid,entry,proof=resolve_trusted_signed_source(
        source_file,transport["source_bundle_sha256"],registry_file,
        registry_sha,account_sha)
    result=verify_signed_journal(
        source_file,transport["source_bundle_sha256"],pem,kid,
        snapshot_id,base/"ledger",account_sha,entry["spkiSha256"])
    if (result.get("status")!="signed_source_and_ledger_verified_offline" or
            proof["orders"]!=transport["orders"]):
        raise ValueError("Ledger signed cold-copy source and journal disagree")
    return transport


def _build_plaintext(snapshot,snapshot_id,registry_sha,account_sha):
    entries={}
    for name,maximum in FILES.items():
        data=_safe_local_file(Path(snapshot)/name,maximum)
        entries[name]={"sha256":digest(data),"base64":base64.b64encode(data).decode("ascii")}
    message={
        "format":1,"scope":"offline_signed_board_order_journal_only",
        "snapshot_id":snapshot_id,"trust_policy_sha256":registry_sha,
        "account_sha256":account_sha,"files":entries,
        "real_money_backup":False,
    }
    return json.dumps(message,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode("utf-8")


def _publish_archive(new_archive,blob):
    target=Path(new_archive)
    if target.exists() or target.is_symlink() or not target.parent.is_dir():
        raise ValueError("encrypted vault destination must be a new file")
    # Create+fsync a private temp file, then publish atomically with
    # no-overwrite semantics. Power-loss durability of its parent directory
    # requires the operator's storage/filesystem to provide it.
    temp=None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent,prefix=".cybra-vault-stage-",
                                         delete=False) as handle:
            temp=Path(handle.name)
            os.chmod(temp,0o600)
            handle.write(blob)
            handle.flush()
            os.fsync(handle.fileno())
        publish_noreplace(temp,target)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def seal_signed_snapshot(snapshot,new_archive,key_file,registry_file,
                         registry_sha,account_sha,snapshot_id):
    key=read_vault_key(key_file)
    _verify_signed_snapshot(snapshot,registry_file,registry_sha,account_sha,snapshot_id)
    plaintext=_build_plaintext(snapshot,snapshot_id,registry_sha,account_sha)
    nonce=secrets.token_bytes(12)
    blob=MAGIC+nonce+AESGCM(key).encrypt(nonce,plaintext,MAGIC)
    if len(blob)>ARCHIVE_MAX:
        raise ValueError("encrypted Ledger snapshot exceeds safety limit")
    _publish_archive(new_archive,blob)
    return {"status":"encrypted_offline_candidate",
            "encrypted_archive_sha256":digest(blob),
            "archive":str(new_archive),"algorithm":"AES-256-GCM",
            "nonfinancial":True,"owner_must_pin_sha256_separately":True,
            "production_golden_dump":"unverified"}


def _decode_archive(archive,external_pin,key):
    if not isinstance(external_pin,str) or not HEX.fullmatch(external_pin):
        raise ValueError("owner-pinned encrypted archive SHA-256 required")
    data=_safe_local_file(archive,ARCHIVE_MAX)
    if digest(data)!=external_pin:
        raise ValueError("encrypted vault SHA-256 differs from external pin")
    if not data.startswith(MAGIC) or len(data)<len(MAGIC)+12+16:
        raise ValueError("unrecognized sealed Ledger backup format")
    nonce=data[len(MAGIC):len(MAGIC)+12]
    try:
        raw=AESGCM(key).decrypt(nonce,data[len(MAGIC)+12:],MAGIC)
    except InvalidTag as exc:
        raise ValueError("sealed Ledger AEAD authentication failed") from exc
    if len(raw)>ARCHIVE_MAX:
        raise ValueError("Ledger vault plaintext too large")
    envelope=_load_json(raw)
    keys={"format","scope","snapshot_id","trust_policy_sha256",
          "account_sha256","files","real_money_backup"}
    if (type(envelope) is not dict or set(envelope)!=keys or
            type(envelope["format"]) is not int or envelope["format"]!=1 or
            envelope["scope"]!="offline_signed_board_order_journal_only" or
            not isinstance(envelope["snapshot_id"],str) or
            not SNAP.fullmatch(envelope["snapshot_id"]) or
            envelope["real_money_backup"] is not False or
            type(envelope["files"]) is not dict or
            set(envelope["files"])!=set(FILES)):
        raise ValueError("unsupported Ledger cold vault envelope")
    decoded={}
    for name,maximum in FILES.items():
        item=envelope["files"][name]
        if (type(item) is not dict or set(item)!={"sha256","base64"} or
                not isinstance(item["sha256"],str) or
                not HEX.fullmatch(item["sha256"]) or
                not isinstance(item["base64"],str) or
                len(item["base64"])>(4*((maximum+2)//3))):
            raise ValueError("invalid sealed Ledger file entry")
        try:
            payload=base64.b64decode(item["base64"],validate=True)
        except (ValueError,base64.binascii.Error) as exc:
            raise ValueError("invalid sealed Ledger binary payload") from exc
        if len(payload)>maximum or digest(payload)!=item["sha256"]:
            raise ValueError("sealed Ledger file checksum mismatch")
        decoded[name]=payload
    return envelope,decoded


def restore_signed_snapshot(archive,external_archive_sha,key_file,new_directory,
                            registry_file,registry_sha,account_sha,snapshot_id):
    key=read_vault_key(key_file)
    destination=Path(new_directory)
    if destination.exists() or destination.is_symlink() or not destination.parent.is_dir():
        raise ValueError("cold restore directory must be new")
    envelope,decoded=_decode_archive(archive,external_archive_sha,key)
    if (envelope["snapshot_id"]!=snapshot_id or
            envelope["trust_policy_sha256"]!=registry_sha or
            envelope["account_sha256"]!=account_sha):
        raise ValueError("vault identity/trust differs from independent owner pins")
    if not SNAP.fullmatch(snapshot_id):
        raise ValueError("invalid Ledger restore snapshot ID")
    with _staged_destination(destination) as stage:
        (stage/"ledger").mkdir(mode=0o700)
        for name,payload in decoded.items():
            output=stage/name
            output.write_bytes(payload)
            if os.name=="posix":
                output.chmod(0o600)
        transport=_verify_signed_snapshot(stage,registry_file,registry_sha,
                                          account_sha,snapshot_id)
        count=transport["orders"]
    return {"status":"restored_and_independently_verified_offline",
            "destination":str(destination),"orders":count,
            "encrypted_archive_sha256":external_archive_sha,
            "real_money_restored":False,"automatic_live_replacement":False,
            "production_golden_dump":"unverified"}


def restore_and_reconcile(archive,external_archive_sha,key_file,new_directory,
                          registry_file,registry_sha,account_sha,snapshot_id,
                          browser_bundle,browser_sha):
    """Restore and compare in private staging; publish only after both gates.

    V3 source has no listing_id. Never label the narrower projection as
    full V1 or production synchronization, even when its content matches.
    """
    from qa.board_ledger_cross_channel_reconcile import reconcile_two_channels
    from qa.verify_board_ledger_verified import source_projection
    destination=Path(new_directory)
    if destination.exists() or destination.is_symlink() or not destination.parent.is_dir():
        raise ValueError("restore reconciliation destination must be new")
    if os.name=="posix" and destination.parent.stat().st_mode&0o077:
        raise ValueError("restore reconciliation parent must be private")
    revision=subprocess.check_output(
        ["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    with _staged_destination(destination) as stage:
        restored=stage/"snapshot"
        recovery=restore_signed_snapshot(archive,external_archive_sha,key_file,restored,
                     registry_file,registry_sha,account_sha,snapshot_id)
        match=reconcile_two_channels(restored,browser_bundle,browser_sha,
                     registry_file,registry_sha,account_sha,snapshot_id)
        if (match["status"]!="cross_channel_content_matched" or
                recovery["orders"]!=match["orders"] or match["orders"]<=0):
            raise ValueError("nonempty restored Board reconciliation required")
        browser,_=source_projection(browser_bundle,browser_sha)
        signed=_load_json(_safe_local_file(restored/"signed-board-export.json",
                                           FILES["signed-board-export.json"]))
        if (browser["asOf"]!=signed["asOf"] or
                browser["snapshotSha256"]!=signed["snapshotSha256"]):
            raise ValueError("Board exports must refer to the same source cut")
        if subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()!=revision:
            raise ValueError("source revision changed during reconciliation")
        v4=signed["schema"]==4
        report={
            "format":1,"status":"restored_v4_projection_matched" if v4 else "restored_v3_projection_matched",
            "snapshot_id":snapshot_id,"snapshot_utc":datetime.fromtimestamp(signed["asOf"]/1000,timezone.utc).isoformat(),
            "source_revision":revision,"verified_at":datetime.now(timezone.utc).isoformat(),
            "board_rows":match["orders"],"restored_rows":recovery["orders"],
            "missing":0,"unexpected":0,"duplicates":0,"field_mismatches":0,
            "order_matches":True,"archive_integrity":"passed",
            "ledger_manifest_and_hash_chain":"passed",
            "encrypted_archive_sha256":external_archive_sha,
            "browser_bundle_sha256":browser_sha,
            "scope":"v4_order_id_listing_id_created_at_delivery_status" if v4 else "v3_order_id_role_created_at_delivery_status_and_title",
            "listing_id_gate":"matched_restored_projection" if v4 else "unverified_missing_source_field",
            "actual_v1_sync_confirmed":False,"production_ready":False,
            "golden_smart_dump":"NOT_PROMOTED",
        }
        raw=json.dumps(report,sort_keys=True,separators=(",",":")).encode()+b"\n"
        receipt=stage/"reconciliation.json"
        receipt.write_bytes(raw)
        if os.name=="posix":
            receipt.chmod(0o600)
    return {**report,"evidence_sha256":digest(raw)}


def main():
    p=argparse.ArgumentParser(description="CYBRA signed Ledger cold storage; never post real funds")
    modes=p.add_subparsers(dest="action",required=True)
    keygen=modes.add_parser("keygen")
    keygen.add_argument("new_private_key_file")
    backup=modes.add_parser("backup")
    restore=modes.add_parser("restore")
    reconcile=modes.add_parser("restore-reconcile")
    for command in (backup,restore,reconcile):
        command.add_argument("source")
        command.add_argument("destination")
        command.add_argument("private_key_file")
        command.add_argument("trusted_policy_json")
        command.add_argument("independent_policy_sha256")
        command.add_argument("known_account_sha256")
        command.add_argument("snapshot_id")
    for command in (restore,reconcile):
        command.add_argument("--externally-pinned-archive-sha256",required=True)
    reconcile.add_argument("--browser-bundle",required=True)
    reconcile.add_argument("--browser-sha256",required=True)
    args=p.parse_args()
    try:
        if args.action=="keygen":
            result=create_vault_key(args.new_private_key_file)
        elif args.action=="backup":
            result=seal_signed_snapshot(args.source,args.destination,args.private_key_file,
                  args.trusted_policy_json,args.independent_policy_sha256,
                  args.known_account_sha256,args.snapshot_id)
        elif args.action=="restore-reconcile":
            result=restore_and_reconcile(args.source,
                  args.externally_pinned_archive_sha256,args.private_key_file,
                  args.destination,args.trusted_policy_json,args.independent_policy_sha256,
                  args.known_account_sha256,args.snapshot_id,args.browser_bundle,args.browser_sha256)
        else:
            result=restore_signed_snapshot(args.source,
                  args.externally_pinned_archive_sha256,args.private_key_file,
                  args.destination,args.trusted_policy_json,args.independent_policy_sha256,
                  args.known_account_sha256,args.snapshot_id)
        print(json.dumps(result,sort_keys=True))
    except (OSError,ValueError,TypeError,UnicodeError,json.JSONDecodeError) as exc:
        print(json.dumps({"status":"blocked","reason":str(exc)}),file=sys.stderr)
        raise SystemExit(1)


if __name__=="__main__":
    main()
