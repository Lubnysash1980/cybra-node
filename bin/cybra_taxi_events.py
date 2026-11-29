#!/usr/bin/env python3
"""CYBRA taxi event worker.

Delivery semantics: at-least-once with a Redis processing list, recovery on restart,
bounded retries and a dead-letter list. Handlers must be idempotent for side effects.
"""
import json
import os
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

CYBRA = Path(os.environ.get("CYBRA_HOME") or (Path.home() / "CYBRA")).expanduser()
QUEUE = os.environ.get("CYBRA_TAXI_QUEUE", "cybra:taxi:events")
PROCESSING = QUEUE + ":processing"
RESULTS = QUEUE + ":processed"
DEAD = QUEUE + ":dead"
INVALID = QUEUE + ":invalid"
MAX_ATTEMPTS = max(1, int(os.environ.get("CYBRA_TAXI_MAX_ATTEMPTS", "5")))
BLOCK_SECONDS = max(1, int(os.environ.get("CYBRA_TAXI_BLOCK_SECONDS", "2")))
LOG = CYBRA / "logs" / "taxi_events.log"
EVENTS_LOG = CYBRA / "state" / "taxi" / "events.jsonl"

EVENT_MAP = {
    "ride.created": 200, "ride.accepted": 212, "ride.completed": 213,
    "ride.cancelled": 201, "payment.charged": 220, "payment.instant": 246,
    "payment.commission": 247, "payment.contract": 248,
    "wallet.connected": 249, "wallet.removed": 249,
    "price.offered": 252, "price.countered": 252, "price.accepted": 252,
    "price.per_km": 253, "ai.matched": 254, "map.marker_added": 240,
    "map.zone_added": 241, "media.recorded": 244, "media.photo": 244,
    "rating.added": 256, "eco.sync": 258, "theme.changed": 259,
}

def now():
    return datetime.now(timezone.utc).isoformat()

def log(message):
    line = f"[{now()}] {message}"
    print(line, flush=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")

def redis(*args, check=True):
    proc = subprocess.run(
        ["redis-cli", "--raw", *map(str, args)],
        capture_output=True, text=True, timeout=8
    )
    output = proc.stdout.rstrip("\n")
    if proc.returncode != 0 or proc.stderr.strip() or output.startswith("ERR "):
        raise RuntimeError(proc.stderr.strip() or output or f"redis-cli exit {proc.returncode}")
    return output

def claim():
    # LMOVE is atomic. RPOPLPUSH is the compatible fallback for older Redis.
    try:
        return redis("LMOVE", QUEUE, PROCESSING, "RIGHT", "LEFT", check=False) or None
    except Exception:
        return redis("RPOPLPUSH", QUEUE, PROCESSING, check=False) or None

def ack(raw):
    redis("LREM", PROCESSING, 1, raw)

def recover_processing():
    # Move unacknowledged work back to the head of the input queue on restart.
    while True:
        try:
            raw = redis("LMOVE", PROCESSING, QUEUE, "LEFT", "LEFT")
        except RuntimeError:
            # Redis < 6.2 compatibility; RPOPLPUSH is atomic but reverses recovery order.
            raw = redis("RPOPLPUSH", PROCESSING, QUEUE)
        if not raw:
            break
    log("recovered unacknowledged taxi events")

def resolve_module(number):
    modules = CYBRA / "modules"
    matches = sorted(
        p / "main.sh" for p in modules.glob(f"module_{number:03d}_*")
        if (p / "main.sh").is_file()
    )
    if len(matches) != 1:
        raise RuntimeError(f"module {number}: expected exactly one main.sh, found {len(matches)}")
    return matches[0]

def validate_event(event):
    if not isinstance(event, dict):
        raise ValueError("event must be a JSON object")
    etype = event.get("type")
    if not isinstance(etype, str) or etype not in EVENT_MAP:
        raise ValueError("unsupported or missing event type")
    data = event.get("data", {})
    if not isinstance(data, dict):
        raise ValueError("data must be an object")
    eid = event.get("id")
    if eid is None:
        # Preserve compatibility with legacy producers while assigning an explicit ID.
        eid = str(uuid.uuid4())
        event["id"] = eid
    if not isinstance(eid, (str, int)) or not str(eid).strip() or len(str(eid)) > 160:
        raise ValueError("id must be a non-empty string or integer (max 160 chars)")
    event["data"] = data
    event.setdefault("schema_version", 1)
    return event

def build_args(event):
    etype, data = event["type"], event["data"]
    if etype.startswith("ride."):
        action = etype.split(".", 1)[1]
        return [str(data["ride_id"])] if data.get("ride_id") else [action]
    if etype.startswith("payment."):
        action = etype.split(".", 1)[1]
        if action == "commission": return ["commission", str(data.get("amount", 0))]
        if action == "instant": return ["instant", str(data.get("from", "")), str(data.get("to", "")), str(data.get("amount", 0))]
        if action == "contract": return ["contract", str(data.get("amount", 0)), str(data.get("driver", "")), str(data.get("rider", ""))]
        return [action]
    if etype == "wallet.connected": return ["connect", str(data.get("address", "")), str(data.get("role", "rider"))]
    if etype == "wallet.removed": return ["remove", str(data.get("address", ""))]
    if etype in ("price.offered", "price.countered", "price.accepted"):
        action = {"price.offered":"offer", "price.countered":"counter", "price.accepted":"accept"}[etype]
        return [action, str(data.get("ride_id", "")), str(data.get("amount", data.get("who", "")))]
    if etype == "price.per_km": return ["per_km", str(data.get("who", "client")), str(data.get("price", 0))]
    if etype == "ai.matched": return ["match", str(data.get("rider_id", ""))]
    if etype == "map.marker_added": return ["add", str(data.get("id", "")), str(data.get("lat", "")), str(data.get("lon", "")), str(data.get("note", ""))]
    if etype == "map.zone_added": return ["zones", str(data.get("id", "")), str(data.get("lat", "")), str(data.get("lon", "")), str(data.get("radius", 200)), str(data.get("reason", "residential"))]
    if etype == "media.recorded": return ["record", str(data.get("duration", 10))]
    if etype == "media.photo": return ["photo"]
    if etype == "rating.added": return ["add", str(data.get("who", "")), str(data.get("score", 5)), str(data.get("comment", ""))]
    if etype == "eco.sync": return ["sync"]
    if etype == "theme.changed": return ["set", str(data.get("name", "bright"))]
    raise ValueError("no argument mapping")

def dispatch_event(event):
    number = EVENT_MAP[event["type"]]
    main = resolve_module(number)
    args = build_args(event)
    proc = subprocess.run(
        ["bash", str(main), *args], cwd=str(CYBRA),
        capture_output=True, text=True, timeout=30
    )
    return {"status": "ok" if proc.returncode == 0 else "fail",
            "rc": proc.returncode, "module": number,
            "stdout": proc.stdout[-2000:], "stderr": proc.stderr[-2000:]}

def persist(event, result):
    record = {"event": event, "result": result, "recorded_at": now()}
    EVENTS_LOG.parent.mkdir(parents=True, exist_ok=True)
    with EVENTS_LOG.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    redis("RPUSH", RESULTS, json.dumps(result, ensure_ascii=False))
    redis("HINCRBY", "cybra:taxi:events:stats", "total", 1)
    redis("HINCRBY", "cybra:taxi:events:stats", "status_" + result["status"], 1)

def process_raw(raw):
    try:
        event = validate_event(json.loads(raw))
    except Exception as exc:
        redis("RPUSH", INVALID, json.dumps({"raw": raw, "error": str(exc), "at": now()}, ensure_ascii=False))
        ack(raw)
        log(f"quarantined invalid event: {exc}")
        return

    eid = str(event["id"])
    done_key = "cybra:taxi:events:done:" + eid
    if redis("EXISTS", done_key) == "1":
        ack(raw)
        log(f"duplicate already completed event skipped: {eid}")
        return

    attempts_key = "cybra:taxi:events:attempts:" + eid
    attempts = int(redis("INCR", attempts_key))
    redis("EXPIRE", attempts_key, 604800)
    try:
        result = dispatch_event(event)
        result.update({"event_id": eid, "event_type": event["type"], "ts": now(), "attempt": attempts})
        if result["status"] != "ok":
            raise RuntimeError(result.get("stderr") or f"handler returned {result.get('rc')}")
        persist(event, result)
        # Completion marker is written only after durable result persistence.
        redis("SET", done_key, "1", "EX", 2592000)
        ack(raw)
        log(f"processed event {eid} ({event['type']})")
    except Exception as exc:
        failure = {"event_id": eid, "event_type": event["type"], "status": "fail",
                   "attempt": attempts, "error": str(exc)[:1000], "ts": now()}
        if attempts >= MAX_ATTEMPTS:
            redis("RPUSH", DEAD, json.dumps({"event": event, "failure": failure}, ensure_ascii=False))
            ack(raw)
            log(f"dead-lettered event {eid}: {exc}")
        else:
            # Keep item in processing for crash recovery; retry after a short delay.
            log(f"event {eid} failed attempt {attempts}/{MAX_ATTEMPTS}: {exc}")
            time.sleep(min(2 ** attempts, 30))
            redis("LPUSH", QUEUE, json.dumps(event, ensure_ascii=False))
            ack(raw)

def main():
    LOG.parent.mkdir(parents=True, exist_ok=True)
    recover_processing()
    log(f"taxi worker started; CYBRA={CYBRA}; events={len(EVENT_MAP)}")
    while True:
        try:
            raw = claim()
            if raw:
                process_raw(raw)
            else:
                time.sleep(BLOCK_SECONDS)
        except KeyboardInterrupt:
            log("shutdown requested")
            break
        except Exception as exc:
            log(f"worker loop error: {exc}")
            time.sleep(3)

if __name__ == "__main__":
    main()
