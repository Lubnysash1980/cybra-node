#!/usr/bin/env python3
"""Verify exact expected local fixture evidence. Not provider or deployment proof."""
import argparse
import json
from pathlib import Path
import re
import sys

CANCEL = ["awaiting_hold", "held", "cancel_pending", "reserve_released"]
REFUND = ["awaiting_hold", "held", "release_pending", "captured", "cancel_pending", "refunded"]


def verify(data, sha, stage):
    expected = {"schema": 1, "stage": stage, "sha": sha, "scope": "offline-fixture",
                "financial_posting": False, "provider_contacted": False,
                "cancel": CANCEL, "capture_refund": REFUND}
    if (not isinstance(data, dict)
            or set(data) != expected.keys() | {"tests"}
            or any(data[k] != val for k, val in expected.items())
            or type(data["schema"]) is not int
            or data["financial_posting"] is not False
            or data["provider_contacted"] is not False
            or type(data["tests"]) is not int
            or data["tests"] < 8):
        raise ValueError("invalid or incomplete local fixture evidence")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("receipt", type=Path)
    p.add_argument("--sha", required=True)
    p.add_argument("--stage", required=True, choices=("candidate","main"))
    a = p.parse_args()
    try:
        if not re.fullmatch(r"[a-f0-9]{40}", a.sha) or a.receipt.is_symlink():
            raise ValueError("invalid fixed input")
        with a.receipt.open("rb") as f:
            raw = f.read(8193)
        if len(raw) > 8192:
            raise ValueError("receipt too large")
        verify(json.loads(raw), a.sha, a.stage)
    except (OSError, ValueError) as e:
        sys.exit("UAH_FIXTURE_BLOCKED: " + str(e))
    print("UAH_FIXTURE_RECEIPT_PASS " + a.stage + " " + a.sha)


if __name__ == "__main__":
    main()
