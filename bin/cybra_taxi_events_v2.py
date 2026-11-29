#!/usr/bin/env python3
"""Reliable, opt-in Taxi event worker. Requires redis-cli and an isolated Redis DB for testing."""
from __future__ import annotations
import argparse, json, os, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("CYBRA_HOME") or (Path.home() / "CYBRA")).resolve()
QUEUE = os.environ.get("CYBRA_TAXI_QUEUE", "cybra:taxi:events")
PROCESSING = os.environ.get("CYBRA_TAXI_PROCESSING", QUEUE + ":processing")
RESULTS = os.environ.get("CYBRA_TAXI_RESULTS", QUEUE + ":processed")
DEAD = os.environ.get("CYBRA_TAXI_DEAD", QUEUE + ":dead")
DONE_PREFIX = os.environ.get("CYBRA_TAXI_DONE_PREFIX", "cybra:taxi:event:done:")
MAX_RETRIES = int(os.environ.get("CYBRA_TAXI_MAX_RETRIES", "5"))
REDIS_CLI = os.environ.get("REDIS_CLI", "redis-cli")

# Exact, reviewed paths only. No globbing or numeric-directory guessing.
EVENT_HANDLERS = {
    "ride.created": ("modules/module_200_book_ride/main.sh", "create"),
    "ride.cancelled": ("modules/module_201_cancel_ride/main.sh", "cancel"),
    "ride.accepted": ("modules/module_212_accept_ride/main.sh", "accept"),
    "ride.completed": ("modules/module_213_complete_ride/main.sh", "complete"),
    "ai.matched": ("modules/module_217_dispatch_nearest/main.sh", "dispatch"),
}

def redis(*args: str, timeout: int = 5) -> str:
    p = subprocess.run([REDIS_CLI, "--raw", *map(str, args)], text=True,
                       capture_output=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError(f"redis-cli failed ({p.returncode}): {p.stderr.strip()}")
    return p.stdout.rstrip("\n")

def valid_event(obj: Any) -> tuple[bool, str]:
    if not isinstance(obj, dict): return False, "event must be a JSON object"
    if obj.get("schema_version") != 1: return False, "schema_version must be 1"
    eid, etype, source, data = obj.get("id"), obj.get("type"), obj.get("source"), obj.get("data")
    if not isinstance(eid, str) or not eid.strip() or len(eid) > 128: return False, "id must be 1..128 chars"
    if not isinstance(etype, str) or etype not in EVENT_HANDLERS: return False, "unsupported event type"
    if not isinstance(source, str) or not source.strip() or len(source) > 128: return False, "source must be 1..128 chars"
    if not isinstance(data, dict): return False, "data must be an object"
    if not isinstance(obj.get("occurred_at"), str) or not obj["occurred_at"].strip(): return False, "occurred_at is required"
    required = {
        "ride.created": ("ride_id",),
        "ride.cancelled": ("ride_id",),
        "ride.accepted": ("ride_id",),
        "ride.completed": ("ride_id",),
        "ai.matched": ("ride_id",),
    }[etype]
    for key in required:
        value = data.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > 128:
            return False, f"data.{key} must be 1..128 chars"
    return True, ""

def run_handler(event: dict) -> dict:
    rel, action = EVENT_HANDLERS[event["type"]]
    script = (ROOT / rel).resolve()
    if ROOT not in script.parents or not script.is_file():
        raise RuntimeError(f"allowlisted handler missing: {rel}")
    data = event["data"]
    args = [action, data["ride_id"]]
    p = subprocess.run(["bash", str(script), *args], cwd=str(ROOT),
                       text=True, capture_output=True, timeout=30)
    return {"status": "ok" if p.returncode == 0 else "fail",
            "returncode": p.returncode, "handler": rel,
            "stdout": p.stdout[-2000:], "stderr": p.stderr[-2000:]}

def persist_result(event: dict, result: dict) -> None:
    record = {"event_id": event["id"], "event_type": event["type"],
              "processed_at": datetime.now(timezone.utc).isoformat(),
              "result": result}
    payload = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    # Persist audit/result before acknowledging the processing-list item.
    redis("RPUSH", RESULTS, payload)
    redis("SET", DONE_PREFIX + event["id"], "1", "EX", "2592000")

def process_raw(raw: str) -> bool:
    try:
        event = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        redis("RPUSH", DEAD, json.dumps({"reason": "invalid_json", "error": str(exc), "raw": raw}))
        redis("LREM", PROCESSING, "1", raw)
        return False
    ok, reason = valid_event(event)
    if not ok:
        redis("RPUSH", DEAD, json.dumps({"reason": reason, "raw": raw}, ensure_ascii=False))
        redis("LREM", PROCESSING, "1", raw)
        return False
    if redis("EXISTS", DONE_PREFIX + event["id"]) == "1":
        redis("LREM", PROCESSING, "1", raw)
        return True
    result = run_handler(event)
    if result["status"] != "ok":
        raise RuntimeError(json.dumps(result, ensure_ascii=False))
    persist_result(event, result)
    redis("LREM", PROCESSING, "1", raw)
    return True

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="claim at most one queue item")
    ap.add_argument("--idle-sleep", type=float, default=2.0)
    args = ap.parse_args()
    while True:
        try:
            raw = redis("RPOPLPUSH", QUEUE, PROCESSING)
            if raw:
                try:
                    process_raw(raw)
                except Exception as exc:
                    # Keep the item in processing for recovery; never silently drop it.
                    print(f"taxi-worker error: {exc}", file=sys.stderr, flush=True)
                    if args.once: return 2
            elif args.once:
                return 0
            else:
                time.sleep(max(0.2, args.idle_sleep))
        except Exception as exc:
            print(f"taxi-worker redis error: {exc}", file=sys.stderr, flush=True)
            if args.once: return 2
            time.sleep(3)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
