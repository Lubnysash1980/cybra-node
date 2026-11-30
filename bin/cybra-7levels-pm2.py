#!/usr/bin/env python3
"""CYBRA adaptive server complexity: 7 levels, conservative resource-aware scaling."""
from __future__ import annotations

import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(os.environ.get("CYBRA_ROOT", Path(__file__).resolve().parents[1])).expanduser().resolve()
STATE_FILE = ROOT / "state" / "7levels_state.json"
LOG = ROOT / "logs" / "7levels_pm2.log"
TASKS_DIR = ROOT / "parliament_core" / "tasks"
SAMPLE_SECONDS = float(os.environ.get("CYBRA_LEVEL_SAMPLE_SECONDS", "60"))
CPU_SAMPLE_SECONDS = 0.15
CONFIRM_SAMPLES = 2
WORKLOAD_MAX_FILES = 50000
WORKLOAD_SKIP = {'.git', 'node_modules', '.venv', '__pycache__', '.pytest_cache', 'vendor'}

LEVELS = {
    1: {"name": "SAFE_MINIMAL", "description": "тільки критичні та read-only задачі"},
    2: {"name": "LOW", "description": "діагностика й легкі задачі"},
    3: {"name": "GUARDED", "description": "невеликі перевірки та планування"},
    4: {"name": "NORMAL", "description": "звичайні задачі та тести"},
    5: {"name": "ADVANCED", "description": "паралельні перевірки з лімітами"},
    6: {"name": "HIGH", "description": "важкі задачі в ізольованому середовищі"},
    7: {"name": "MAX", "description": "максимальна складність у межах ресурсних лімітів"},
}

# Higher pressure means less available headroom, therefore a lower complexity level.
def classify_complexity(ram_pct: float | None, cpu_pct: float | None,
                        disk_pct: float | None, workload_pct: float | None = None) -> tuple[int, float]:
    values = (ram_pct, cpu_pct, disk_pct, workload_pct)
    if any(isinstance(value, bool) for value in values):
        return 1, 100.0
    try:
        numbers = [float(value) for value in values]
    except (TypeError, ValueError, OverflowError):
        return 1, 100.0
    if any(not 0 <= value <= 100 for value in numbers):
        return 1, 100.0  # fail closed: unknown telemetry never enables heavy work
    pressure = max(numbers)
    if pressure >= 92: level = 1
    elif pressure >= 85: level = 2
    elif pressure >= 78: level = 3
    elif pressure >= 70: level = 4
    elif pressure >= 62: level = 5
    elif pressure >= 52: level = 6
    else: level = 7
    return level, round(pressure, 1)


def read_ram_pct() -> float | None:
    try:
        values = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, raw = line.split(":", 1)
            if key in {"MemTotal", "MemAvailable"}:
                values[key] = int(raw.strip().split()[0])
        total, available = values["MemTotal"], values["MemAvailable"]
        if total <= 0 or not 0 <= available <= total:
            return None
        return round((total - available) / total * 100, 1)
    except (OSError, ValueError, KeyError, IndexError):
        return None


def _cpu_counters() -> tuple[int, int] | None:
    try:
        fields = Path("/proc/stat").read_text().splitlines()[0].split()
        if fields[0] != "cpu" or len(fields) < 5:
            return None
        values = [int(x) for x in fields[1:]]
        idle = values[3] + (values[4] if len(values) > 4 else 0)
        return sum(values), idle
    except (OSError, ValueError, IndexError):
        return None


def read_cpu_pct() -> float | None:
    first = _cpu_counters()
    if first is None:
        return None
    time.sleep(CPU_SAMPLE_SECONDS)
    second = _cpu_counters()
    if second is None:
        return None
    total_delta, idle_delta = second[0] - first[0], second[1] - first[1]
    if total_delta <= 0 or idle_delta < 0:
        return None
    return round(max(0.0, min(100.0, (1 - idle_delta / total_delta) * 100)), 1)


def read_available_ram_bytes() -> int | None:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def read_workload_bytes() -> int | None:
    """Bounded source/data footprint scan; None means incomplete and forces L1."""
    roots = ("modules", "bin", "config", "src", "test", "catalog", "readiness", "logs", "state", "backups")
    total = 0
    inspected = 0
    complete = True

    def onerror(_exc):
        nonlocal complete
        complete = False

    try:
        for name in roots:
            base = ROOT / name
            if not base.exists():
                continue
            if base.is_file() and not base.is_symlink():
                total += base.stat().st_size
                inspected += 1
            elif base.is_dir() and not base.is_symlink():
                for current, dirs, files in os.walk(base, followlinks=False, onerror=onerror):
                    dirs[:] = [d for d in dirs if d not in WORKLOAD_SKIP
                               and not (Path(current) / d).is_symlink()]
                    for filename in files:
                        path = Path(current) / filename
                        if path.is_symlink():
                            continue
                        stat = path.stat(follow_symlinks=False)
                        if not path.is_file():
                            continue
                        total += stat.st_size
                        inspected += 1
                        if inspected >= WORKLOAD_MAX_FILES:
                            return None
        return total if complete else None
    except OSError:
        return None


def read_disk_pct() -> float | None:
    try:
        usage = shutil.disk_usage(ROOT)
        if usage.total <= 0:
            return None
        return round(usage.used / usage.total * 100, 1)
    except OSError:
        return None


def log(message: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(f"[{stamp}] {message}\n")


def load_state() -> dict:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(data: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, STATE_FILE)


def create_pressure_task(level: int, telemetry: dict) -> None:
    TASKS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = int(time.time())
    task = {
        "id": f"LEVEL-{level}-{stamp}",
        "level": level,
        "action": "REVIEW_RESOURCE_PRESSURE",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "telemetry": telemetry,
        "status": "proposed",
        "note": "Review-only task. No automatic process restart or destructive action."
    }
    path = TASKS_DIR / f"{task['id']}.json"
    path.write_text(json.dumps(task, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log(f"created review task {path.name}")


def sample() -> dict:
    ram, cpu, disk = read_ram_pct(), read_cpu_pct(), read_disk_pct()
    workload_bytes = read_workload_bytes()
    available_ram_bytes = read_available_ram_bytes()
    workload_pct = (min(100.0, workload_bytes / available_ram_bytes * 100.0)
                    if workload_bytes is not None and available_ram_bytes and available_ram_bytes > 0 else None)
    desired, pressure = classify_complexity(ram, cpu, disk, workload_pct)
    previous = load_state()
    current = previous.get("level")
    if not isinstance(current, int) or current not in LEVELS:
        current = desired
    pending = previous.get("pending_level")
    count = previous.get("pending_count", 0)
    if desired == current:
        pending, count = None, 0
    elif desired == pending:
        count = int(count) + 1
    else:
        pending, count = desired, 1
    level = desired if count >= CONFIRM_SAMPLES else current

    telemetry = {"ram_pct": ram, "cpu_pct": cpu, "disk_pct": disk, "pressure_pct": pressure,
                 "workload_bytes": workload_bytes, "available_ram_bytes": available_ram_bytes,
                 "workload_pct": workload_pct}
    data = {
        **telemetry,
        "level": level,
        "level_name": LEVELS[level]["name"],
        "level_description": LEVELS[level]["description"],
        "desired_level": desired,
        "pending_level": pending,
        "pending_count": count,
        "telemetry_complete": all(v is not None for v in (ram, cpu, disk, workload_bytes,
                                                           available_ram_bytes, workload_pct)),
        "updated": datetime.now(timezone.utc).isoformat(),
    }
    if level != current:
        log(f"complexity L{current} -> L{level}; pressure={pressure}% telemetry={telemetry}")
        if level <= 2:
            create_pressure_task(level, telemetry)
    save_state(data)
    return data


def diagnose() -> dict:
    """Measure current resources without changing state, tasks or PM2."""
    ram, cpu, disk = read_ram_pct(), read_cpu_pct(), read_disk_pct()
    workload, available = read_workload_bytes(), read_available_ram_bytes()
    ratio = min(100.0, workload / available * 100.0) if workload is not None and available and available > 0 else None
    desired, pressure = classify_complexity(ram, cpu, disk, ratio)
    return {"mode": "read_only", "recommended_level": desired,
            "level_name": LEVELS[desired]["name"], "pressure_pct": pressure,
            "ram_pct": ram, "cpu_pct": cpu, "disk_pct": disk, "workload_pct": ratio,
            "state_changed": False, "pm2_changed": False}


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--diagnose", action="store_true")
    args = parser.parse_args()
    if args.diagnose:
        print(json.dumps(diagnose(), ensure_ascii=False, indent=2))
        return
    log("7-level adaptive complexity monitor started")
    while True:
        try:
            state = sample()
            log(f"L{state['level']} {state['level_name']} pressure={state['pressure_pct']}%")
        except Exception as exc:
            log(f"ERROR: {type(exc).__name__}: {exc}")
        time.sleep(max(5.0, SAMPLE_SECONDS))


if __name__ == "__main__":
    main()
