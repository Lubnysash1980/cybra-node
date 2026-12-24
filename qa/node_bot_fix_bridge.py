#!/usr/bin/env python3
"""Offline Node-side bridge to exact legacy-bot review; never dispatches code or orders."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

BOT_HEAD = "46fe7e099e274b3ba158aee82a3d6301c95e080c"
BOT_TREE = "86e63c130bbc9e9c0a1d29cb7dd15fef8ba1c4f7"
NODE_BASE = "f6ddf42f52b4324819d7b0a78c5d94e35b3ad1b2"
NODE_BOT_REVIEW = "a66a5e6ab7c2b6be135c6ea9db616867162c8911"
NODE_LEDGER_REVIEW = "71b443e365172bfccc8a96e1a5f0ef3671d7c130"
RECEIPT_SHA = "0435233052091ce7d463d5619bb90f51e83637dd5b5ae4cd26d82c524c861fcb"
FILES = {
    "bottb/bot.js": ("1eedeb4319e456cbe076370e42063efbdc7e4f00", "77ff1fe98da14b3f258ab4563d36d54d7d25294199ae528961c1b1b7a334155d"),
    "+07.04.26 bot.js": ("e00632cd1ef57a0b8787cad15001af1d84769408", "146ab2a738b4d1ec0e38f576fe16887e62cfea5735dfce60ef9db5aabaaebdff")
}
AUDIT = {"qa/cybra-bot-fix/run.mjs":"15bb06c625e0e1742fbd9cb947b07fd0c2ed632f",
         "qa/cybra-bot-fix/recovery.mjs":"fcece7ed4ac1975a0ce29734f5de04a7668fb96f"}
NODE_FILES = {"ledger/base/LEDGER_MAPPING.md":"120ac2e64c9f9efadf44dc3b77e29ca9e96eff8c",
              "qa/verify_ledger_inventory.py":"b56ace7930058607ec283f5090070cc77ab247e0"}
NODE_LEDGER_FILES = {"ledger/base/LEDGER_MAPPING.md":"4f86fe0a9a139c4d8fb95f069dc7f65a775d07e8",
                     "qa/verify_ledger_inventory.py":"47c1c4b17d6f3cac5d966c1206fb418103af900e"}
NEEDLE = b"[// ================== MODULE 60: REAL TRADING FINAL FIX =================="

def sha(b):
    return hashlib.sha256(b).hexdigest()

def blob(b):
    return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()

def read_pinned(root, name, pin):
    root=Path(root).resolve(strict=True)
    p=root/name
    if p.resolve(strict=True)!=p or not p.is_file() or p.stat().st_size>1048576:
        raise ValueError("SOURCE_PATH_OR_SIZE")
    b=p.read_bytes()
    if blob(b)!=pin:
        raise ValueError("BLOB_MISMATCH")
    return b

def git(root,*args):
    env={k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_SYSTEM="/dev/null",GIT_CONFIG_GLOBAL="/dev/null",GIT_OPTIONAL_LOCKS="0")
    return subprocess.check_output(["git","--no-optional-locks","-C",str(root),*args],env=env,timeout=10,stderr=subprocess.DEVNULL).decode().strip()

def require_bot(root):
    if Path(git(root,"rev-parse","--show-toplevel")).resolve()!=Path(root).resolve() or git(root,"rev-parse","HEAD")!=BOT_HEAD or git(root,"rev-parse","HEAD^{tree}")!=BOT_TREE:
        raise ValueError("BOT_REVISION_MISMATCH")

def verify_receipt(raw):
    if len(raw)>262144 or sha(raw)!=RECEIPT_SHA:
        raise ValueError("RECEIPT_PIN_MISMATCH")
    x=json.loads(raw)
    if x["status"]!="LOCAL_SYNTAX_AND_RECOVERY_PASS" or any(x[k] is not False for k in ("candidate_execution","source_original_changed","runtime_dispatch","financial_posting","production_ready")):
        raise ValueError("RECEIPT_SCOPE")
    for row in x["source"]:
        if row["path"] not in FILES or row["candidate_sha256"]!=FILES[row["path"]][1] or not row["recovery"]["exact_readback"] or not row["recovery"]["golden_roundtrip"]:
            raise ValueError("RECEIPT_CONTENT")
    return x

def check_sources(root, receipt):
    results=[]
    for name,(pin,expected) in FILES.items():
        original=read_pinned(root,name,pin)
        if original.count(NEEDLE)!=1:
            raise ValueError("REPAIR_CONTEXT")
        candidate=original.replace(NEEDLE,NEEDLE[1:],1)
        if sha(candidate)!=expected or sha(original)!=next(x["before_sha256"] for x in receipt["source"] if x["path"]==name):
            raise ValueError("CANDIDATE_PIN_MISMATCH")
        # Parse only; never import, evaluate, spawn, or run candidate code.
        parsed=subprocess.run(["node","--input-type=module","--check"],input=candidate,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15)
        if parsed.returncode!=0:
            raise ValueError("PARSER_REJECTED")
        results.append({"path":name,"source_blob":pin,"candidate_sha256":expected,"syntax":"PASS"})
    for name,pin in AUDIT.items():
        read_pinned(root,name,pin)
    return results

def verify_node_profile(node_root):
    if Path(git(node_root,"rev-parse","--show-toplevel")).resolve()!=Path(node_root).resolve():
        raise ValueError("NODE_ROOT")
    git(node_root,"merge-base","--is-ancestor",NODE_BASE,"HEAD")
    git(node_root,"merge-base","--is-ancestor",NODE_BOT_REVIEW,"HEAD")
    try:
        git(node_root,"merge-base","--is-ancestor",NODE_LEDGER_REVIEW,"HEAD")
    except subprocess.CalledProcessError as e:
        if e.returncode != 1:
            raise
        profile,pins="PR88_STATIC_REVIEW",NODE_FILES
    else:
        profile,pins="PR87_PR88_COMBINED_REVIEW",NODE_LEDGER_FILES
    for name,pin in pins.items():
        # Require both committed and worktree bytes. Never fall back from a
        # combined profile to older mapping pins on mismatch.
        if git(node_root,"rev-parse","HEAD:"+name)!=pin:
            raise ValueError("NODE_COMMITTED_BLOB_MISMATCH")
        read_pinned(node_root,name,pin)
    return profile

def bridge(node_root,bot_root,receipt_path):
    profile=verify_node_profile(node_root)
    require_bot(bot_root)
    path=Path(receipt_path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size>262144:
        raise ValueError("RECEIPT_PATH")
    receipt=verify_receipt(path.read_bytes())
    results=check_sources(bot_root,receipt)
    return {"format":"CYBRA_NODE_BOT_FIX_BRIDGE_V1","status":"PINNED_REVIEW_VERIFIED","node_base":NODE_BASE,"node_profile":profile,"ledger_review_head":NODE_LEDGER_REVIEW if profile=="PR87_PR88_COMBINED_REVIEW" else None,"node_head":git(node_root,"rev-parse","HEAD"),"bot_head":BOT_HEAD,"bot_tree":BOT_TREE,"review_receipt_sha256":RECEIPT_SHA,"syntax":results,"test_mode":"STATIC_ONLY","main_mode":"BLOCKED","unresolved_semantic_conflicts":True,"node_running_verified":False,"remote_connection":False,"candidate_execution":False,"runtime_dispatch":False,"financial_posting":False,"live_order":False,"production_ready":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--node-checkout",required=True);p.add_argument("--bot-checkout",required=True);p.add_argument("--receipt",required=True)
    a=p.parse_args()
    try:
        print(json.dumps(bridge(a.node_checkout,a.bot_checkout,a.receipt),sort_keys=True))
    except (ValueError,OSError,KeyError,subprocess.SubprocessError,StopIteration):
        print(json.dumps({"status":"BLOCKED","runtime_dispatch":False,"financial_posting":False,"live_order":False,"production_ready":False}))
        return 2
    return 0

if __name__=="__main__":
    sys.exit(main())
