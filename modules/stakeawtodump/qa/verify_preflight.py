#!/usr/bin/env python3
"""Verify sanitized preflight receipt and compare TEST/MAIN_REVIEW; never merge."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from preflight import BASE, PINS, REQUIRED, SOURCE_BLOCKERS, FIX_PLAN

HEX = re.compile(r"[0-9a-f]{64}")
FALSE_FLAGS = ("scheduler_runtime_verified","runtime_dispatch","financial_posting",
               "merge_allowed","production_ready")
FIELDS = {"format","base_sha","mode","scope","status","source_match","sources",
          "dependencies","scheduler_plan","root_matches_home","pm2_home_isolated",
          "blockers","fix_plan","sha256",*FALSE_FLAGS}
ROW_FIELDS = {"path","sha256","source","executable","bash_syntax"}

def require(condition, reason):
    if not condition:
        raise ValueError(reason)

def read_receipt(path):
    # Read only named receipt; no user secrets, process state or archive.
    p = Path(path)
    require(p.is_file() and not p.is_symlink() and p.stat().st_size <= 200_000,"RECEIPT_PATH")
    with p.open("rb") as file:
        data=file.read(200_001)
    require(len(data) <= 200_000,"RECEIPT_LIMIT")
    return json.loads(data)

def verify(value):
    require(isinstance(value, dict) and set(value) == FIELDS, "RECEIPT_FIELDS")
    sha = value["sha256"]
    require(isinstance(sha, str) and HEX.fullmatch(sha), "RECEIPT_SHA_FORMAT")
    body = {k:v for k,v in value.items() if k != "sha256"}
    check = hashlib.sha256(json.dumps(body,ensure_ascii=False,sort_keys=True,
                                    separators=(",",":"),allow_nan=False).encode()).hexdigest()
    require(sha == check, "RECEIPT_INTEGRITY")
    require(value["format"] == "CYBRA_STAKE_DUMP_PREFLIGHT_V1" and value["base_sha"] == BASE,
            "SOURCE_PIN")
    require(value["status"] == "BLOCKED" and all(value[k] is False for k in FALSE_FLAGS),
            "NO_EXECUTION_OR_APPROVAL")
    require(value["mode"] in ("TEST","MAIN_REVIEW") and value["scope"] in ("ACTUAL_READ_ONLY","FIXTURE"),
            "MODE_SCOPE")
    for flag in ("root_matches_home","pm2_home_isolated","source_match"):
        require(type(value[flag]) is bool, "FLAG")
    require(isinstance(value["sources"],list) and len(value["sources"]) == len(PINS), "SOURCE_ROWS")
    require([row.get("path") if isinstance(row,dict) else None for row in value["sources"]] == sorted(PINS),
            "SOURCE_PATH_ORDER")
    for row in value["sources"]:
        require(set(row)==ROW_FIELDS,"SOURCE_ROW_FIELDS")
        match = row["sha256"] == PINS[row["path"]]
        require(row["sha256"] is None or (isinstance(row["sha256"],str) and HEX.fullmatch(row["sha256"])),
                "SOURCE_SHA")
        require(row["source"] == ("MATCH" if match else "MISSING_OR_MISMATCH"), "SOURCE_STATUS")
        is_shell=row["path"].endswith(".sh")
        require(type(row["executable"]) is bool if is_shell else row["executable"] is None, "SCRIPT_MODE")
        expect = ("PASS","FAIL","UNAVAILABLE") if match and is_shell else (
                ("NOT_APPLICABLE",) if match else ("NOT_RUN",))
        require(row["bash_syntax"] in expect, "SOURCE_SYNTAX")
    all_match=all(r["source"]=="MATCH" for r in value["sources"])
    require(value["source_match"] is all_match, "SOURCE_MATCH")
    deps = value["dependencies"]
    require(isinstance(deps,dict) and set(deps)==set(REQUIRED) and all(type(v) is bool for v in deps.values()),
            "DEPENDENCIES")
    topo=value["scheduler_plan"]
    require(topo in ("PLAN_ONLY","UNVERIFIED","NONE","CONFLICT","INVALID"),"SCHEDULER")
    expected=list(SOURCE_BLOCKERS) if all_match else ["SOURCE_MISMATCH_REVIEW_REQUIRED"]
    if not all(deps.values()): expected.append("MISSING_DEPENDENCIES")
    if any(r["path"].endswith(".sh") and (not r["executable"] or r["bash_syntax"]!="PASS") for r in value["sources"]):
        expected.append("SCRIPT_MODE_OR_SYNTAX")
    if not value["root_matches_home"]: expected.append("HARDCODED_HOME_CHECKOUT_NOT_MATCHED")
    if not value["pm2_home_isolated"]: expected.append("PM2_HOME_NOT_ISOLATED")
    if topo!="PLAN_ONLY": expected.append("SCHEDULER_"+topo)
    require(value["blockers"]==expected and value["fix_plan"]==list(FIX_PLAN),"BLOCKER_MISMATCH")
    return {"integrity":"PASS","source_match":all_match,"mode":value["mode"],
            "scope":value["scope"],"receipt_sha256":sha,"status":"BLOCKED",
            "merge_allowed":False,"production_ready":False,"financial_posting":False}

def compare(test, main):
    a,b=verify(test),verify(main)
    require(a["mode"]=="TEST" and b["mode"]=="MAIN_REVIEW","COMPARE_MODE")
    require(a["scope"]==b["scope"],"COMPARE_SCOPE")
    require(a["source_match"] and b["source_match"],"COMPARE_SOURCE")
    keys=("sources","dependencies","scheduler_plan","root_matches_home","pm2_home_isolated")
    return {"integrity":"PASS","source_pin":BASE,"same_environment_observation":all(test[k]==main[k] for k in keys),
            "status":"BLOCKED","merge_allowed":False,"production_ready":False,"financial_posting":False,
            "test_receipt":a["receipt_sha256"],"main_receipt":b["receipt_sha256"]}

def main():
    p=argparse.ArgumentParser(description="Independent format/digest consistency check, not attestation.")
    p.add_argument("receipt")
    p.add_argument("--compare-main")
    a=p.parse_args()
    try:
        out=compare(read_receipt(a.receipt),read_receipt(a.compare_main)) if a.compare_main else verify(read_receipt(a.receipt))
        print(json.dumps(out,sort_keys=True))
        return 0  # Receipt verification only; runtime status remains BLOCKED.
    except (ValueError,TypeError,OSError,KeyError):
        print(json.dumps({"integrity":"FAIL","status":"BLOCKED","merge_allowed":False}))
        return 2
if __name__=="__main__":
    raise SystemExit(main())
