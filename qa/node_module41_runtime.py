#!/usr/bin/env python3
"""Owner-invoked exact-head PAPER runner bridge; no real exchange, secrets, or PM2."""
import argparse
from decimal import Decimal, ROUND_HALF_UP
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
# V90 separate PAPER mode; preserve the original 16-case V1 bridge.
NET_PINS={
    "qa/node_module41_net_training.mjs":"2ffdbdd287288d40e202417810a6f75ba6c66c981b9cd4cd378ffb1efec1b1be",
    "qa/node_module41_net_profit.mjs":"22a9d63c4dd4d59e473fa5576a57f221d5b74f742d7c7a06db21fbbbb697bab3",
}
def verify_net_report(data,expected=None):
    if len(data)>65536: raise ValueError("NET_REPORT_LIMIT")
    obj=json.loads(data)
    if obj.get("format")!="CYBRA_NODE_NET_SESSION_PAPER_V2" or obj.get("mode")!="PAPER_ONLY" or obj.get("policy")!="net_session_v2": raise ValueError("NET_REPORT_MODE")
    for key in ("financial_posting","live_order","production_ready","full_legacy_bot_executed","pm2_verified"):
        if obj.get(key) is not False: raise ValueError("NET_REPORT_SCOPE")
    if obj.get("safe_stop") is not True or obj.get("position") is not None: raise ValueError("NET_SAFE_STOP")
    for k in ("seed","budget","ticks_requested","ticks_processed","opened","closed","wins","losses","pool_decrease_count"):
        if type(obj.get(k)) is not int or obj[k]<0: raise ValueError("NET_COUNTS")
    if obj["opened"]!=obj["closed"] or obj["wins"]+obj["losses"]>obj["closed"] or not 1<=obj["ticks_processed"]<=obj["ticks_requested"]<=86400: raise ValueError("NET_COUNTS")
    if expected is not None and any(obj.get(k)!=v for k,v in expected.items()): raise ValueError("NET_INPUT_BINDING")
    clean=dict(obj);declared=clean.pop("sha256",None)
    if digest(json_bytes(clean))!=declared: raise ValueError("NET_REPORT_HASH")
    vals={}
    for k in ("gross_realized","venue_fees","clean_realized","distributable_profit","net_loss","owner_pool","trader_net","balance"):
        import re
        if not isinstance(obj.get(k),str) or not re.fullmatch(r"-?[0-9]{1,18}\.[0-9]{8}",obj[k]): raise ValueError("NET_DECIMAL")
        vals[k]=Decimal(obj[k])
    net=vals["clean_realized"]; owner=(max(net,Decimal(0))*100).quantize(Decimal(1),rounding=ROUND_HALF_UP)//2/100
    eps=Decimal("0.00000003")
    if vals["venue_fees"]<0 or abs(vals["gross_realized"]-vals["venue_fees"]-net)>eps or vals["owner_pool"]!=owner or abs(vals["trader_net"]+vals["owner_pool"]-net)>eps or abs(vals["balance"]-obj["budget"]-vals["trader_net"])>eps or vals["distributable_profit"]!=max(net,Decimal(0)) or vals["net_loss"]!=max(-net,Decimal(0)): raise ValueError("NET_ACCOUNTING")
    return obj
def run_net_verified_bytes(root,*,ticks=213,seed=41,scenario="mixed",pair="DOGE/USDT",direction="mixed",budget=10000,entry_fee="0.04",exit_fee="0.04"):
    root=Path(root).resolve(strict=True)
    for name,pin in NET_PINS.items():
        p=root/name
        if p.resolve(strict=True)!=p or not p.is_file() or p.stat().st_size>1048576 or digest(p.read_bytes())!=pin: raise ValueError("NET_SOURCE_PIN")
    node=shutil.which("node")
    if not node: raise ValueError("NODE_MISSING")
    if type(ticks) is not int or not 1<=ticks<=86400 or type(seed) is not int or not 1<=seed<=4294967295 or type(budget) is not int or not 100<=budget<=100000: raise ValueError("NET_INPUT")
    runner=root/"qa/node_module41_net_profit.mjs"
    args=[node,"--permission","--allow-fs-read="+str(root/"qa"),str(runner),"--paper-only","--ticks",str(ticks),"--seed",str(seed),"--scenario",scenario,"--pair",pair,"--direction",direction,"--budget",str(budget),"--entry-fee",entry_fee,"--exit-fee",exit_fee]
    result=subprocess.run(args,cwd=root,env={},capture_output=True,timeout=45,check=True)
    return verify_net_report(result.stdout,{"ticks_requested":ticks,"seed":seed,"budget":budget,"scenario":scenario,"pair":pair,"direction":direction,"entry_fee_pct":entry_fee,"exit_fee_pct":exit_fee})
def net_bridge(node_root,**kwargs):
    node_root=Path(node_root).resolve(strict=True)
    if Path(git(node_root,"rev-parse","--show-toplevel")).resolve()!=node_root: raise ValueError("ROOT")
    git(node_root,"merge-base","--is-ancestor",NODE_BASE,"HEAD")
    r=run_net_verified_bytes(node_root,**kwargs)
    body={"format":"CYBRA_NODE_NET_SESSION_BRIDGE_V2","status":"ISOLATED_PAPER_PASS","node_head":git(node_root,"rev-parse","HEAD"),"node_tree":git(node_root,"rev-parse","HEAD^{tree}"),"source_pins":NET_PINS,"paper_receipt":r,"financial_posting":False,"live_order":False,"production_ready":False,"pm2_verified":False}
    return {**body,"sha256":digest(json_bytes(body))}
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--node-checkout",required=True);p.add_argument("--bot-checkout");p.add_argument("--paper-only",action="store_true",required=True)
    p.add_argument("--net-session-v2",action="store_true");p.add_argument("--ticks",type=int,default=213);p.add_argument("--seed",type=int,default=41);p.add_argument("--scenario",choices=("mixed","up","down"),default="mixed");p.add_argument("--pair",choices=("DOGE/USDT","BTC/USDT","ETH/USDT"),default="DOGE/USDT");p.add_argument("--direction",choices=("mixed","long","short"),default="mixed");p.add_argument("--budget",type=int,default=10000);p.add_argument("--entry-fee",default="0.04");p.add_argument("--exit-fee",default="0.04");a=p.parse_args()
    try:
        if a.net_session_v2: r=net_bridge(a.node_checkout,ticks=a.ticks,seed=a.seed,scenario=a.scenario,pair=a.pair,direction=a.direction,budget=a.budget,entry_fee=a.entry_fee,exit_fee=a.exit_fee)
        else:
            if not a.bot_checkout: raise ValueError("BOT_CHECKOUT_REQUIRED")
            r=bridge(a.node_checkout,a.bot_checkout)
        print(json.dumps(r,separators=(",",":")))
    except (ValueError,KeyError,OSError,subprocess.SubprocessError): print(json.dumps({"status":"BLOCKED","financial_posting":False,"live_order":False,"production_ready":False}));raise SystemExit(2)
