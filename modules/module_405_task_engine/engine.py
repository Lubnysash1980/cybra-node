#!/usr/bin/env python3
"""Task Engine — двигун задач з sandbox-тестуванням.

Фази:
  1. DETECT    — знайти проблему (від 320/402/121)
  2. CREATE    — створити task з описом
  3. SANDBOX   — скопіювати файл у sandbox
  4. TEST      — перевірити в sandbox (bash -n, python ast, dry-run)
  5. APPLY     — якщо test OK → застосувати (з backup)
  6. VERIFY    — перевірити після
  7. ROLLBACK  — якщо не OK → відкат
  8. LOG       — записати у журнал
"""
import json, os, re, shutil, subprocess, sys, time, uuid
from pathlib import Path

H = Path(os.environ.get("CYBRA_ROOT", Path(__file__).resolve().parents[2])).expanduser().resolve()
M = H / "modules"
D = Path(__file__).resolve().parent
TASKS = D / "data" / "tasks"
SANDBOX = D / "data" / "sandbox"
LOGS = D / "data" / "logs"
STATS = D / "data" / "stats.json"

def _now(): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

def _write_json_atomic(path: Path, payload: dict):
    """Persist JSON by replace so interruption cannot leave half-written state."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    encoded = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    with open(tmp, "w", encoding="utf-8") as stream:
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)

def _run(cmd, timeout=30):
    """Run an argument vector only; never interpret task paths through a shell."""
    if not isinstance(cmd, (list, tuple)) or not cmd or not all(isinstance(x, str) for x in cmd):
        return 1, "command must be a non-empty argument list"
    try:
        r = subprocess.run(list(cmd), shell=False, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr)[:300]
    except Exception as e:
        return 1, str(e)[:200]

def _log_task(tid, msg, level="info"):
    LOGS.mkdir(parents=True, exist_ok=True)
    line = f"[{_now()}] [{level}] [{tid}] {msg}"
    print(line, flush=True)
    log = LOGS / f"{tid}.log"
    with open(log, "a") as f: f.write(line + "\n")

# ═══════════════════════════════════════════════════════════════
# DETECT — знайти проблеми
# ═══════════════════════════════════════════════════════════════
def detect():
    """Повертає проблеми; помилки самих детекторів теж потрапляють у звіт."""
    issues = []

    def detector_error(component, exc):
        issues.append({
            "type": "diagnostic_error",
            "target": component,
            "severity": "critical",
            "detail": f"{type(exc).__name__}: {exc}",
            "source": "task_engine",
        })

    # 1. Menu Doctor — заглушки
    try:
        sys.path.insert(0, str(M/"module_402_menu_doctor"))
        import doctor
        data = doctor.check_all()
        for mid, info in data["items"].items():
            if info["status"] in ("stub", "fail"):
                issues.append({
                    "type": "menu_item",
                    "target": mid,
                    "severity": "warn",
                    "detail": info["reason"],
                    "source": "402",
                })
    except Exception as e: detector_error("menu_doctor", e)

    # 2. Controllers
    try:
        sys.path.insert(0, str(M/"module_320_controllers"))
        import controllers
        for c in controllers.check_all():
            if not c["ok"]:
                issues.append({
                    "type": "controller",
                    "target": c.get("id"),
                    "severity": "critical" if "critical" in str(c) else "warn",
                    "detail": c["msg"],
                    "source": "320",
                })
    except Exception as e: detector_error("controllers", e)

    # 3. Health
    try:
        sys.path.insert(0, str(M/"module_121_parlament"))
        import health
        h = health.health_all()
        for i in h.get("parliament", {}).get("issues", []):
            issues.append({"type":"health_parl","target":"parliament","severity":"warn","detail":i,"source":"121"})
        for i in h.get("system", {}).get("issues", []):
            issues.append({"type":"health_sys","target":"system","severity":"warn","detail":i,"source":"121"})
    except Exception as e: detector_error("parliament_health", e)

    # 4. Structure (missing files)
    try:
        sys.path.insert(0, str(M/"module_395_structure"))
        import structure
        d = structure.verify()
        for m in d.get("missing", [])[:20]:
            issues.append({"type":"missing_file","target":m,"severity":"warn","detail":f"відсутній {m}","source":"395"})
    except Exception as e: detector_error("structure", e)

    return issues

def issue_fingerprint(issue):
    """Stable identity for duplicate suppression across repeated detector cycles."""
    if not isinstance(issue, dict):
        return ""
    identity = {
        "type": str(issue.get("type", "")).strip().lower(),
        "target": str(issue.get("target", "")).strip(),
        "source": str(issue.get("source", "")).strip(),
    }
    if not identity["type"] or not identity["target"]:
        return ""
    raw = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return __import__("hashlib").sha256(raw).hexdigest()


def load_open_task_index(limit=50000):
    """Read task records once per cycle and index non-terminal issues."""
    terminal = {"done", "completed", "applied", "closed", "resolved", "cancelled", "abandoned"}
    index = {}
    files = sorted(TASKS.glob("*.json"))[:max(1, min(int(limit), 100000))]
    for path in files:
        try:
            task = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(task, dict) or str(task.get("status", "")).lower() in terminal:
                continue
            fingerprint = task.get("issue_fingerprint") or issue_fingerprint(task.get("issue"))
            if fingerprint:
                index.setdefault(fingerprint, task)
        except (OSError, ValueError, UnicodeError):
            continue
    return index


def find_open_task(issue, index=None):
    """Return an existing non-terminal task with the same issue identity."""
    fingerprint = issue_fingerprint(issue)
    if not fingerprint:
        return None
    if index is not None:
        return index.get(fingerprint)
    return load_open_task_index().get(fingerprint)


# ═══════════════════════════════════════════════════════════════
# CREATE — створити task
# ═══════════════════════════════════════════════════════════════
def create_task(issue):
    TASKS.mkdir(parents=True, exist_ok=True)
    tid = f"T-{int(time.time())}-{uuid.uuid4().hex[:8]}"
    task = {
        "id": tid, "at": _now(),
        "status": "created",
        "issue": issue,
        "issue_fingerprint": issue_fingerprint(issue),
        "attempts": 0,
        "action": None,
        "sandbox_path": None,
        "test_result": None,
        "apply_result": None,
        "verify_result": None,
    }
    _write_json_atomic(TASKS / f"{tid}.json", task)
    return task

# ═══════════════════════════════════════════════════════════════
# SANDBOX — копія у пісочницю
# ═══════════════════════════════════════════════════════════════
def sandbox_copy(task):
    """Copy a known source into an isolated task folder; never trust task paths."""
    issue = task.get("issue") if isinstance(task.get("issue"), dict) else {}
    issue_type = issue.get("type")
    target = str(issue.get("target", ""))

    controller_sources = {
        "level": M / "module_96_evo7" / "level_controller.py",
        "exoskeleton": M / "module_97_evo_controller" / "exoskeleton.py",
        "binmix": M / "module_102_binmix_daemon" / "binmix.py",
        "node_state": M / "module_114_autonode" / "daemon.py",
        "integrity": M / "module_121_parlament" / "parliament.py",
        "git_sync": M / "module_320_controllers" / "controllers.py",
        "backend": M / "module_320_controllers" / "controllers.py",
        "signatures": M / "module_320_controllers" / "controllers.py",
    }
    diagnostic_sources = {
        "menu_doctor": M / "module_402_menu_doctor" / "doctor.py",
        "controllers": M / "module_320_controllers" / "controllers.py",
        "parliament_health": M / "module_121_parlament" / "health.py",
        "structure": M / "module_395_structure" / "structure.py",
    }

    if issue_type == "menu_item":
        src = M / "module_19_contract_tui_menu" / "bin" / "cybra_menu.sh"
    elif issue_type == "controller":
        src = controller_sources.get(target)
    elif issue_type in {"health_parl", "health_sys"}:
        src = M / "module_121_parlament" / "health.py"
    elif issue_type == "diagnostic_error":
        src = diagnostic_sources.get(target)
    elif issue_type == "missing_file":
        return None, "missing target is evidence only; do not recreate blindly"
    else:
        return None, f"unsupported issue type: {issue_type}"

    if src is None or not src.is_file():
        return None, f"no verified sandbox source for {issue_type}:{target}"
    try:
        src.resolve().relative_to(M.resolve())
    except ValueError:
        return None, "sandbox source escaped modules root"
    dst = SANDBOX / str(task.get("id", "unknown")) / src.name
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return dst, "ok"

# ═══════════════════════════════════════════════════════════════
# TEST — перевірка у sandbox
# ═══════════════════════════════════════════════════════════════
def test_in_sandbox(task, sandbox_file):
    """Тестує у sandbox. Повертає (ok, details)."""
    if not sandbox_file or not sandbox_file.exists():
        return False, "немає sandbox файлу"
    tests = []
    f = sandbox_file

    # 1. Syntax
    if f.suffix == ".sh":
        rc, out = _run(["bash", "-n", str(f)])
        tests.append(("bash_syntax", rc == 0, out[:100]))
    elif f.suffix == ".py":
        rc, out = _run(["python3", "-c", "import ast,sys; ast.parse(open(sys.argv[1], encoding='utf-8').read())", str(f)])
        tests.append(("py_syntax", rc == 0, out[:100]))
    elif f.suffix == ".json":
        try:
            json.loads(f.read_text(encoding="utf-8"))
            tests.append(("json_parse", True, "valid JSON"))
        except (OSError, ValueError, UnicodeError) as exc:
            tests.append(("json_parse", False, type(exc).__name__))

    # Never execute menu scripts during audit; syntax-only checks avoid side effects.

    # 3. Не порожній
    tests.append(("not_empty", f.stat().st_size > 100, f"{f.stat().st_size} B"))

    all_ok = all(t[1] for t in tests)
    return all_ok, tests

# ═══════════════════════════════════════════════════════════════
# APPLY — застосування з backup
# ═══════════════════════════════════════════════════════════════
def apply_task(task, sandbox_file):
    """Disabled by policy: source changes must go through NEURO and Parliament."""
    return False, "automatic Task Engine apply is disabled; use reviewed NEURO patch approval"


# ═══════════════════════════════════════════════════════════════
# VERIFY — перевірка після apply
# ═══════════════════════════════════════════════════════════════
def verify_after_apply():
    """Перевірка що система не зламалась."""
    tests = []
    # TUI syntax
    tui = M / "module_19_contract_tui_menu/bin/cybra_menu.sh"
    rc, _ = _run(["bash", "-n", str(tui)])
    tests.append(("tui_syntax", rc == 0))
    # controllers
    try:
        sys.path.insert(0, str(M/"module_320_controllers"))
        import controllers
        c = controllers.check_all()
        tests.append(("controllers_ok", all(x["ok"] for x in c)))
    except Exception: tests.append(("controllers_ok", False))
    # health
    try:
        sys.path.insert(0, str(M/"module_121_parlament"))
        import health
        h = health.health_all()
        tests.append(("health_100", h.get("overall", 0) >= 100))
    except Exception: tests.append(("health_100", False))
    return all(t[1] for t in tests), tests

def rollback(bak_path, dst):
    if bak_path and Path(bak_path).exists():
        shutil.copy2(bak_path, dst)
        return True
    return False

# ═══════════════════════════════════════════════════════════════
# CYCLE — прогнати все
# ═══════════════════════════════════════════════════════════════
def cycle(limit=5, verbose=True):
    """Безпечний цикл: detect → create → sandbox → test → awaiting_approval."""
    t0 = time.time()
    TASKS.mkdir(parents=True, exist_ok=True)
    SANDBOX.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    if verbose: print(f"\n{'='*60}\n  TASK ENGINE CYCLE\n{'='*60}")

    issues = detect()
    if verbose: print(f"  Issues: {len(issues)}")

    results = {"created": 0, "tested": 0, "applied": 0, "failed": 0, "skipped": 0, "duplicates": 0}
    open_task_index = load_open_task_index()

    for issue in issues[:limit]:
        existing = find_open_task(issue, open_task_index)
        if existing:
            results["duplicates"] += 1
            _log_task(existing.get("id", "unknown"), "duplicate detector issue suppressed")
            continue
        task = create_task(issue)
        tid = task["id"]
        if task.get("issue_fingerprint"):
            open_task_index[task["issue_fingerprint"]] = task
        results["created"] += 1

        _log_task(tid, f"create: {issue['type']}:{issue['target']}")

        # SANDBOX
        sb, msg = sandbox_copy(task)
        task["sandbox_path"] = str(sb) if sb else None
        if not sb:
            task["status"] = "skip_no_sandbox"
            _log_task(tid, f"skip: {msg}", "warn")
            results["skipped"] += 1
            _write_json_atomic(TASKS / f"{tid}.json", task)
            continue

        # TEST
        ok, tests = test_in_sandbox(task, sb)
        task["test_result"] = {"ok": ok, "tests": [(n, r, m) for n, r, m in tests]}
        results["tested"] += 1
        if verbose:
            for name, r, m in tests:
                _log_task(tid, f"  test {name}: {'✓' if r else '✗'} {m[:60]}")

        if not ok:
            task["status"] = "test_failed"
            results["failed"] += 1
            _log_task(tid, "TEST FAILED — не застосовую", "warn")
            _write_json_atomic(TASKS / f"{tid}.json", task)
            continue

        # APPLY is intentionally gated: cycle may create and test tasks, never edit live files.
        task["status"] = "awaiting_approval"
        task["apply_result"] = {
            "ok": False,
            "info": "automatic live apply disabled; create a reviewed NEURO patch and obtain Parliament approval"
        }
        results["skipped"] += 1
        _log_task(tid, "sandbox tests passed; awaiting human/Parliament approval", "warn")
        _write_json_atomic(TASKS / f"{tid}.json", task)

    duration = int((time.time()-t0)*1000)
    stats = {
        "at": _now(), "duration_ms": duration,
        "issues_total": len(issues), "results": results,
    }
    _write_json_atomic(STATS, stats)

    if verbose:
        print(f"\n  Results:")
        for k, v in results.items():
            print(f"    {k:10s} {v}")
        print(f"  Duration: {duration}ms\n")

    return stats

def stats():
    if not STATS.exists(): return {}
    try: return json.loads(STATS.read_text())
    except Exception: return {}

def list_tasks(limit=20):
    files = sorted(TASKS.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    out = []
    for f in files:
        try: out.append(json.loads(f.read_text()))
        except Exception: pass
    return out

if __name__ == "__main__":
    import sys
    G='\033[32m'; Y='\033[33m'; R='\033[31m'; B='\033[36m'; BOLD='\033[1m'; D_='\033[2m'; N='\033[0m'
    cmd = sys.argv[1] if len(sys.argv) > 1 else "cycle"

    if cmd == "detect":
        iss = detect()
        print(f"\n  {B}{BOLD}Detected issues: {len(iss)}{N}\n")
        for i in iss[:20]:
            print(f"  [{i['severity']:8s}] {i['type']:14s} {i['target'][:30]:32s} {i['detail'][:40]}")

    elif cmd == "cycle":
        limit = int(sys.argv[2]) if len(sys.argv) > 2 else 5
        cycle(limit=limit)

    elif cmd == "stats":
        print(json.dumps(stats(), indent=2, ensure_ascii=False))

    elif cmd == "tasks":
        for t in list_tasks():
            col = G if t["status"]=="done" else (Y if "fail" in t["status"] else D_)
            print(f"  {col}{t['status']:20s}{N} {t['id']:24s} {t['issue']['type']:14s} {t['issue']['target'][:30]}")

    elif cmd == "json":
        print(json.dumps(list_tasks(), indent=2, ensure_ascii=False))
