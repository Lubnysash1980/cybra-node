#!/usr/bin/env python3
"""Job Controller — керує чергою задач між Runtime і Worker.

Логіка:
  1. Runtime живий → job виконується через runtime
  2. Runtime впав → job виконується через BinMixer (failover)
  3. Runtime піднявся → повертає собі свої задачі
  4. Жодна job не втрачається
  5. Кожна job має owner (runtime | binmixer | worker)
"""
import json, os, subprocess, sys, time, signal
from pathlib import Path

H = Path(os.environ.get("CYBRA_ROOT", Path(__file__).resolve().parents[2])).expanduser().resolve()
M = H / "modules"
D = Path(__file__).resolve().parent
LOG = D / "data" / "controller.log"
STATE = D / "data" / "controller_state.json"

RUNTIME_DIR = M / "module_370_runtime/data"
JOBS_DIR = RUNTIME_DIR / "jobs"
DONE_DIR = RUNTIME_DIR / "done"
FAILED_DIR = RUNTIME_DIR / "failed"

RUN = True
def stop(*a):
    global RUN; RUN = False
    _log("stop signal")
signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)

def _now(): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

def _write_json_atomic(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write(chr(10))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def _log(msg, level="info"):
    line = f"[{_now()}] [{level}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG, "a") as f: f.write(line + "\n")
        if LOG.stat().st_size > 500_000:
            lines = LOG.read_text().splitlines()
            LOG.write_text("\n".join(lines[-500:]) + "\n")
    except Exception: pass

def _run(cmd, timeout=60):
    """Run argv only. Shell command strings are rejected."""
    if not isinstance(cmd, (list, tuple)) or not cmd or not all(isinstance(x, str) for x in cmd):
        return 1, "command must be a non-empty argument list"
    try:
        r = subprocess.run(list(cmd), shell=False, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()[:300]
    except Exception as e:
        return 1, str(e)[:200]


def _recovery_allowed():
    return os.environ.get("CYBRA_ALLOW_JOB_RECOVERY") == "1"

# ═══ RUNTIME HEALTH ═══
def runtime_alive():
    """Чи живий runtime daemon."""
    rc, _ = _run(["pgrep", "-f", "module_370_runtime/runtime.py daemon"])
    return rc == 0

def binmixer_alive():
    """Чи живий binmixer."""
    rc, _ = _run(["pgrep", "-f", "module_102_binmix_daemon"])
    return rc == 0

def worker_alive():
    rc, _ = _run(["pgrep", "-f", "module_350_controller_worker/worker.py daemon"])
    return rc == 0

# ═══ RUNTIME START/STOP ═══
def start_runtime(workers=3):
    if runtime_alive():
        return True, "already running"
    if not _recovery_allowed():
        return False, "blocked: set CYBRA_ALLOW_JOB_RECOVERY=1 after reviewed approval"
    try:
        workers = int(workers)
        if not 1 <= workers <= 32:
            return False, "workers must be between 1 and 32"
        log_handle = open(LOG, "a", encoding="utf-8")
        subprocess.Popen(
            ["python3", str(M / "module_370_runtime" / "runtime.py"), "daemon", str(workers)],
            cwd=str(H), stdin=subprocess.DEVNULL, stdout=log_handle,
            stderr=subprocess.STDOUT, shell=False, start_new_session=True,
        )
        log_handle.close()
    except Exception as exc:
        return False, f"start failed: {type(exc).__name__}"
    time.sleep(2)
    if runtime_alive():
        _log("runtime started")
        return True, "started"
    return False, "start not confirmed"

def stop_runtime():
    if not _recovery_allowed():
        return False
    # Deliberately do not use pkill -f: it can match unrelated command lines.
    return False

# ═══ BINMIXER FAILOVER ═══
def binmixer_run_job(job_file, job):
    """Виконує job через BinMixer (failover режим)."""
    jid = job["id"]
    command = job.get("cmd")
    if not _recovery_allowed():
        _log(f"blocked job execution without CYBRA_ALLOW_JOB_RECOVERY: {jid}", level="warn")
        return False
    if not isinstance(command, list) or not command or not all(isinstance(arg, str) for arg in command):
        _log(f"blocked job with invalid argv schema: {jid}", level="warn")
        return False
    timeout = job.get("timeout", 300)
    if type(timeout) is not int or not 1 <= timeout <= 3600:
        _log(f"blocked job with invalid timeout: {jid}", level="warn")
        return False
    retries = job.get("retries", 0)
    retry_limit = job.get("retry", 2)
    if type(retries) is not int or type(retry_limit) is not int or not 0 <= retries <= 5 or not 0 <= retry_limit <= 5:
        _log(f"blocked job with invalid retry budget: {jid}", level="warn")
        return False
    if len(command) > 64 or any(len(arg) > 4096 or chr(0) in arg for arg in command):
        _log(f"blocked job with oversized or invalid argv: {jid}", level="warn")
        return False
    _log(f"failover → binmixer: {jid} ({job.get('name', 'unnamed')})")
    job["owner"] = "binmixer"
    job["state"] = "running"
    job["started"] = _now()
    _write_json_atomic(job_file, job)
    t0 = time.time()
    try:
        r = subprocess.run(command, shell=False, capture_output=True,
                          text=True, timeout=timeout)
        rc = r.returncode
        out = (r.stdout + r.stderr)[-500:]
    except Exception as e:
        rc = 1; out = str(e)[:300]
    duration = int((time.time()-t0)*1000)
    job["rc"] = rc; job["duration_ms"] = duration
    job["finished"] = _now(); job["output"] = out

    if rc == 0:
        job["state"] = "done"
        DONE_DIR.mkdir(parents=True, exist_ok=True)
        _write_json_atomic(DONE_DIR / f"{jid}.json", job)
        job_file.unlink()
        _log(f"  ✓ {jid} done via binmixer ({duration}ms)")
        return True
    else:
        if job.get("retries", 0) < job.get("retry", 2):
            job["retries"] = job.get("retries", 0) + 1
            job["state"] = "queued"
            _write_json_atomic(job_file, job)
            _log(f"  ↻ {jid} retry {job['retries']}")
            return False
        else:
            job["state"] = "failed"
            FAILED_DIR.mkdir(parents=True, exist_ok=True)
            _write_json_atomic(FAILED_DIR / f"{jid}.json", job)
            job_file.unlink()
            _log(f"  ✗ {jid} failed (binmixer)", level="warn")
            return False

# ═══ CYCLE ═══
def cycle():
    """Один цикл контролера."""
    actions = []
    r_alive = runtime_alive()
    b_alive = binmixer_alive()
    w_alive = worker_alive()

    # 1. Runtime впав — підняти
    if not r_alive:
        _log("runtime не працює → start", level="warn")
        ok, msg = start_runtime()
        actions.append(("start_runtime", ok))
        r_alive = runtime_alive()

    # 2. Якщо runtime ще не піднявся — failover на binmixer
    if not r_alive:
        jobs = sorted(JOBS_DIR.glob("*.json"),
                     key=lambda f: json.loads(f.read_text()).get("priority", 5))
        if jobs and b_alive and _recovery_allowed():
            _log(f"runtime down · {len(jobs)} jobs → binmixer")
            for jf in jobs[:3]:
                try:
                    j = json.loads(jf.read_text())
                    if j.get("state") == "queued":
                        ok = binmixer_run_job(jf, j)
                        actions.append(("binmixer_job", bool(ok)))
                except Exception as exc:
                    actions.append(("binmixer_job", False))
                    _log(f"job inspection failed: {type(exc).__name__}", level="error")
        elif jobs and not b_alive:
            _log("binmixer down; automatic start is gated", level="warn")
            ok = _run(["cybra-pm", "start", "binmixer"])[0] == 0 if _recovery_allowed() else False
            actions.append(("start_binmixer", ok))

    # 3. Runtime піднявся — повернути власні jobs
    if r_alive:
        jobs = list(JOBS_DIR.glob("*.json"))
        for jf in jobs:
            try:
                j = json.loads(jf.read_text())
                if j.get("owner") == "binmixer" and j.get("state") == "queued":
                    j["owner"] = "runtime"
                    jf.write_text(json.dumps(j, indent=2))
                    actions.append(("return_to_runtime", True))
                    _log(f"↩ {j['id']} → runtime")
            except Exception: pass

    # 4. Worker — self-heal
    if not w_alive:
        _log("worker offline; automatic start is gated", level="warn")
        ok = _run(["cybra-pm", "start", "controller_worker"])[0] == 0 if _recovery_allowed() else False
        actions.append(("start_worker", ok))

    state = {
        "at": _now(),
        "runtime": r_alive,
        "binmixer": b_alive,
        "worker": w_alive,
        "queued": len(list(JOBS_DIR.glob("*.json"))),
        "actions": actions,
    }
    STATE.write_text(json.dumps(state, indent=2))

    return state

def daemon(interval=30):
    _log(f"═══ Job Controller START · interval={interval}s ═══")
    while RUN:
        try: cycle()
        except Exception as e: _log(f"error: {e}", level="error")
        for _ in range(interval):
            if not RUN: break
            time.sleep(1)
    _log("═══ STOP ═══")

if __name__ == "__main__":
    import sys
    cmd = sys.argv[1] if len(sys.argv) > 1 else "cycle"
    G='\033[32m'; R='\033[31m'; Y='\033[33m'; B='\033[36m'; N='\033[0m'
    if cmd == "cycle":
        s = cycle()
        print(f"\n  {B}Runtime:{N}   {'✓' if s['runtime'] else '✗'}")
        print(f"  {B}BinMixer:{N}  {'✓' if s['binmixer'] else '✗'}")
        print(f"  {B}Worker:{N}    {'✓' if s['worker'] else '✗'}")
        print(f"  {B}Queued:{N}    {s['queued']}")
        if s["actions"]:
            print(f"  {B}Actions:{N}")
            for a, ok in s["actions"]:
                print(f"    {'✓' if ok else '✗'} {a}")
    elif cmd == "daemon":
        iv = int(sys.argv[2]) if len(sys.argv) > 2 else 30
        daemon(iv)
    elif cmd == "status":
        if STATE.exists(): print(STATE.read_text())
        else: print("(не запускався)")
    elif cmd == "log":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 30
        if LOG.exists(): print("\n".join(LOG.read_text().splitlines()[-n:]))
