#!/usr/bin/env python3
"""CYBRA Controllers — централізована перевірка контролерів системи:
  - LevelController  (7 рівнів EVO)
  - Exoskeleton      (зовнішня оболонка)
  - BinaryMixer      (бінарне змішування)
  - NodeStateController (стан вузлів)
  - IntegrityController (цілісність)
"""
import json, os, subprocess, time, sys
from pathlib import Path

H = Path(os.environ.get("CYBRA_ROOT", Path(__file__).resolve().parents[2])).expanduser().resolve()
M = H / "modules"
D = Path(__file__).resolve().parent
LOG = D / "data" / "log.jsonl"

def _run(cmd, timeout=10):
    try:
        r = subprocess.run(cmd, shell=False, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except Exception: return 1, ""

def _log(entry):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
    except Exception: pass
    entry["ts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with open(LOG, "a") as f: f.write(json.dumps(entry, ensure_ascii=False) + "\n")

# ─── КОНТРОЛЕРИ ───

def c_level():
    """EVO7: require the actual Python controller and its passing unit suite."""
    module = M / "module_96_evo7"
    source, tests = module / "level_controller.py", module / "test_level_controller.py"
    if not source.is_file() or not tests.is_file():
        return False, "EVO7 controller source/tests missing"
    rc, out = _run(["python3", "-m", "unittest", "discover", "-s", str(module), "-p", "test_*.py"], timeout=30)
    if rc != 0:
        return False, f"EVO7 tests failed: {out[:120]}"
    return True, "EVO7 controller unit tests passed"


def c_exoskeleton():
    """Verify protected-file hashes; mere presence is not a healthy lock."""
    module = M / "module_97_evo_controller"
    state_file = module / "data" / "shell.json"
    if not state_file.is_file():
        return False, "Exoskeleton lock state missing"
    try:
        data = json.loads(state_file.read_text(encoding="utf-8"))
        protected = data.get("protected", {})
        if not isinstance(protected, dict) or not protected:
            return False, "Exoskeleton has no protected-file baseline"
        mismatches = []
        for rel, info in protected.items():
            if not isinstance(rel, str) or not isinstance(info, dict):
                mismatches.append("invalid_entry")
                continue
            target = (H / rel).resolve()
            if H not in target.parents or not target.is_file():
                mismatches.append(rel)
                continue
            digest = __import__("hashlib").sha256(target.read_bytes()).hexdigest()
            if digest != info.get("hash"):
                mismatches.append(rel)
        if mismatches:
            return False, f"protected-file mismatch: {len(mismatches)}"
        return True, f"{len(protected)} protected-file hashes match"
    except Exception as exc:
        return False, f"Exoskeleton state invalid: {type(exc).__name__}"


def c_binary_mixer():
    """Require the exact BinaryMixer implementation and syntax checks."""
    module = M / "module_102_binmix_daemon"
    source, entry = module / "binmix.py", module / "main.sh"
    if not source.is_file() or not entry.is_file():
        return False, "BinaryMixer source or entrypoint missing"
    rc, out = _run(["python3", "-c", "import ast,sys; ast.parse(open(sys.argv[1], encoding='utf-8').read())", str(source)])
    if rc != 0:
        return False, f"BinaryMixer Python syntax failed: {out[:100]}"
    rc, out = _run(["bash", "-n", str(entry)])
    if rc != 0:
        return False, f"BinaryMixer shell syntax failed: {out[:100]}"
    return True, "BinaryMixer source and entrypoint syntax passed"

def c_node_state():
    """NodeState — autonode.json."""
    f = H / "run" / "autonode.json"
    if not f.exists(): return False, "autonode.json відсутній"
    try:
        d = json.loads(f.read_text())
        nets = d.get("networks", {})
        online = sum(1 for v in nets.values() if v.get("state") == "ok")
        total = len(nets)
        if online == total and total > 0:
            return True, f"{online}/{total} мереж online"
        return False, f"тільки {online}/{total} online"
    except Exception as e:
        return False, f"parse: {e}"

def c_integrity():
    """Hash-chain парламенту + metrics_git."""
    try:
        sys.path.insert(0, str(M/"module_121_parlament"))
        import parliament as P
        r = P.verify_chain()
        broken = sum(x["broken"] for x in r.values())
        if broken > 0: return False, f"{broken} порушень hash-chain"
        return True, "hash-chain цілісний"
    except Exception as e:
        return False, f"parliament: {e}"

def c_git_sync():
    """Git синхронізація."""
    gm = H / "git_module"
    if not (gm/".git").exists(): return False, "git_module відсутній"
    rc, out = _run(["git", "-C", str(gm), "status", "--porcelain"])
    if rc != 0: return False, f"git status error: {out[:120]}"
    n = len([line for line in out.splitlines() if line.strip()])
    if n > 0: return False, f"{n} незакомічено"
    return True, "git чистий"

def c_backend():
    """Backend = enabled процеси у PM online."""
    import json, subprocess
    cfg = H / "config/pm_processes.json"
    if not cfg.exists():
        return True, "немає конфігу"
    try:
        procs = json.loads(cfg.read_text()).get("processes", {})
    except Exception as e:
        return False, f"cfg read: {e}"

    # тільки enabled
    enabled = [n for n, p in procs.items() if p.get("enabled", True) and not p.get("_phone_disabled")]
    if not enabled:
        return True, "немає enabled процесів"

    # PID-file plus /proc command-line verification avoids pgrep self-matches.
    online = 0
    offline = []
    for name in enabled:
        proc = procs[name]
        pid_file = proc.get("pid_file")
        pat = proc.get("match_pattern") or name
        if not isinstance(pid_file, str) or not isinstance(pat, str) or not pat.strip():
            offline.append(name)
            continue
        pid_path = Path(os.path.expandvars(os.path.expanduser(pid_file)))
        try:
            pid = int(pid_path.read_text(encoding="utf-8").strip())
            os.kill(pid, 0)
            cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().replace(bytes([0]), b" ").decode("utf-8", "replace")
            if pat not in cmdline:
                offline.append(name)
                continue
            online += 1
        except (OSError, ValueError):
            offline.append(name)

    if not offline:
        return True, f"{online}/{len(enabled)} online"
    return False, f"{online}/{len(enabled)} online, offline: {','.join(offline[:3])}"

def c_signatures():
    """Check signature artifact presence only; cryptographic validity is not verified.
    Draft/awaiting — не рахуються як порушення."""
    E = H / "modules/module_19_contract_tui_menu/evidence"
    if not E.exists(): return True, "немає evidence"
    contracts = list(E.glob("C-INV-*.json"))
    if not contracts: return True, "немає контрактів"
    # статуси, при яких підпис ОБОВ'ЯЗКОВИЙ
    SIGNED_REQUIRED = {"signed","active","funded","delivered"}
    # статуси, при яких підпис ще НЕ обов'язковий (bootstrap)
    NO_SIG_YET = {"draft","awaiting_payment","invoice_received","pending","awaiting_order_confirm"}
    unsigned_buyer = []
    unsigned_seller = []
    invalid_records = []
    complete = 0
    pending = 0
    for c in contracts:
        try:
            d = json.loads(c.read_text(encoding="utf-8"))
            if not isinstance(d, dict):
                raise ValueError("record must be an object")
        except Exception:
            invalid_records.append(c.name)
            continue
        cid = d.get("cid") or c.stem
        status = d.get("status", "draft")
        if status in NO_SIG_YET:
            pending += 1
            continue
        if status not in SIGNED_REQUIRED:
            invalid_records.append(f"{cid}:unknown_status")
            continue
        buyer_sig = E / f"{cid}_buyer.sig"
        seller_sig = E / f"{cid}_seller.sig"
        if not buyer_sig.is_file():
            unsigned_buyer.append(cid)
        if d.get("needs_seller_sig") and not seller_sig.is_file():
            unsigned_seller.append(cid)
        if buyer_sig.is_file() and (not d.get("needs_seller_sig") or seller_sig.is_file()):
            complete += 1
    if invalid_records:
        return False, f"invalid contract records/statuses: {len(invalid_records)}"
    total = len(contracts)
    if unsigned_buyer:
        return False, f"buyer не підписав: {len(unsigned_buyer)}/{total}"
    if unsigned_seller:
        return False, f"seller не підписав: {len(unsigned_seller)}/{total}"
    if pending == total:
        return True, f"всі {total} у draft/awaiting (підпис пізніше)"
    return True, f"signature artifacts present ({complete}/{total}); cryptographic validity not checked (draft: {pending})"

CONTROLLERS = [
    ("level",      "LevelController (EVO7)",  c_level),
    ("exoskeleton", "Exoskeleton",             c_exoskeleton),
    ("binmix",     "BinaryMixer",              c_binary_mixer),
    ("node_state", "NodeStateController",      c_node_state),
    ("integrity",  "IntegrityController",      c_integrity),
    ("git_sync",   "GitSyncController",        c_git_sync),
    ("backend",    "BackendController",        c_backend),
    ("signatures", "SignatureController",      c_signatures),
]

def check_all():
    out = []
    for cid, name, fn in CONTROLLERS:
        try:
            ok, msg = fn()
        except Exception as e:
            ok, msg = False, str(e)[:100]
        out.append({"id": cid, "name": name, "ok": ok, "msg": msg})
        _log({"controller": cid, "ok": ok, "msg": msg})
    return out

def auto_fix():
    """Report-only: repairs are routed through NEURO + Parliament approval."""
    fixes = []
    for c in check_all():
        if not c["ok"]:
            fixes.append((c["id"], False,
                          f"blocked: {c['msg']} — create a reviewed repair task; no mutation performed"))
    return fixes

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "check":
        G='\033[32m'; R='\033[31m'; B='\033[36m'; N='\033[0m'
        for c in check_all():
            col = G if c["ok"] else R
            mark = "✓" if c["ok"] else "✗"
            print(f"  {col}{mark}{N} {c['name']:28s} {c['msg']}")
    elif cmd == "fix":
        for cid, ok, msg in auto_fix():
            col = "\033[32m" if ok else "\033[31m"
            print(f"  {col}·{chr(27)}[0m {cid:14s} {msg}")
    elif cmd == "json":
        print(json.dumps(check_all(), indent=2, ensure_ascii=False))
