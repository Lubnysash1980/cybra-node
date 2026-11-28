#!/usr/bin/env python3
"""CYBRA PM — supervisor для всіх фонових процесів.
Стежить за кожним процесом у конфізі, перезапускає якщо впав,
веде метрики restart-ів, ротує логи.
"""
import json, os, sys, time, subprocess, signal, shutil, shlex
from pathlib import Path

H = Path(os.environ.get("CYBRA_ROOT", Path(__file__).resolve().parents[2])).expanduser().resolve()
CFG = H / "config" / "pm_processes.json"
STATE = H / "config" / "pm_state.json"
METRICS = H / "config" / "pm_metrics.jsonl"
PM_LOG = H / "logs" / "pm.log"

RUN = True


def _pm_actions_allowed():
    return os.environ.get("CYBRA_ALLOW_PM_ACTIONS") == "1"


def _mutation_block(action):
    return None if _pm_actions_allowed() else {
        "ok": False, "blocked": True,
        "error": f"{action} blocked; require CYBRA_ALLOW_PM_ACTIONS=1 after review",
    }


def _require_primary_root():
    primary = (Path.home() / "CYBRA").resolve()
    if H != primary:
        raise RuntimeError(f"PM action blocked outside primary CYBRA root: {H}")


def _is_phone_disabled(name, cfg):
    """Чи процес вимкнено (phone mode)."""
    if not cfg.get("enabled", True): return True
    if cfg.get("_phone_disabled", False): return True
    return False

def _is_disabled(name, cfg):
    """Чи процес вимкнено (phone mode)."""
    if not cfg.get("enabled", True): return True
    if cfg.get("_phone_disabled", False): return True
    return False

def stop(*a):
    global RUN
    RUN = False
    log("supervisor stopping")
signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)

# ─── helpers ────────────────────────────────────────────────
def _expand(s):
    return os.path.expandvars(os.path.expanduser(s))

def log(msg, level="info"):
    PM_LOG.parent.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    line = f"[{ts}] [{level}] {msg}"
    print(line, flush=True)
    try:
        with open(PM_LOG, "a") as f: f.write(line + "\n")
        if PM_LOG.stat().st_size > 2_000_000:
            lines = PM_LOG.read_text().splitlines()
            PM_LOG.write_text("\n".join(lines[-2000:]) + "\n")
    except Exception: pass

def load_cfg():
    return json.loads(CFG.read_text())

def load_state():
    if not STATE.exists(): return {"procs": {}}
    try: return json.loads(STATE.read_text())
    except Exception: return {"procs": {}}

def save_state(s):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as stream:
        json.dump(s, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, STATE)

def log_metric(m):
    METRICS.parent.mkdir(parents=True, exist_ok=True)
    m["ts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with open(METRICS, "a") as f: f.write(json.dumps(m) + "\n")

def _pid_matches(pid, pattern):
    if not pattern:
        return False
    try:
        os.kill(pid, 0)
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
        cmdline = raw.replace(bytes([0]), b" ").decode("utf-8", "replace")
        return pattern in cmdline
    except (OSError, ValueError):
        return False


def is_running(proc):
    """Require PID liveness plus literal /proc command-line identity; no pgrep regex."""
    pid_file = Path(_expand(proc["pid_file"]))
    pattern = proc.get("match_pattern", "")
    if not pattern:
        return False, None
    if pid_file.is_file():
        try:
            pid = int(pid_file.read_text(encoding="utf-8").strip())
            if _pid_matches(pid, pattern):
                return True, pid
        except (OSError, ValueError):
            pass
    # Discover processes without pgrep -f (which can self-match broad patterns).
    try:
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            pid = int(entry.name)
            if pid in {os.getpid(), os.getppid()}:
                continue
            if _pid_matches(pid, pattern):
                return True, pid
    except OSError:
        pass
    return False, None

def start_proc(name, proc):
    blocked = _mutation_block(f"start {name}")
    if blocked:
        log(blocked["error"], "warn")
        return False, blocked["error"]
    _require_primary_root()
    raw_cmd = _expand(proc.get("cmd", ""))
    if not isinstance(raw_cmd, str) or not raw_cmd.strip():
        return False, "empty command"
    try:
        argv = shlex.split(raw_cmd)
    except ValueError as exc:
        return False, f"invalid command syntax: {type(exc).__name__}"
    if not argv or len(argv) > 64 or any(chr(0) in arg or len(arg) > 4096 for arg in argv):
        return False, "invalid argv shape or size"
    if argv[0] not in {"python3", "bash"} or len(argv) < 2 or argv[1].startswith("-"):
        return False, "only python3/bare bash script entrypoints are allowed"
    if argv[0] == "bash" and any(arg in {"-c", "-lc", "--command"} for arg in argv[1:]):
        return False, "shell command-string execution is prohibited"
    script_path = Path(argv[1]).resolve()
    try:
        script_path.relative_to(H)
    except ValueError:
        return False, "script entrypoint outside CYBRA_ROOT"
    if not script_path.is_file():
        return False, "script entrypoint does not exist"
    argv[1] = str(script_path)
    cwd = Path(_expand(proc.get("cwd", str(H)))).resolve()
    try:
        cwd.relative_to(H)
    except ValueError:
        return False, "working directory outside CYBRA_ROOT"
    log_file = Path(_expand(proc["log_file"]))
    pid_file = Path(_expand(proc["pid_file"]))
    log_file.parent.mkdir(parents=True, exist_ok=True)
    pid_file.parent.mkdir(parents=True, exist_ok=True)

    log(f"start {name}: {argv!r}")
    try:
        child_env = os.environ.copy()
        for key in ("PARLAMENT_ALLOW_MUTATIONS", "CYBRA_ALLOW_WORKER_ACTIONS",
                    "CYBRA_ALLOW_JOB_RECOVERY", "CYBRA_ALLOW_ORCHESTRATOR_MUTATIONS",
                    "CYBRA_ALLOW_TESTNET_DEPLOY", "CYBRA_ALLOW_PM_ACTIONS"):
            child_env[key] = "0"
        with open(log_file, "a", encoding="utf-8") as lf:
            lf.write(chr(10) + f"=== START {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} ===" + chr(10))
            lf.flush()
            process = subprocess.Popen(
                argv, cwd=str(cwd), stdout=lf, stderr=lf,
                stdin=subprocess.DEVNULL, shell=False, start_new_session=True,
                env=child_env,
            )
        tmp = pid_file.with_name(pid_file.name + ".tmp")
        tmp.write_text(str(process.pid), encoding="utf-8")
        os.replace(tmp, pid_file)
        time.sleep(1)
        if process.poll() is None and _pid_matches(process.pid, proc.get("match_pattern", "")):
            log(f"{name} started (PID {process.pid})")
            return True, process.pid
        log(f"{name} did not pass process identity check", "warn")
        try:
            os.kill(process.pid, signal.SIGTERM)
        except OSError:
            pass
        try:
            pid_file.unlink(missing_ok=True)
        except OSError:
            pass
        return False, "process start not verified"
    except Exception as exc:
        log(f"{name} start error: {type(exc).__name__}", "error")
        return False, str(exc)[:200]

def stop_proc(name, proc):
    blocked = _mutation_block(f"stop {name}")
    if blocked:
        log(blocked["error"], "warn")
        return False, blocked["error"]
    _require_primary_root()
    running, pid = is_running(proc)
    if not running:
        return True, "not running"
    log(f"stop {name} (PID {pid})")
    try:
        os.kill(pid, signal.SIGTERM)
        for _ in range(10):
            time.sleep(0.5)
            try: os.kill(pid, 0)
            except ProcessLookupError: break
        else:
            os.kill(pid, signal.SIGKILL)
    except Exception as e:
        log(f"{name} stop error: {e}", "warn")
    # cleanup pid
    pid_file = Path(_expand(proc["pid_file"]))
    if pid_file.exists(): pid_file.unlink()
    return True, "stopped"

# ─── supervisor loop ────────────────────────────────────────
def loop():
    blocked = _mutation_block("supervisor loop")
    if blocked:
        log(blocked["error"], "warn")
        return 2
    _require_primary_root()
    log("═══ CYBRA PM supervisor start ═══")
    cfg = load_cfg()
    try:
        interval = int(cfg["supervisor"].get("check_interval_sec", 30))
        max_restarts = int(cfg["supervisor"].get("max_restart_per_hour", 20))
        restart_delay = int(cfg["supervisor"].get("restart_delay_sec", 10))
        if not 5 <= interval <= 3600 or not 1 <= max_restarts <= 100 or not 1 <= restart_delay <= 300:
            raise ValueError("supervisor timing/restart limits out of bounds")
    except (TypeError, ValueError) as exc:
        log(f"invalid supervisor config: {exc}", "error")
        return 2

    state = load_state()
    for name in cfg["processes"]:
        state["procs"].setdefault(name, {"restarts": [], "last_check": None})
    save_state(state)

    while RUN:
        try:
            cfg = load_cfg()  # reload
            for name, proc in cfg["processes"].items():
                if _is_phone_disabled(name, proc): continue
                if name == "supervisor": continue  # себе не чіпаємо

                running, pid = is_running(proc)
                st = state["procs"].setdefault(name, {"restarts": []})
                st["last_check"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

                if not running:
                    # rate limit restart-ів
                    cutoff = time.time() - 3600
                    recent = [t for t in st["restarts"] if t > cutoff]
                    st["restarts"] = recent

                    if proc.get("auto_restart", True) and len(recent) < max_restarts:
                        log(f"{name} не працює — перезапускаю")
                        time.sleep(restart_delay)
                        ok, info = start_proc(name, proc)
                        if ok:
                            st["restarts"].append(time.time())
                            log_metric({"name": name, "action": "restart", "ok": True})
                        else:
                            log_metric({"name": name, "action": "restart", "ok": False, "err": str(info)})
                    elif len(recent) >= max_restarts:
                        log(f"{name}: забагато перезапусків за годину ({len(recent)}) — skip", "warn")
                else:
                    log_metric({"name": name, "action": "check", "ok": True, "pid": pid})

            save_state(state)
        except Exception as e:
            log(f"loop error: {e}", "error")

        # інтервал
        for _ in range(interval):
            if not RUN: break
            time.sleep(1)

    log("═══ CYBRA PM supervisor stop ═══")

# ─── CLI (для pm.sh) ────────────────────────────────────────
def cmd_list():
    cfg = load_cfg(); state = load_state()
    G='\033[32m'; R='\033[31m'; Y='\033[33m'; B='\033[36m'; D='\033[2m'; N='\033[0m'
    print(f"\n{B}name         status   pid      restarts  desc{N}")
    print(f"{D}{'─'*88}{N}")
    for name, proc in cfg["processes"].items():
        running, pid = is_running(proc)
        col = G if running else R
        mark = "● online " if running else "○ offline"
        st = state["procs"].get(name, {})
        restarts = len(st.get("restarts", []))
        desc = proc.get("desc", "")[:44]
        pid_s = str(pid) if pid else "—"
        print(f"{col}{name:12s}{N} {mark}  {pid_s:>8s}  {restarts:>8d}  {D}{desc}{N}")
    print()

def cmd_status(name):
    cfg = load_cfg()
    proc = cfg["processes"].get(name)
    if not proc: print(f"✗ не знайдено: {name}"); return
    running, pid = is_running(proc)
    print(json.dumps({
        "name": name, "running": running, "pid": pid,
        "cmd": proc["cmd"], "log": proc["log_file"],
        "auto_restart": proc.get("auto_restart", True),
    }, indent=2, ensure_ascii=False))

def cmd_start(name):
    blocked = _mutation_block(f"start {name}")
    if blocked:
        print(blocked["error"]); return 2
    cfg = load_cfg()
    proc = cfg["processes"].get(name)
    if not proc: print(f"✗ не знайдено: {name}"); return 1
    running, pid = is_running(proc)
    if running: print(f"● {name} вже працює (PID {pid})"); return 0
    ok, info = start_proc(name, proc)
    print(("✓ " if ok else "✗ ") + f"{name} " + (f"PID {info}" if ok else str(info)))
    return 0 if ok else 1

def cmd_stop(name):
    blocked = _mutation_block(f"stop {name}")
    if blocked:
        print(blocked["error"]); return 2
    cfg = load_cfg()
    proc = cfg["processes"].get(name)
    if not proc: print(f"✗ не знайдено: {name}"); return 1
    ok, msg = stop_proc(name, proc)
    print(("✓ " if ok else "✗ ") + f"{name} {msg}")
    return 0

def cmd_restart(name):
    blocked = _mutation_block(f"restart {name}")
    if blocked:
        print(blocked["error"]); return 2
    stop_rc = cmd_stop(name)
    if stop_rc != 0:
        return stop_rc
    time.sleep(1)
    return cmd_start(name)

def cmd_start_all():
    blocked = _mutation_block("start-all")
    if blocked:
        print(blocked["error"]); return 2
    cfg = load_cfg()
    for name, proc in cfg["processes"].items():
        if name == "supervisor": continue
        running, _ = is_running(proc)
        if not running and proc.get("enabled", True):
            start_proc(name, proc)

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "loop": loop()
    elif cmd == "list": cmd_list()
    elif cmd == "status":
        cmd_status(sys.argv[2]) if len(sys.argv) > 2 else cmd_list()
    elif cmd == "start": sys.exit(cmd_start(sys.argv[2]))
    elif cmd == "stop": sys.exit(cmd_stop(sys.argv[2]))
    elif cmd == "restart": sys.exit(cmd_restart(sys.argv[2]))
    elif cmd == "start-all": sys.exit(cmd_start_all() or 0)
    else:
        print("usage: supervisor.py {loop|list|status|start|stop|restart|start-all} [name]")
        sys.exit(1)
