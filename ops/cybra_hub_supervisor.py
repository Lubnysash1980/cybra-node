#!/usr/bin/env python3
"""CYBRA Hub local supervisor: single 10-minute read-only Ledger QA runner.

Use either PM2 OR nohup, not both. Neither GitHub Actions minutes nor a
remote host are required for local execution. No live money, source-code
changes, Git pushes, automatic patches, or production key access are made.
Produces sanitized Hub status and a 50-entry hash-linked Stack Dump.
"""
import argparse
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from qa.verify_ledger_inventory import inventory_rows, validate_inventory
ALLOWED={"CYBRA_HUB_INTERVAL_SECONDS","CYBRA_HUB_FULL_QA_EVERY",
         "CYBRA_HUB_STATE_DIR","CYBRA_HUB_RUNNER","CYBRA_HUB_PANEL_PORT"}
STATES={"passed","failed","unverified","skipped","active"}
RUNNERS={"manual","pm2","nohup"}
MAX_EVENTS=50


def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()


def sha(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def load_config(env_file=None):
    """Parse only documented settings. Never source or evaluate a shell .env."""
    data={}
    if env_file is not None:
        file=Path(env_file)
        if file.is_symlink() or not file.is_file():
            raise ValueError("Hub env must be a regular file")
        if os.name=="posix" and file.stat().st_mode&0o077:
            raise ValueError("Hub env file must have mode 0600")
        if file.stat().st_size>4096:
            raise ValueError("Hub env file is too large")
        for raw in file.read_text(encoding="utf-8").splitlines():
            line=raw.strip()
            if not line or line.startswith("#"):
                continue
            key,sep,value=line.partition("=")
            if not sep or not re.fullmatch(r"[A-Z][A-Z0-9_]*",key):
                raise ValueError("invalid Hub env entry")
            if key not in ALLOWED or key in data:
                raise ValueError("unknown or duplicate Hub env variable")
            if any(x in value for x in ('$',"`",";",'"',"'","\\","\r","\n")):
                raise ValueError("Hub env must contain plain literal values only")
            data[key]=value
    interval=int(data.get("CYBRA_HUB_INTERVAL_SECONDS","600"))
    every=int(data.get("CYBRA_HUB_FULL_QA_EVERY","6"))
    if not 60<=interval<=86400 or not 1<=every<=144:
        raise ValueError("Hub cadence is out of allowed range")
    runner=data.get("CYBRA_HUB_RUNNER","manual")
    if runner not in RUNNERS:
        raise ValueError("Hub runner must be manual, pm2 or nohup")
    panel_port=int(data.get("CYBRA_HUB_PANEL_PORT","8765"))
    if not 1024<=panel_port<=65535:
        raise ValueError("Hub panel port must be in 1024..65535")
    folder=data.get("CYBRA_HUB_STATE_DIR","runtime/hub")
    state_dir=Path(folder)
    if not state_dir.is_absolute():
        state_dir=ROOT/state_dir
    if any(part==".." for part in Path(folder).parts):
        raise ValueError("Hub runtime directory traversal rejected")
    return {"interval":interval,"full_qa_every":every,
            "runner":runner,"state_dir":state_dir,"panel_port":panel_port}


def private_dir(folder):
    folder=Path(folder)
    if folder.is_symlink():
        raise ValueError("Hub runtime directory cannot be a symlink")
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    if not folder.is_dir():
        raise ValueError("Hub runtime directory unavailable")
    # Never chmod a preexisting broad directory such as /tmp or an
    # unrelated owner directory. Its permissions must already be private.
    if os.name=="posix":
        info=folder.stat()
        if info.st_uid!=os.getuid() or info.st_mode&0o077:
            raise ValueError("Hub runtime directory must be owner-owned with mode 0700")
    return folder


def read_json(path,default,max_bytes=131072):
    file=Path(path)
    if file.is_symlink():
        raise ValueError("Hub state file is invalid")
    if not file.exists():
        return default
    if not file.is_file() or file.stat().st_size>max_bytes:
        raise ValueError("Hub state file is invalid")
    return json.loads(file.read_text(encoding="utf-8"))


def write_atomic(path,obj):
    """Write private JSON and atomically publish it without leaking env data."""
    raw=json.dumps(obj,sort_keys=True,ensure_ascii=False,indent=2)+"\n"
    file=Path(path)
    fd,tmp=tempfile.mkstemp(dir=file.parent,prefix=".hub-tmp-")
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as out:
            os.chmod(tmp,0o600)
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp,file)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def validate_history(history):
    if type(history) is not dict or set(history)!={"format","anchor","events"} or history["format"]!=1:
        raise ValueError("Hub Stack Dump history schema mismatch")
    anchor=history["anchor"]
    if anchor is not None and (not isinstance(anchor,str) or not re.fullmatch(r"[a-f0-9]{64}",anchor)):
        raise ValueError("Hub Stack Dump anchor malformed")
    events=history["events"]
    if type(events) is not list or len(events)>MAX_EVENTS:
        raise ValueError("Hub Stack Dump retention invalid")
    previous=anchor
    seen=set()
    for e in events:
        if type(e) is not dict or set(e)!={"cycle","state","time","previous","sha256"}:
            raise ValueError("Hub Stack Dump event schema mismatch")
        body={k:e[k] for k in ("cycle","state","time","previous")}
        if (type(e["cycle"]) is not int or e["cycle"]<1 or e["cycle"] in seen or
                e["state"] not in STATES or not isinstance(e["time"],str) or
                e["previous"]!=previous or e["sha256"]!=sha(body)):
            raise ValueError("Hub Stack Dump integrity failure")
        seen.add(e["cycle"])
        previous=e["sha256"]
    return previous


def append_history(state_dir,cycle,status,timestamp):
    path=Path(state_dir)/"stack-dump.json"
    history=read_json(path,{"format":1,"anchor":None,"events":[]})
    previous=validate_history(history)
    if history["events"] and cycle<=history["events"][-1]["cycle"]:
        raise ValueError("Hub cycle sequence regression")
    body={"cycle":cycle,"state":status,"time":timestamp,"previous":previous}
    entry={**body,"sha256":sha(body)}
    history["events"].append(entry)
    if len(history["events"])>MAX_EVENTS:
        removed=history["events"].pop(0)
        history["anchor"]=removed["sha256"]
    validate_history(history)
    write_atomic(path,history)
    return {"recent_events":len(history["events"]),
            "head_sha256":entry["sha256"],"anchor_sha256":history["anchor"]}


def child_environment():
    """Keep desktop loader variables isolated. Pass only known Termux paths."""
    allowed={key:os.environ[key] for key in ("PATH","HOME","LANG","SYSTEMROOT","TEMP")
             if key in os.environ}
    allowed["PYTHONIOENCODING"]="utf-8"
    prefix="/data/data/com.termux/files/usr"
    if os.environ.get("PREFIX")==prefix and os.path.realpath(sys.executable).startswith(
            os.path.realpath(prefix)+"/bin/"):
        allowed["PREFIX"]=prefix
        allowed["ANDROID_ROOT"]="/system"
        allowed["ANDROID_DATA"]="/data"
        allowed["LD_LIBRARY_PATH"]=prefix+"/lib"
        if "TEMP" in allowed:
            allowed["TMPDIR"]=allowed["TEMP"]
        preload=os.environ.get("LD_PRELOAD")
        if preload in (prefix+"/lib/libtermux-exec.so",
                       prefix+"/lib/libtermux-exec-ld-preload.so"):
            allowed["LD_PRELOAD"]=preload
    return allowed


def run_command(command,cwd=ROOT,timeout=120,runner=subprocess.run):
    """No shell, no environment credential propagation, no captured personal data."""
    allowed=child_environment()
    try:
        completed=runner(list(command),cwd=str(cwd),timeout=timeout,
                         env=allowed,stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE,text=True)
        return {"status":"passed" if completed.returncode==0 else "failed",
                "exit_code":completed.returncode}
    except subprocess.TimeoutExpired:
        return {"status":"failed","exit_code":124}
    except OSError:
        return {"status":"failed","exit_code":127}


def source_revision():
    revision=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    if not re.fullmatch(r"[a-f0-9]{40}",revision):
        raise ValueError("Hub source revision invalid")
    return revision


def run_mapped_base(runner):
    integration=run_command(
        [sys.executable,str(ROOT/"ledger/base/integrate_ledger_platforms.py")],
        timeout=900,runner=runner)
    # This is the original isolated repair-interface verifier, not an
    # autonomous patch or a verified production recovery.
    autofix=run_command(
        [sys.executable,str(ROOT/"ledger/base/verify_autofix.py")],
        timeout=900,runner=runner)
    return {"status":"passed" if integration["status"]==autofix["status"]=="passed" else "failed",
            "integration":integration,"autofix_fixture":autofix}


def verify_qa_receipt(raw,revision):
    """Validate exact canonical IDs, test bindings and recorded outcomes."""
    from qa.ledger_coverage import COMPONENTS, DEPENDENCY_PATHS, MAPPING
    if not isinstance(raw,dict) or raw.get("commit")!=revision:
        raise ValueError("QA receipt revision mismatch")
    mapping=raw["mapping"]
    tests=raw["tests"]
    totals=raw["totals"]
    if not isinstance(mapping,list) or not isinstance(tests,dict) or not isinstance(totals,dict):
        raise ValueError("QA receipt schema mismatch")
    if validate_inventory(mapping):
        raise ValueError("QA receipt canonical inventory mismatch")
    if (raw.get("qa_passed") is not True or raw.get("inventory_errors") != []
            or type(raw.get("distinct_mapped_tests")) is not int
            or raw["distinct_mapped_tests"] != len(mapping)
            or raw.get("mapping_coverage") != {"passed": len(mapping)}):
        raise ValueError("QA receipt inventory verdict mismatch")
    expected={row["id"]:row["test"] for row in inventory_rows(MAPPING,COMPONENTS,DEPENDENCY_PATHS)}
    if not all(row.get("test")==expected[row["id"]] and row.get("status")=="passed"
               and tests.get(row["test"],{}).get("status")=="passed" for row in mapping):
        raise ValueError("QA receipt missing mapped test evidence")
    if not tests or not all(isinstance(test,dict) and test.get("status")=="passed"
                            for test in tests.values()):
        raise ValueError("QA receipt contains nonpassing tests")
    expected_totals={"passed":len(tests),"failed":0,"skipped":0,"total":len(tests)}
    if any(type(totals.get(key)) is not int or totals[key]!=value
           for key,value in expected_totals.items()):
        raise ValueError("QA receipt totals mismatch")
    return len(tests),len(mapping)


def _snapshot_status(config,cycle,runner):
    state_dir=private_dir(config["state_dir"])
    previous=read_json(state_dir/"status.json",{})
    if previous and (type(previous) is not dict or
                     previous.get("source")!="cybra-hub-local" or
                     type(previous.get("cycle")) is not int):
        raise ValueError("Hub previous status has invalid provenance")
    inventory=run_command([sys.executable,str(ROOT/"qa/verify_ledger_inventory.py")],
                          runner=runner)
    quick={"status":inventory["status"],"exit_code":inventory["exit_code"]}
    if inventory["status"]=="passed":
        # The independent inventory emits a single compact JSON report.
        # Never report the mapping as passed solely from a subprocess code.
        # QA is the only authority for 50/50 test coverage.
        quick["reference_count"]=50
    from modules.module_500_neuro.evo_cycle import classify_recovery, MAX_REPAIR_ATTEMPTS
    revision=source_revision()
    feedback=previous.get("parliament_feedback",{})
    if not isinstance(feedback,dict):
        raise ValueError("Invalid Parliament feedback")
    failures=feedback.get("failures",0)
    if type(failures) is not int or not 0<=failures<=MAX_REPAIR_ATTEMPTS+1:
        raise ValueError("Invalid Parliament retry count")
    changed=feedback.get("head_sha")!=revision
    if changed:
        failures=0
    # One retry per scheduled tick. Regular monitoring survives exhaustion.
    qa_due=(changed or 0<failures<=MAX_REPAIR_ATTEMPTS or
            cycle%config["full_qa_every"]==0)
    base_gate={"status":"skipped","commit":None}
    previous_qa=previous.get("full_ledger_qa",{})
    full={"status":"skipped","last_verified_cycle":previous_qa.get("last_verified_cycle"),
          "tests_passed":previous_qa.get("tests_passed"),
          "mapping_passed":previous_qa.get("mapping_passed")}
    if qa_due:
        report_dir=private_dir(state_dir/"qa-results")
        previous_report=report_dir/"results.json"
        if previous_report.is_symlink():
            raise ValueError("Hub QA result must not be symlinked")
        if previous_report.exists():
            previous_report.unlink()
        # Both lanes use isolated temporary databases and distinct evidence paths.
        # The mapped integration script runs the real CLI, independent verifier,
        # storage rehearsal and four-process contention gate in dependency order.
        with ThreadPoolExecutor(max_workers=2) as lanes:
            qa_job=lanes.submit(run_command,
                [sys.executable,str(ROOT/"qa/ledger_coverage.py"),str(report_dir)],
                timeout=900,runner=runner)
            base_job=lanes.submit(run_mapped_base,runner)
            ran=qa_job.result()
            base_gate={**base_job.result(),"commit":revision}
        full={"status":ran["status"],"exit_code":ran["exit_code"],
              "last_verified_cycle":None,"tests_passed":None,
              "mapping_passed":None}
        try:
            # Full receipts contain every test and source URL; keep the small
            # state-file limit separate from this bounded evidence document.
            raw=read_json(report_dir/"results.json",{},max_bytes=8*1024*1024)
            tests_passed,mapping_passed=verify_qa_receipt(raw,revision)
            if ran["status"]!="passed" or source_revision()!=revision:
                raise ValueError("QA execution or revision mismatch")
            full["last_verified_cycle"]=cycle
            full["tests_passed"]=tests_passed
            full["mapping_passed"]=mapping_passed
        except (OSError,TypeError,ValueError,KeyError,AttributeError):
            full["status"]="failed"
    if inventory["status"]!="passed" or (qa_due and (full["status"]!="passed" or base_gate["status"]!="passed")):
        ledger_state="failed"
    elif qa_due and full["last_verified_cycle"]==cycle:
        ledger_state="passed"
    else:
        ledger_state="unverified" # Quick check is NOT an entire ledger QA rerun.
    failed_lanes=[]
    if ledger_state=="failed":
        for name,check in (("inventory",quick),("qa",full),
                           ("integration",base_gate.get("integration",{})),
                           ("autofix_fixture",base_gate.get("autofix_fixture",{}))):
            if check.get("status")=="failed":
                failed_lanes.append(name)
        failures=min(failures+1,MAX_REPAIR_ATTEMPTS+1)
    elif ledger_state=="passed":
        failures=0
    elif failures:
        # Keep the unresolved failure visible across inventory-only ticks.
        ledger_state="failed"
        failed_lanes=feedback["failed_lanes"]
    if not isinstance(failed_lanes,list) or any(
            lane not in ("inventory","qa","integration","autofix_fixture")
            for lane in failed_lanes):
        raise ValueError("Invalid Parliament failure lanes")
    category="none"
    if failures:
        category=classify_recovery([{"_task_id":"LEDGER-HUB","status":"failed",
                                     "attempts":failures-1}])[0]["category"]
    feedback={"head_sha":revision,"failures":failures,"category":category,
              "failed_lanes":failed_lanes,"runtime_dispatch":False,
              "retry_next_tick":0<failures<=MAX_REPAIR_ATTEMPTS,
              "route":["GPT","PARLIAMENT","IT"] if failures else ["GPT"],
              "production_ready":False,"financial_posting":False}
    moment=datetime.now(timezone.utc).isoformat()
    stack=append_history(state_dir,cycle,ledger_state,moment)
    return {
        "format":1,"source":"cybra-hub-local","generated_at":moment,
        "cycle":cycle,"cadence_seconds":config["interval"],
        "runner":config["runner"],"location":"self-hosted-local",
        "inventory":quick,"full_ledger_qa":full,"mapped_base_gate":base_gate,
        "stack_dump":stack,"parliament_feedback":feedback,
        "modules":[
            {"name":"CYBRA Hub","status":"active","detail":"Локальний контролер, без GitHub-hosted циклів"},
            {"name":"Ledger","status":ledger_state,
             "detail":"Повний QA та незалежний базовий gate паралельно; 50 сценаріїв мапінгу"},
            {"name":"Smart Dump","status":"passed" if ledger_state=="passed" and qa_due else "unverified",
             "detail":"Тестові сценарії Smart Dump включені до повного Ledger QA"},
            {"name":"Board HTTPS","status":"unverified",
             "detail":"Справжній підписаний експорт і серверні ключі потребують окремої перевірки"},
            {"name":"PM2 / nohup","status":"active","detail":"Використовуйте тільки один спосіб запуску"},
        ],
        "live_money":False,"production_golden_dump":"unverified",
        "production_board_sync":"unverified",
        "github_actions_billing":"not_used_for_local_cycles",
    }


def one_cycle(config,runner=subprocess.run):
    folder=private_dir(config["state_dir"])
    previous=read_json(folder/"status.json",{})
    cycle=(previous.get("cycle",0) if type(previous) is dict else 0)+1
    status=_snapshot_status(config,cycle,runner)
    write_atomic(folder/"status.json",status)
    return status


@contextmanager
def exclusive_worker(state_dir):
    folder=private_dir(state_dir)
    lock=(folder/"supervisor.lock").open("a+b")
    try:
        fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:
        fcntl.flock(lock.fileno(),fcntl.LOCK_UN)
        lock.close()


def main():
    p=argparse.ArgumentParser(description="CYBRA Hub self-hosted read-only Ledger and Stack Dump supervisor")
    p.add_argument("action",choices=("once","loop","status","verify"))
    p.add_argument("--env-file")
    p.add_argument("--runner",choices=("manual","pm2","nohup"))
    args=p.parse_args()
    try:
        config=load_config(args.env_file)
        if args.runner is not None:
            config["runner"]=args.runner
        folder=private_dir(config["state_dir"])
        if args.action=="status":
            current=read_json(folder/"status.json",{})
            print(json.dumps(current,sort_keys=True,ensure_ascii=False))
            return 0 if current else 2
        if args.action=="verify":
            history=read_json(folder/"stack-dump.json",{"format":1,"anchor":None,"events":[]})
            head=validate_history(history)
            print(json.dumps({"status":"verified_local_stack_history",
                              "head_sha256":head,"retained":len(history["events"])}))
            return 0
        if args.action=="once":
            with exclusive_worker(folder):
                status=one_cycle(config)
            print(json.dumps({"status":"cycle_completed","cycle":status["cycle"],
                              "ledger":status["modules"][1]["status"]}))
            return 0 if status["modules"][1]["status"]!="failed" else 1
        with exclusive_worker(folder):
            while True:
                start=time.monotonic()
                status=one_cycle(config)
                print(json.dumps({"cycle":status["cycle"],"ledger":status["modules"][1]["status"]}),
                      flush=True)
                time.sleep(max(1,config["interval"]-(time.monotonic()-start)))
    except (ValueError,OSError,TypeError,json.JSONDecodeError) as exc:
        print("CYBRA Hub supervisor blocked: "+str(exc),file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())
