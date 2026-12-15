#!/usr/bin/env python3
"""Independent, read-only verification of actual CYBRA Board order export -> Ledger.

Does not import the writer, Ledger journal, or its parsing helpers. No network,
private keys, PII printing, account postings or live server attestation.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

HEX = re.compile(r"[0-9a-f]{64}\Z")
ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
SNAPSHOT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
FIELDS = {"id", "title", "createdAt", "role", "deliveryStatus"}
DATA_FIELDS = {"order_id", "created_at", "role", "delivery_status"}
STATUS = {"requested", "arranged", "picked_up", "delivered", "canceled"}
MANIFEST_KEYS = {"format", "source", "scope", "snapshot_id",
                 "board_sha256", "ledger_sha256", "ledger_head_sha256", "orders"}
MAX_BYTES = 2 * 1024 * 1024


def _digest(blob):
    return hashlib.sha256(blob).hexdigest()


def _no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _load_json(raw):
    return json.loads(raw, object_pairs_hook=_no_duplicate_keys)


def _read_regular(path, max_bytes=MAX_BYTES):
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError("missing or symbolic-link verification input")
    if path.stat().st_size > max_bytes:
        raise ValueError("verification input size limit exceeded")
    return path.read_bytes()


def _source_projection(raw):
    source = _load_json(raw)
    if type(source) is not dict or set(source) != {"schema", "role", "limit", "hasMore", "orders"}:
        raise ValueError("invalid CYBRA Board export envelope")
    if (type(source["schema"]) is not int or source["schema"] != 1
            or source["role"] != "all"
            or type(source["limit"]) is not int or source["limit"] != 100
            or source["hasMore"] is not False):
        raise ValueError("Board export is filtered, partial, or unsupported")
    orders = source["orders"]
    if type(orders) is not list or not 1 <= len(orders) <= 100:
        raise ValueError("invalid or empty Board snapshot")
    sanitized = []
    seen = set()
    for order in orders:
        if type(order) is not dict or set(order) != FIELDS:
            raise ValueError("invalid Board order contract")
        order_id = order["id"]
        if not isinstance(order_id, str) or not ID.fullmatch(order_id) or order_id in seen:
            raise ValueError("duplicate or invalid Board order identifier")
        seen.add(order_id)
        if not isinstance(order["title"], str) or not order["title"].strip():
            raise ValueError("invalid Board title")
        if type(order["createdAt"]) is not int or not 0 <= order["createdAt"] < 2**53:
            raise ValueError("invalid Board order timestamp")
        if order["role"] not in ("buyer", "seller"):
            raise ValueError("invalid Board order participant role")
        if order["deliveryStatus"] is not None and order["deliveryStatus"] not in STATUS:
            raise ValueError("invalid Board delivery state")
        sanitized.append({
            "order_id": order_id, "created_at": order["createdAt"],
            "role": order["role"], "delivery_status": order["deliveryStatus"],
        })
    if sanitized != sorted(sanitized, key=lambda r: (r["created_at"], r["order_id"]), reverse=True):
        raise ValueError("Board export order mismatches server sequence")
    return sanitized


def verify(board_export, immutable_directory, trusted_board_sha, snapshot_id):
    if not isinstance(trusted_board_sha, str) or not HEX.fullmatch(trusted_board_sha):
        raise ValueError("expected independently pinned Board sha256")
    if not isinstance(snapshot_id, str) or not SNAPSHOT_ID.fullmatch(snapshot_id):
        raise ValueError("invalid snapshot ID")
    if Path(immutable_directory).is_symlink() or not Path(immutable_directory).is_dir():
        raise ValueError("snapshot directory missing or is symbolic link")
    board_bytes = _read_regular(board_export)
    if _digest(board_bytes) != trusted_board_sha:
        raise ValueError("Board snapshot changed since trusted pin")
    rows = _source_projection(board_bytes)
    manifest_bytes = _read_regular(Path(immutable_directory) / "manifest.json", 8192)
    manifest = _load_json(manifest_bytes)
    if (type(manifest) is not dict or set(manifest) != MANIFEST_KEYS or
            type(manifest["format"]) is not int or manifest["format"] != 1 or
            manifest["source"] != "cybra-ads/ledger/export.json" or
            manifest["scope"] != "offline_account_export_only" or
            manifest["snapshot_id"] != snapshot_id or
            manifest["board_sha256"] != trusted_board_sha or
            type(manifest["orders"]) is not int or manifest["orders"] != len(rows) or
            not isinstance(manifest["ledger_sha256"], str) or
            not HEX.fullmatch(manifest["ledger_sha256"]) or
            not isinstance(manifest["ledger_head_sha256"], str) or
            not HEX.fullmatch(manifest["ledger_head_sha256"])):
        raise ValueError("snapshot manifest mismatch")
    journal_bytes = _read_regular(Path(immutable_directory) / "ledger.jsonl")
    if _digest(journal_bytes) != manifest["ledger_sha256"]:
        raise ValueError("Ledger journal SHA-256 differs from manifest")
    try:
        lines = journal_bytes.decode("utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise ValueError("Ledger journal is not UTF-8") from exc
    if len(lines) != len(rows):
        raise ValueError("Board->Ledger entry count mismatch")
    previous = "0" * 64
    for index, (line, row) in enumerate(zip(lines, rows), 1):
        item = _load_json(line)
        if type(item) is not dict or set(item) != {
                "id", "timestamp", "kind", "data", "previous", "hash"}:
            raise ValueError("Ledger journal record schema mismatch")
        if (type(item["id"]) is not int or item["id"] != index or
                not isinstance(item["timestamp"], str) or not item["timestamp"] or
                item["kind"] != "board_order_projection" or
                item["previous"] != previous or
                type(item["data"]) is not dict or set(item["data"]) != DATA_FIELDS or
                item["data"] != row):
            raise ValueError("Ledger order ID/sequence/field mismatch")
        canonical = json.dumps({k: v for k, v in item.items() if k != "hash"},
                               sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        expected = _digest(canonical.encode("utf-8"))
        if item["hash"] != expected:
            raise ValueError("Ledger hash chain integrity failure")
        previous = expected
    if previous != manifest["ledger_head_sha256"]:
        raise ValueError("Ledger final hash does not match manifest")
    return {
        "status": "verified",
        "scope": "offline_unattested_board_export",
        "snapshot_id": snapshot_id,
        "order_count": len(rows),
        "board_sha256": trusted_board_sha,
        "ledger_sha256": manifest["ledger_sha256"],
        "ledger_head_sha256": previous,
        "board_sync_status": "unverified_live",
        "financial_posting": False,
    }


def main():
    p = argparse.ArgumentParser(description="Read-only independent validation of local CYBRA Board order projection")
    p.add_argument("board_export")
    p.add_argument("immutable_directory")
    p.add_argument("trusted_board_sha256")
    p.add_argument("snapshot_id")
    args = p.parse_args()
    try:
        report = verify(args.board_export, args.immutable_directory,
                        args.trusted_board_sha256, args.snapshot_id)
        print(json.dumps(report, sort_keys=True))
    except (OSError, ValueError, UnicodeError, TypeError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
