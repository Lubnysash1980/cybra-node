"""Independent daily reconciliation for explicit normalized fixture exports.

Read-only, one UTC day, no actual PSP transport and no ledger mutations.
Completeness and authenticity of real provider exports are separate live gates.
"""
import argparse
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import os
import re
import sys
import finance_gates
from finance_kill_switch import read_private
from finance_recon import diff_statements

MAX_FILE = 4 * 1024 * 1024
MAX_ROWS = 20000
FIELDS = {"schema", "source", "environment", "from_epoch", "to_epoch", "complete", "rows"}


def day_window(day):
    if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise ValueError("day must be YYYY-MM-DD")
    start = datetime.combine(date.fromisoformat(day), time.min, tzinfo=timezone.utc)
    return int(start.timestamp()), int((start+timedelta(days=1)).timestamp())


def snapshot(data, source, start, end):
    if type(data) is not dict or set(data) != FIELDS:
        raise ValueError("snapshot fields")
    if type(data["schema"]) is not int or data["schema"] != 1:
        raise ValueError("snapshot schema")
    if data["source"] != source or data["environment"] != "fixture":
        raise ValueError("fixture source required")
    if type(data["from_epoch"]) is not int or type(data["to_epoch"]) is not int or (data["from_epoch"],data["to_epoch"]) != (start,end):
        raise ValueError("same UTC day required")
    if data["complete"] is not True or not isinstance(data["rows"], list) or len(data["rows"]) > MAX_ROWS:
        raise ValueError("incomplete or excessive fixture export")
    if not all(type(row) is dict for row in data["rows"]):
        raise ValueError("row shape")
    digest = hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    return data["rows"],digest


def daily_reconcile(day, ledger, provider):
    finance_gates.assert_sandbox_only()
    if os.environ.get('FINANCE_ENV','sandbox') != 'sandbox':
        raise ValueError('fixture environment required')
    start,end = day_window(day)
    rows_a,hash_a = snapshot(ledger,"ledger_fixture",start,end)
    rows_b,hash_b = snapshot(provider,"psp_fixture",start,end)
    result = diff_statements(rows_a,rows_b)
    return {
        "schema":1,"day_utc":day,"from_epoch":start,"to_epoch":end,
        "scope":"declared_complete_same_day_fixture_only",
        "status":result["status"],"ledger_rows":len(rows_a),"provider_rows":len(rows_b),
        "missing_count":len(result["missing"]),"extra_count":len(result["extra"]),
        "mismatch_count":len(result["mismatched"]),
        "ledger_snapshot_sha256":hash_a,"provider_snapshot_sha256":hash_b,
        "source_authenticity_verified":False,"external_psp_settlement_verified":False,
        "financial_posting":False,"production_ready":False,
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--day", required=True)
    parser.add_argument("--ledger-fixture",required=True)
    parser.add_argument("--psp-fixture",required=True)
    args=parser.parse_args()
    try:
        data_a=json.loads(read_private(args.ledger_fixture,MAX_FILE))
        data_b=json.loads(read_private(args.psp_fixture,MAX_FILE))
        result=daily_reconcile(args.day,data_a,data_b)
        print(json.dumps(result,sort_keys=True))
        return 0 if result["status"]=="matched" else 3
    except Exception:
        print(json.dumps({"status":"BLOCKED","financial_posting":False,"production_ready":False}))
        return 2


if __name__=="__main__":
    raise SystemExit(main())
