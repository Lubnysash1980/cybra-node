#!/usr/bin/env python3
"""Taxi dispatch primitives: nearest fresh driver + atomic reservation in Redis."""
import argparse, json, math, os, subprocess, sys
from datetime import datetime, timezone, timedelta

ROOT = os.path.realpath(os.environ.get("CYBRA_HOME") or os.path.join(os.path.expanduser("~"), "CYBRA"))
DRIVERS = os.environ.get("CYBRA_TAXI_DRIVERS_KEY", "cybra:taxi:drivers:locations")
ASSIGNMENTS = os.environ.get("CYBRA_TAXI_ASSIGNMENTS_KEY", "cybra:taxi:ride:assignments")

def haversine_km(lat1, lon1, lat2, lon2):
    vals = (lat1, lon1, lat2, lon2)
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in vals):
        raise ValueError("coordinates must be finite numbers")
    if not (-90 <= lat1 <= 90 and -90 <= lat2 <= 90 and -180 <= lon1 <= 180 and -180 <= lon2 <= 180):
        raise ValueError("coordinates out of range")
    radius = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2-lat1), math.radians(lon2-lon1)
    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return radius * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))

def choose_driver(records, lat, lon, radius_km=10.0, max_age_seconds=180):
    now = datetime.now(timezone.utc)
    candidates = []
    for driver_id, raw in records:
        try:
            d = json.loads(raw)
            if d.get("available") is not True: continue
            updated = datetime.fromisoformat(str(d["updated_at"]).replace("Z", "+00:00"))
            if updated.tzinfo is None: continue
            age = (now - updated.astimezone(timezone.utc)).total_seconds()
            if age < -30 or age > max_age_seconds: continue
            distance = haversine_km(lat, lon, float(d["lat"]), float(d["lon"]))
            if distance <= radius_km:
                candidates.append((distance, str(driver_id), raw))
        except (ValueError, TypeError, KeyError, json.JSONDecodeError):
            continue
    candidates.sort(key=lambda x: (x[0], x[1]))
    return candidates[0] if candidates else None

def redis(*args):
    p = subprocess.run([os.environ.get("REDIS_CLI", "redis-cli"), "--raw", *map(str,args)],
                       text=True, capture_output=True, timeout=8)
    if p.returncode: raise RuntimeError(p.stderr.strip() or "redis-cli failed")
    return p.stdout.rstrip("\n")

RESERVE_LUA = r"""
local current = redis.call('HGET', KEYS[1], ARGV[1])
if not current or current ~= ARGV[2] then return 'STALE_CANDIDATE' end
if redis.call('HEXISTS', KEYS[2], ARGV[3]) == 1 then
  local prior = cjson.decode(redis.call('HGET', KEYS[2], ARGV[3]))
  if prior.driver_id == ARGV[1] then return 'ALREADY_ASSIGNED' end
  return 'RIDE_ALREADY_ASSIGNED'
end
local ok, driver = pcall(cjson.decode, current)
if not ok or driver.available ~= true then return 'DRIVER_UNAVAILABLE' end
driver.available = false
redis.call('HSET', KEYS[1], ARGV[1], cjson.encode(driver))
redis.call('HSET', KEYS[2], ARGV[3], cjson.encode({
  ride_id=ARGV[3], driver_id=ARGV[1], distance_km=tonumber(ARGV[4]),
  assigned_at=ARGV[5], status='assigned'
}))
return 'ASSIGNED'
"""

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("dispatch")
    p.add_argument("ride_id"); p.add_argument("lat", type=float); p.add_argument("lon", type=float)
    p.add_argument("--radius-km", type=float, default=10.0)
    p.add_argument("--max-age-seconds", type=int, default=180)
    p.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.cmd == "dispatch":
        if not args.ride_id.strip() or len(args.ride_id) > 128: raise SystemExit("invalid ride_id")
        if args.radius_km <= 0 or args.radius_km > 100: raise SystemExit("radius must be >0 and <=100 km")
        # Validate rider coordinates before querying Redis.
        haversine_km(args.lat,args.lon,args.lat,args.lon)
        raw = redis("HGETALL", DRIVERS)
        parts = raw.splitlines()
        if len(parts) % 2: raise SystemExit("invalid Redis HGETALL response")
        records = list(zip(parts[::2],parts[1::2]))
        chosen = choose_driver(records,args.lat,args.lon,args.radius_km,args.max_age_seconds)
        if not chosen:
            print(json.dumps({"status":"no_driver","reason":"no fresh available driver in radius"}))
            return 3
        distance, driver_id, snapshot = chosen
        result = {"status":"candidate","driver_id":driver_id,"straight_line_distance_km":round(distance,3)}
        if args.dry_run:
            print(json.dumps(result)); return 0
        now = datetime.now(timezone.utc).isoformat()
        status = redis("EVAL",RESERVE_LUA,"2",DRIVERS,ASSIGNMENTS,driver_id,snapshot,args.ride_id,f"{distance:.6f}",now)
        if status not in ("ASSIGNED", "ALREADY_ASSIGNED"):
            print(json.dumps({"status":"conflict","reason":status})); return 4
        print(json.dumps({"status":"assigned" if status == "ASSIGNED" else "already_assigned","ride_id":args.ride_id,"driver_id":driver_id,
                          "straight_line_distance_km":round(distance,3),"assigned_at":now}))
        return 0
if __name__ == "__main__":
    try: raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({"status":"error","error":str(exc)}),file=sys.stderr)
        raise SystemExit(2)
