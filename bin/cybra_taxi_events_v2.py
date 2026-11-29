#!/usr/bin/env python3
"""Reliable, opt-in Taxi event worker. Run exactly one instance; requires redis-cli."""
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
RETRY_KEY = os.environ.get("CYBRA_TAXI_RETRY_KEY", "cybra:taxi:event:retries")
REDIS_CLI = os.environ.get("REDIS_CLI", "redis-cli")

# Exact, reviewed paths only. No globbing or numeric-directory guessing.
EVENT_HANDLERS = {
    "ai.matched": ("bin/cybra_taxi_dispatch.py", "dispatch"),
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
    required = {"ai.matched": ("ride_id",)}[etype]
    for key in required:
        value = data.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > 128:
            return False, f"data.{key} must be 1..128 chars"
    if etype == "ai.matched":
        for key in ("rider_lat", "rider_lon"):
            if not isinstance(data.get(key), (int, float)):
                return False, f"data.{key} must be numeric"
    return True, ""

def run_handler(event: dict) -> dict:
    rel, action = EVENT_HANDLERS[event["type"]]
    script = (ROOT / rel).resolve()
    if ROOT not in script.parents or not script.is_file():
        raise RuntimeError(f"allowlisted handler missing: {rel}")
    data = event["data"]
    args = [action, data["ride_id"]]
    if event["type"] == "ai.matched":
        args = [sys.executable, str(script), "dispatch", data["ride_id"],
                str(data["rider_lat"]), str(data["rider_lon"])]
    else:
        args = ["bash", str(script), *args]
    p = subprocess.run(args, cwd=str(ROOT), text=True, capture_output=True, timeout=30)
    return {"status": "ok" if p.returncode == 0 else "fail",
            "returncode": p.returncode, "handler": rel,
            "stdout": p.stdout[-2000:], "stderr": p.stderr[-2000:]}

def persist_result(event: dict, result: dict) -> None:
    record = {"event_id": event["id"], "event_type": event["type"],
              "processed_at": datetime.now(timezone.utc).isoformat(),
              "result": result}
    payload = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    # Persist result, dedupe marker and retry cleanup atomically before queue acknowledgement.
    script = "redis.call('RPUSH', KEYS[1], ARGV[1]); redis.call('SET', KEYS[2], '1', 'EX', ARGV[2]); redis.call('HDEL', KEYS[3], ARGV[3]); return 1"
    redis("EVAL", script, "3", RESULTS, DONE_PREFIX + event["id"], RETRY_KEY, payload, "2592000", event["id"])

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
            # One worker instance only: recover pending work before claiming new work.
            raw = redis("LINDEX", PROCESSING, "0")
            if not raw:
                raw = redis("RPOPLPUSH", QUEUE, PROCESSING)
            if raw:
                try:
                    process_raw(raw)
                except Exception as exc:
                    try:
                        parsed = json.loads(raw)
                        eid = str(parsed.get("id", "")) if isinstance(parsed, dict) else ""
                    except Exception:
                        eid = ""
                    retries = int(redis("HINCRBY", RETRY_KEY, eid or "invalid", "1"))
                    print(f"taxi-worker error (attempt {retries}/{MAX_RETRIES}): {exc}", file=sys.stderr, flush=True)
                    if retries >= MAX_RETRIES:
                        redis("RPUSH", DEAD, json.dumps({"reason":"retry_exhausted","event_id":eid,"raw":raw}, ensure_ascii=False))
                        redis("LREM", PROCESSING, "1", raw)
                        redis("HDEL", RETRY_KEY, eid or "invalid")
                    if args.once: return 2
                    time.sleep(min(30, retries * 2))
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
