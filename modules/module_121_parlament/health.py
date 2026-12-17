#!/usr/bin/env python3
"""Health score — здоров'я парламенту і системи."""
import json, os, sys, subprocess, time
from pathlib import Path

H = Path(os.environ.get("CYBRA_ROOT", Path(__file__).resolve().parents[2])).expanduser().resolve()
M = H / "modules"
D = Path(__file__).resolve().parent
sys.path.insert(0, str(D))

def _run(cmd, timeout=15):
    try:
        r = subprocess.run(cmd, shell=False, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout + r.stderr
    except Exception: return 1, ""

def health_parliament():
    """Здоров'я парламенту — 0-100."""
    score = 100
    issues = []
    try:
        import parliament as P
        # hash chain
        r = P.verify_chain()
        broken = sum(x["broken"] for x in r.values())
        if broken > 0:
            score -= min(broken * 10, 40)
            issues.append(f"hash-chain: {broken} порушень")
        # члени
        active = [m for m in P.members()["members"] if m.get("active")]
        if len(active) == 0:
            score -= 30; issues.append("немає активних членів")
        # proposals
        props = P.proposals()
        open_props = [p for p in props if p.get("status") == "open"]
        if open_props:
            score -= min(len(open_props) * 5, 20)
            issues.append(f"{len(open_props)} open пропозицій")
        # контролери через gate
        try:
            import controller_gate
            ok, _ = controller_gate.check()
            if not ok:
                score -= 25; issues.append("контролери не 100%")
        except Exception as e:
            score -= 25
            issues.append(f"controller gate error: {e}")
    except Exception as e:
        score = 0; issues.append(f"parliament error: {e}")
    return max(0, score), issues


def _pm_is_disabled(proc_name):
    """Чи process у phone mode (disabled)."""
    try:
        cfg = H / "config/pm_processes.json"
        if not cfg.exists(): return False
        procs = json.loads(cfg.read_text()).get("processes", {})
        p = procs.get(proc_name, {})
        return (not p.get("enabled", True)) or p.get("_phone_disabled", False)
    except Exception:
        return False

def health_system():
    """Здоров'я системи — 0-100."""
    score = 100
    issues = []
    # контролери
    try:
        sys.path.insert(0, str(M/"module_320_controllers"))
        import controllers
        ctrls = controllers.check_all()
        bad = [c for c in ctrls if not c["ok"]]
        if bad:
            score -= min(len(bad) * 15, 60)
            for b in bad:
                issues.append(f"{b['name']}: {b['msg'][:50]}")
    except Exception as e:
        score -= 20; issues.append(f"controllers: {e}")
    # completion
    try:
        sys.path.insert(0, str(D))
        import completion
        s = completion.completion_score()
        comp = s.get("overall", 0)
        if comp < 100:
            score -= int((100 - comp) / 2)
            issues.append(f"completion: {comp}%")
    except Exception as e:
        score -= 10
        issues.append(f"completion check error: {e}")
    # процеси
    for name, pat in [("autonode","autonode/daemon.py"),
                     ("watchdog","parlament/watchdog"),
                     ("supervisor","module_300_pm/supervisor.py"),
                     ("dashboard","module_128_dashboard/server.py")]:
        if _pm_is_disabled(name):
            continue
        rc, _ = _run(["pgrep", "-f", pat])
        if rc != 0:
            score -= 5; issues.append(f"{name} offline")
    # диска
    import shutil
    try:
        _, _, free = shutil.disk_usage(str(H))
        if free < 200 * 1024 * 1024:
            score -= 15; issues.append("мало місця")
    except Exception: pass
    return max(0, score), issues

def health_all():
    p_score, p_issues = health_parliament()
    s_score, s_issues = health_system()
    overall = int((p_score + s_score) / 2)
    return {
        "parliament": {"score": p_score, "issues": p_issues},
        "system": {"score": s_score, "issues": s_issues},
        "overall": overall,
        "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

# ─── AUTO-HEAL ───
def heal():
    """Fail-closed repair entrypoint.

    Earlier versions restarted services, committed arbitrary worktree files,
    closed governance proposals and marked contract levels complete without
    evidence. Until every repair has an allowlisted plan, evidence and approval,
    this command only reports findings and performs no mutation.
    """
    findings = []
    p_score, p_issues = health_parliament()
    s_score, s_issues = health_system()
    findings.extend(("parliament", item) for item in p_issues)
    findings.extend(("system", item) for item in s_issues)
    if not findings:
        return [("safe", "no repair required; health checks report no issues")]
    return [
        ("blocked", f"{area}: {issue} — no automatic mutation performed")
        for area, issue in findings
    ]

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "check":
        h = health_all()
        G='\033[32m'; Y='\033[33m'; R='\033[31m'; B='\033[36m'; BOLD='\033[1m'; N='\033[0m'
        # колір для overall
        def col_for(s):
            return G if s >= 90 else (Y if s >= 60 else R)
        print(f"\n  {B}{BOLD}═══ HEALTH ═══{N}\n")
        print(f"  {B}Парламент:{N}  {col_for(h['parliament']['score'])}{h['parliament']['score']}%{N}")
        for i in h['parliament']['issues']:
            print(f"    {R}·{N} {i}")
        print(f"  {B}Система:{N}    {col_for(h['system']['score'])}{h['system']['score']}%{N}")
        for i in h['system']['issues']:
            print(f"    {R}·{N} {i}")
        print(f"\n  {B}Загалом:{N}    {col_for(h['overall'])}{h['overall']}%{N}\n")
        sys.exit(0 if h['overall'] >= 100 else 1)
    elif cmd == "heal":
        actions = heal()
        G='\033[32m'; N='\033[0m'
        print(f"\n  {G}Лікування:{N}")
        for name, msg in actions:
            mark = "✓" if name == "safe" else "🔒"
            print(f"    {mark} {name}: {msg}")
        print()
    elif cmd == "json":
        print(json.dumps(health_all(), indent=2, ensure_ascii=False))
