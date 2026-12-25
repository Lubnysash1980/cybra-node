#!/usr/bin/env python3
"""Owner-invoked exact-head PAPER runner bridge; no real exchange, secrets, or PM2."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import shutil

BOT_HEAD="44a5d5b6d1eeb9999977adb6e952b1ce7cf7e023"
BOT_TREE="9c72d64d3dc6d4779f46cd691fa3b816e46b4e8b"
PINS={"bottb/bot.js":"69257a1f5dc61c65352bef315ec9ea1db09208af596580658d862fc5322fcea9",
      "+07.04.26 bot.js":"a37b537bdc84ab34dac55290891c156214a1af3b255f8c7790f2fae47ef0a96f",
      "qa/cybra-bot-fix/paper-runtime.mjs":"6132813df6af9c6f8a793e64cd6050e335576e870f2f73afcf3a5e796f3d1442"}
NODE_BASE="a66a5e6ab7c2b6be135c6ea9db616867162c8911"
def digest(b): return hashlib.sha256(b).hexdigest()
def json_bytes(x): return json.dumps(x,ensure_ascii=False,separators=(",",":")).encode()
def verify_report(data):
    if len(data)>65536: raise ValueError("REPORT_LIMIT")
    obj=json.loads(data)
    if obj.get("format")!="CYBRA_LEGACY_PAPER_RUNTIME_V1" or obj.get("mode")!="PAPER_ONLY" or obj.get("runner_sha256")!=PINS["qa/cybra-bot-fix/paper-runtime.mjs"]: raise ValueError("REPORT_MODE")
    for k in ("full_legacy_bot_executed","node_remote_verified","pm2_verified","financial_posting","live_order","production_ready"):
        if obj.get(k) is not False: raise ValueError("REPORT_SCOPE")
    if obj.get("tests_passed")!=16 or obj.get("node_process_exit_verified") is not True or obj.get("safe_stop")!={"ready":True,"signal":"SIGTERM","exit_confirmed":True}: raise ValueError("RESULT")
    rows=obj.get("rows",[])
    if len(rows)!=2 or {r.get("path") for r in rows}!={"bottb/bot.js","+07.04.26 bot.js"}: raise ValueError("ROWS")
    for r in rows:
        if r.get("candidate_sha256")!=PINS[r["path"]] or r.get("pass")!=8 or len(set(r.get("module_41_cases",[])))!=8: raise ValueError("CASES")
    clean=dict(obj);pin=clean.pop("receipt_sha256",None)
    if digest(json_bytes(clean))!=pin: raise ValueError("REPORT_HASH")
    return obj
def run_verified_bytes(root):
    root=Path(root).resolve(strict=True)
    for name,pin in PINS.items():
        p=root/name
        if p.resolve(strict=True)!=p or not p.is_file() or p.stat().st_size>1048576 or digest(p.read_bytes())!=pin: raise ValueError("SOURCE_PIN")
    node=shutil.which("node")
    if not node: raise ValueError("NODE_MISSING")
    result=subprocess.run([node,str(root/"qa/cybra-bot-fix/paper-runtime.mjs"),"--run"],cwd=root,env={},capture_output=True,timeout=20,check=True)
    return verify_report(result.stdout)
def git(root,*args):
    return subprocess.check_output(["git","--no-optional-locks","-C",str(root),*args],env={"PATH":os.environ.get("PATH","/usr/bin:/bin"),"GIT_CONFIG_SYSTEM":"/dev/null","GIT_CONFIG_GLOBAL":"/dev/null","GIT_OPTIONAL_LOCKS":"0"},stderr=subprocess.DEVNULL,timeout=10).decode().strip()
def bridge(node_root,bot_root):
    node_root=Path(node_root).resolve(strict=True);bot_root=Path(bot_root).resolve(strict=True)
    if Path(git(node_root,"rev-parse","--show-toplevel")).resolve()!=node_root or Path(git(bot_root,"rev-parse","--show-toplevel")).resolve()!=bot_root: raise ValueError("ROOT")
    git(node_root,"merge-base","--is-ancestor",NODE_BASE,"HEAD")
    if git(bot_root,"rev-parse","HEAD")!=BOT_HEAD or git(bot_root,"rev-parse","HEAD^{tree}")!=BOT_TREE: raise ValueError("BOT_CHECKOUT")
    r=run_verified_bytes(bot_root)
    body={"format":"CYBRA_NODE_PAPER_BRIDGE_V1","status":"ISOLATED_PAPER_PASS","node_head":git(node_root,"rev-parse","HEAD"),"bot_head":BOT_HEAD,"bot_tree":BOT_TREE,"runner_receipt_sha256":r["receipt_sha256"],"tests_passed":16,"safe_stop":True,"pm2_verified":False,"full_bot_executed":False,"financial_posting":False,"live_order":False,"production_ready":False}
    return {**body,"sha256":digest(json_bytes(body))}
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--node-checkout",required=True);p.add_argument("--bot-checkout",required=True);p.add_argument("--paper-only",action="store_true",required=True);a=p.parse_args()
    try: print(json.dumps(bridge(a.node_checkout,a.bot_checkout),separators=(",",":")))
    except (ValueError,KeyError,OSError,subprocess.SubprocessError): print(json.dumps({"status":"BLOCKED","financial_posting":False,"live_order":False,"production_ready":False}));raise SystemExit(2)
