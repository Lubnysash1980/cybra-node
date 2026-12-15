#!/usr/bin/env python3
"""Import the REAL CYBRA Board /ledger/export.json schema into a NEW Ledger journal.

Offline, user-provided export only. Never fetches an authenticated account,
modifies a financial balance, or uploads personal order data to GitHub.
This does NOT attest that the source was produced by the real Board server.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.cybra_ledger.journal import Ledger
from modules.smart_dump.golden_fixture_dump import _staged_destination, sha256
from qa.verify_board_ledger_import import verify

FIELDS = frozenset(("id", "title", "createdAt", "role", "deliveryStatus"))
ALLOWED_STATUS = frozenset(("requested", "arranged", "picked_up", "delivered", "canceled"))
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
SNAPSHOT = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
PIN = re.compile(r"[0-9a-f]{64}\Z")
MAX_BYTES = 2 * 1024 * 1024


def _unique_dict(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError("duplicate JSON key in Board export")
        data[key] = value
    return data


def parse_board(raw):
    """Strictly accept the exact user-scoped Board export format.

    Source: cybra-ads/src/ledger-live.mjs, serveLedger()/export.json.
    Role=all and hasMore=false are required to avoid silent truncation.
    """
    if len(raw) > MAX_BYTES:
        raise ValueError("Board export exceeds private offline size limit")
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_dict)
    if type(doc) is not dict or set(doc) != {"schema", "role", "limit", "hasMore", "orders"}:
        raise ValueError("unsupported Board export envelope")
    if type(doc["schema"]) is not int or doc["schema"] != 1:
        raise ValueError("unsupported Board export version")
    if doc["role"] != "all" or type(doc["limit"]) is not int or doc["limit"] != 100:
        raise ValueError("requires unfiltered Board export role=all limit=100")
    if doc["hasMore"] is not False:
        raise ValueError("Board export is incomplete or hasMore not false")
    orders = doc["orders"]
    if not isinstance(orders, list) or not 1 <= len(orders) <= 100:
        raise ValueError("Board snapshot must have 1..100 records")
    projection = []
    for row in orders:
        if type(row) is not dict or set(row) != FIELDS:
            raise ValueError("unexpected Board order fields")
        if not isinstance(row["id"], str) or not IDENTIFIER.fullmatch(row["id"]):
            raise ValueError("invalid Board order id")
        if type(row["createdAt"]) is not int or not 0 <= row["createdAt"] < 2**53:
            raise ValueError("invalid Board order timestamp")
        if not isinstance(row["title"], str) or not row["title"].strip():
            raise ValueError("invalid Board order title")
        if row["role"] not in ("buyer", "seller"):
            raise ValueError("invalid Board participant role")
        if row["deliveryStatus"] is not None and row["deliveryStatus"] not in ALLOWED_STATUS:
            raise ValueError("invalid Board delivery status")
        # Privacy-by-design: never persist the ad title in a Ledger journal.
        projection.append({
            "order_id": row["id"],
            "created_at": row["createdAt"],
            "role": row["role"],
            "delivery_status": row["deliveryStatus"],
        })
    if len({row["order_id"] for row in projection}) != len(projection):
        raise ValueError("duplicate Board order id")
    if projection != sorted(projection, key=lambda r: (r["created_at"], r["order_id"]), reverse=True):
        raise ValueError("Board order sequence differs from server ORDER BY")
    return projection


def import_export(source, expected_sha256, snapshot_id, destination):
    """Publish one complete immutable offline snapshot journal, never overwrite."""
    source, target = Path(source), Path(destination)
    if (not isinstance(expected_sha256, str) or not PIN.fullmatch(expected_sha256)
            or not isinstance(snapshot_id, str) or not SNAPSHOT.fullmatch(snapshot_id)):
        raise ValueError("trusted SHA-256 pin and snapshot identifier required")
    if not source.is_file() or source.is_symlink():
        raise ValueError("Board export must be a regular local file")
    if source.resolve() == target.resolve():
        raise ValueError("source and destination must differ")
    if not target.parent.is_dir():
        raise FileNotFoundError("destination parent not found")
    # Import can run only with a trusted PIN supplied out of band. Do not
    # claim that a digest generated from this same unverified file is trusted.
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("Board export SHA-256 mismatch")
    orders = parse_board(raw)
    if target.exists() or target.is_symlink():
        raise FileExistsError("destination already exists")
    with _staged_destination(target) as stage:
        journal_path = stage / "ledger.jsonl"
        journal = Ledger(journal_path)
        for row in orders:
            journal.append("board_order_projection", row)
        entries = journal.verify()
        manifest = {
            "format": 1,
            "source": "cybra-ads/ledger/export.json",
            "scope": "offline_account_export_only",
            "snapshot_id": snapshot_id,
            "board_sha256": expected_sha256,
            "ledger_sha256": sha256(journal_path),
            "ledger_head_sha256": entries[-1]["hash"],
            "orders": len(orders),
        }
        (stage / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n",
            encoding="utf-8")
        checked = verify(source, stage, expected_sha256, snapshot_id)
        if checked["status"] != "verified":
            raise ValueError("independent Board-Ledger verification failed")
    return {
        "status": "staged_offline_only",
        "orders": len(orders),
        "snapshot_id": snapshot_id,
        "board_sha256": expected_sha256,
        "ledger_sha256": manifest["ledger_sha256"],
        "ledger_head_sha256": manifest["ledger_head_sha256"],
        "destination": str(target),
        "live_board_sync": "unverified",
        "financial_posting": False,
    }


def main():
    parser = argparse.ArgumentParser(description="Offline authenticated Board export -> immutable CYBRA Ledger journal")
    parser.add_argument("board_export")
    parser.add_argument("trusted_sha256", help="Out-of-band trusted sha256 pin")
    parser.add_argument("snapshot_id")
    parser.add_argument("new_output_directory")
    args = parser.parse_args()
    try:
        result = import_export(args.board_export, args.trusted_sha256,
                               args.snapshot_id, args.new_output_directory)
        print(json.dumps(result, sort_keys=True))
    except (ValueError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "blocked", "reason": str(exc)}), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
