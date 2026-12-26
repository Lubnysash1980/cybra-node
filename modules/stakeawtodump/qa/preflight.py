#!/usr/bin/env python3
"""StakeAutoDump V1: exact-source, no-execution preflight. Standard library only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess

BASE = "f6ddf42f52b4324819d7b0a78c5d94e35b3ad1b2"
PINS = {
  "modules/stakeawtodump/manifest.json": "9f68eaf159f5f96d4ce69c6c306ef129939e950b21dd59e294a831d768ff81c7",
  "modules/stakeawtodump/LICENSE": "013b4dc04312007810b5b0eb40ba76f3ef43e9b0651094bfe6ed30bf4fa912c4",
  "modules/stakeawtodump/bin/install.sh": "5e92cf956c336058b6023ee7f5bb0ce72eba33f3f7e2ebe1652b8e2a27664d37",
  "modules/stakeawtodump/bin/start.sh": "f3aebd7c09624e725a0454eeaee570280fd33be23e9808d4d392e7d736428d07",
  "modules/stakeawtodump/bin/stop.sh": "4e203aa941468235fae8eaba0cadc9292330fba4e2048d15a6e05d16cf3d2407",
  "modules/stakeawtodump/bin/status.sh": "202ecbae78e4fcfbef8c3d38e7e63535736ef7ff513f0aec784050f9d1b10d55",
  "modules/stakeawtodump/bin/dump.sh": "9bcf8e2d210561d288ed9358a1f71fda4097b21eb03df2b1b5b9066175d1057b",
  "modules/stakeawtodump/bin/restore.sh": "2df5ec6e74206eeffeb4ab48d91b5c09abc8a08cddf0f7d14a4744f1023c75a3",
  "bin/cybra_bg_dump.sh": "e9042b6693685e5b5e2f5b6188fbfb454b633a84f5a81ae90fda985b5d66a71f",
  "bin/cybra_bg_dump_ctl.sh": "6380553af48ee58cc2ac54285eb7f6461d392c99e0bda7505042569838a532d9",
  "bin/cybra_autowatch.sh": "9fe2ad24c705f25010571b5765d20bea0dbd6acf0a1bd54a9ae48894a0b579e9",
  "bin/cybra_autowatch_ctl.sh": "3db549739ed07039b06d81fc96aefbf26d3c53179424041b7d7068680577f159",
  "bin/cybra_autogit.sh": "874740e1eab76481808d2c61b2d8cbed6d19c105353bd47e76551f33663a4e51",
  "bin/cybra_dump.sh": "230df6f2c0317c429a8d3d110037d2869694c0974e6d91d715fcb54cb91723ac",
  "bin/cybra_dump_components.sh": "1aa264f8796467e3a9b09dcf61cc3fc3af46d185aa3951c1e6898beff11ff673",
  "bin/wrappers/run_autogit.sh": "ac9f4ba504a5068197fcda504a846a8591a8db6a4ccee304284309e7b5f88f2b",
  "bin/cybra_restore_component.sh": "e7ca8ec65aed99fb1e79d5093ae2617ad99fdd991882415fd45d3a332b1ec0a4",
  "bin/cybra_autorestore.sh": "610314834f54bded82feae24fea6d73a2eee9bf90e2a5ae4d7fc92671f3fb8e7",
  "bin/cybra_git_doctor.sh": "4bcce510689dc778f0d84f86848f2c0163584092786861786b7af9c457b86c4d",
  "bin/cybra_components.json": "5bd992918e917703679f192e39ec61df88239093cd5ddee0420765543f856ec3",
  "barmenu/actions/snapshot.sh": "45990b59a7b552ff36d825de9759b46ed14e74678b3619aaec9ddb62719bb404"
}
REQUIRED = ("bash", "pm2", "jq", "redis-cli", "node", "python3", "git",
            "nohup", "setsid", "pgrep", "ps", "tar", "crontab", "flock",
            "date", "awk", "grep", "find", "xargs", "stat", "du", "sha256sum")
MODES = ("TEST", "MAIN_REVIEW")
# Findings are static review of this exact source. Do not apply fixes or run the original scripts.
SOURCE_BLOCKERS = {
    "INSTALL_FALSE_SUCCESS": "Install logs missing dependencies but still writes DONE/install.json.",
    "START_STOP_DUMP_FALSE_SUCCESS": "Original wrappers continue after nonzero child execution.",
    "UNSCOPED_PM2_PID": "Daemon matching and kill, restart, resurrect target shared PM2 by name/PID.",
    "RAW_PM2_SECRET_RISK": "Global dump stores raw PM2 environment and crontab; secrets may be captured.",
    "UNVERIFIED_RESTORE": "Restore copies PM2 dump and state without an independently pinned digest.",
    "AUTOGIT_BROAD_WRITE": "git add -A, push and reset may affect unrelated/private data.",
    "STATUS_FALSE_GREEN": "Autogit failure does not affect green; status writes Redis and local state.",
    "SCHEDULER_UNVERIFIED": "No reviewed single-owner cron/PM2/nohup schedule gate was established.",
    "SNAPSHOT_MENU_PLACEHOLDER": "Existing snapshot bar-menu action is not implemented.",
}
FIX_PLAN = (
    "Isolate install and runtime state; require all dependencies and successful readback.",
    "Require explicit owner-scoped PID identity and one scheduler, not global daemon matching.",
    "Allowlist dump fields; do not save raw PM2 JSON or crontab. Use an encrypted independent receipt.",
    "Restore only a verified copy in a separate sandbox; retain previous source and state.",
    "Require named reviewed Git paths, no automatic commit/push/reset.",
    "Report failed child exit and independent status; retest corrected candidate.",
)
MAX_SOURCE = 1_000_000

def canonical(body):
    return json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()

def digest(body):
    return hashlib.sha256(canonical(body)).hexdigest()

def check_scheduler(plan):
    """Pure, sanitized proposed topology only; never queries crontab or PM2."""
    keys = {"pm2", "nohup", "cron"}
    if plan is None:
        return "UNVERIFIED"
    if not isinstance(plan, dict) or set(plan) != keys:
        return "INVALID"
    if any(type(n) is not int or n < 0 or n > 1 for n in plan.values()):
        return "INVALID"
    if sum(plan.values()) > 1:
        return "CONFLICT"
    return "NONE" if sum(plan.values()) == 0 else "PLAN_ONLY"

def read_pinned(root, path):
    # Traversal is excluded by fixed path allowlist. Validate each relative component.
    if path not in PINS:
        raise ValueError("UNLISTED_PATH")
    root = Path(root)
    if root.is_symlink() or root != root.resolve(strict=True):
        raise ValueError("UNSAFE_ROOT")
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        parts = path.split("/")
        for component in parts[:-1]:
            nxt = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nxt
        child = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        try:
            st = os.fstat(child)
            if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_SOURCE:
                raise ValueError("UNSAFE_FILE")
            with os.fdopen(child, "rb", closefd=False) as stream:
                data = stream.read(MAX_SOURCE+1)
            if len(data) > MAX_SOURCE:
                raise ValueError("SOURCE_LIMIT")
            return data, bool(st.st_mode & 0o111)
        finally:
            os.close(child)
    finally:
        os.close(fd)

def syntax_check(data):
    """Only parse input bytes; no scripts are sourced or executed."""
    candidates = ("/usr/bin/bash", "/bin/bash", "/data/data/com.termux/files/usr/bin/bash")
    bash = next((p for p in candidates if os.path.isfile(p) and os.access(p, os.X_OK)), None)
    if bash is None:
        return "UNAVAILABLE"
    try:
        result = subprocess.run([bash, "--noprofile", "--norc", "-n"], input=data,
                                env={"PATH":"/usr/bin:/bin", "LC_ALL":"C"},
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        return "PASS" if result.returncode == 0 else "FAIL"
    except (OSError, subprocess.TimeoutExpired):
        return "UNAVAILABLE"

def assess(reader, *, mode, which=shutil.which, plan=None, root_matches_home=False,
           pm2_home_isolated=False, scope="ACTUAL_READ_ONLY", syntax=syntax_check):
    if mode not in MODES or scope not in ("ACTUAL_READ_ONLY", "FIXTURE"):
        raise ValueError("MODE_OR_SCOPE")
    rows = []
    for path, pin in sorted(PINS.items()):
        actual = None
        executable = False
        syntax_result = "NOT_RUN"
        try:
            data, executable = reader(path)
            if not isinstance(data, bytes) or len(data) > MAX_SOURCE or type(executable) is not bool:
                raise ValueError("SOURCE_FORMAT")
            actual = hashlib.sha256(data).hexdigest()
            if actual == pin:
                syntax_result = syntax(data) if path.endswith(".sh") else "NOT_APPLICABLE"
        except (ValueError, OSError):
            executable = False
        source_status = "MATCH" if actual == pin else "MISSING_OR_MISMATCH"
        rows.append({"path":path, "sha256":actual, "source":source_status,
                     "executable":executable if path.endswith(".sh") else None,
                     "bash_syntax":syntax_result})
    source_match = all(row["source"] == "MATCH" for row in rows)
    dependency = {tool: bool(which(tool)) for tool in REQUIRED}
    topology = check_scheduler(plan)
    blockers = list(SOURCE_BLOCKERS) if source_match else ["SOURCE_MISMATCH_REVIEW_REQUIRED"]
    if not all(dependency.values()):
        blockers.append("MISSING_DEPENDENCIES")
    if any(row["path"].endswith(".sh") and (not row["executable"] or row["bash_syntax"] != "PASS") for row in rows):
        blockers.append("SCRIPT_MODE_OR_SYNTAX")
    if not root_matches_home:
        blockers.append("HARDCODED_HOME_CHECKOUT_NOT_MATCHED")
    if not pm2_home_isolated:
        blockers.append("PM2_HOME_NOT_ISOLATED")
    if topology != "PLAN_ONLY":
        blockers.append("SCHEDULER_" + topology)
    # Neither a declared topology nor matching static bytes proves active scheduler state.
    body = {"format":"CYBRA_STAKE_DUMP_PREFLIGHT_V1", "base_sha":BASE,
            "mode":mode, "scope":scope, "status":"BLOCKED",
            "source_match":source_match, "sources":rows,
            "dependencies":dependency, "scheduler_plan":topology,
            "scheduler_runtime_verified":False, "root_matches_home":bool(root_matches_home),
            "pm2_home_isolated":bool(pm2_home_isolated), "blockers":blockers,
            "fix_plan":list(FIX_PLAN), "runtime_dispatch":False, "financial_posting":False,
            "merge_allowed":False, "production_ready":False}
    return {**body, "sha256":digest(body)}

def main():
    parser = argparse.ArgumentParser(description="Read-only pinned StakeAutoDump source review; no daemon start.")
    parser.add_argument("--root", required=True)
    parser.add_argument("--mode", choices=MODES, default="TEST")
    # Explicit proposed scheduler counts only; no hidden claims about running processes.
    parser.add_argument("--scheduler-plan", nargs=3, type=int, metavar=("PM2","NOHUP","CRON"))
    args = parser.parse_args()
    root = Path(args.root).absolute()
    home = Path.home()
    pm2 = os.environ.get("PM2_HOME")
    isolated = bool(pm2 and Path(pm2).is_absolute() and Path(pm2) == root / ".stake-qa-pm2")
    plan = dict(zip(("pm2","nohup","cron"),args.scheduler_plan)) if args.scheduler_plan is not None else None
    receipt = assess(lambda path: read_pinned(root,path),mode=args.mode,plan=plan,
                     root_matches_home=root == home/"CYBRA", pm2_home_isolated=isolated)
    print(json.dumps(receipt, sort_keys=True, ensure_ascii=False))
    return 2  # Known source and production gates remain BLOCKED; no false-green exit.

if __name__ == "__main__":
    raise SystemExit(main())
