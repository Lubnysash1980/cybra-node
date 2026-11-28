#!/usr/bin/env python3
"""Create a local advertising-contract draft; no signatures, payments or transactions."""
from __future__ import annotations
import json
import os
import re
import secrets
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(os.environ.get("CYBRA_ROOT", Path(__file__).resolve().parents[2])).expanduser().resolve()
OUT = ROOT / "contracts" / "ad_contracts"


def build_draft(values: dict, now: datetime | None = None) -> dict:
    required = ("advertiser", "campaign", "placement", "start_date", "end_date",
                "budget", "currency", "deliverables", "kpi")
    missing = [key for key in required if not str(values.get(key, "")).strip()]
    if missing:
        raise ValueError("missing fields: " + ", ".join(missing))
    start = date.fromisoformat(str(values["start_date"]))
    end = date.fromisoformat(str(values["end_date"]))
    if end < start:
        raise ValueError("end_date precedes start_date")
    budget = str(values["budget"]).strip()
    if len(budget) > 64 or not re.fullmatch(r"[0-9]+(?:[.,][0-9]{1,2})?", budget):
        raise ValueError("budget must be a non-negative decimal amount")
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return {
        "schema": "cybra.ad-contract-draft.v1",
        "id": "AD-" + stamp.strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(4),
        "created_at": stamp.isoformat(),
        "status": "draft",
        "advertiser": str(values["advertiser"]).strip(),
        "campaign": str(values["campaign"]).strip(),
        "placement": str(values["placement"]).strip(),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "budget": budget,
        "currency": str(values["currency"]).strip().upper(),
        "deliverables": str(values["deliverables"]).strip(),
        "kpi": str(values["kpi"]).strip(),
        "contact": str(values.get("contact", "")).strip(),
        "terms": str(values.get("terms", "")).strip(),
        "execution": {"signed": False, "payment_requested": False, "onchain_action": False},
        "notice": "Draft only. Review with qualified parties; no legal, payment or deployment action is performed."
    }


def save_draft(draft: dict, root: Path | None = None) -> Path:
    draft_id = str(draft.get("id", ""))
    if not re.fullmatch(r"AD-[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8}", draft_id):
        raise ValueError("invalid draft ID")
    if draft.get("schema") != "cybra.ad-contract-draft.v1" or draft.get("status") != "draft":
        raise ValueError("invalid draft schema/status")
    execution = draft.get("execution")
    if execution != {"signed": False, "payment_requested": False, "onchain_action": False}:
        raise ValueError("draft must not contain execution actions")
    base = (root or ROOT) / "contracts" / "ad_contracts"
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(base, 0o700)
    except OSError:
        pass
    target = base / f"{draft['id']}.json"
    tmp = target.with_name(target.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as stream:
        json.dump(draft, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, target)
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    return target


def main() -> int:
    print("CYBRA AD CONTRACT — LOCAL DRAFT ONLY")
    fields = ("advertiser", "campaign", "placement", "start_date", "end_date",
              "budget", "currency", "deliverables", "kpi", "contact", "terms")
    values = {key: input(f"{key}: ").strip() for key in fields}
    try:
        draft = build_draft(values)
        path = save_draft(draft)
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}")
        return 1
    print(f"DRAFT_CREATED={draft['id']}")
    print(f"FILE={path}")
    print("NO SIGNATURE / PAYMENT / BLOCKCHAIN ACTION")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
