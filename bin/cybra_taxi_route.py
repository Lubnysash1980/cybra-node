#!/usr/bin/env python3
"""Road-route adapter. No default provider: configure CYBRA_ROUTING_BASE_URL explicitly."""
import json, math, os, sys
from urllib.parse import urlparse
from urllib.request import Request, urlopen

def validate_point(lat, lon):
    lat, lon = float(lat), float(lon)
    if not math.isfinite(lat) or not math.isfinite(lon) or not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        raise ValueError("invalid latitude/longitude")
    return lat, lon

def get_route(origin_lat, origin_lon, dest_lat, dest_lon, timeout=8):
    olat, olon = validate_point(origin_lat, origin_lon)
    dlat, dlon = validate_point(dest_lat, dest_lon)
    base = os.environ.get("CYBRA_ROUTING_BASE_URL", "").rstrip("/")
    if not base:
        return {"status":"unavailable","reason":"CYBRA_ROUTING_BASE_URL is not configured"}
    parsed = urlparse(base)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise ValueError("routing provider must be an HTTPS URL without embedded credentials")
    url = f"{base}/route/v1/driving/{olon},{olat};{dlon},{dlat}?overview=false&alternatives=false&steps=false"
    req = Request(url, headers={"Accept":"application/json","User-Agent":"CYBRA-Taxi/1.0"})
    with urlopen(req, timeout=timeout) as response:
        if response.status != 200: raise RuntimeError(f"routing provider HTTP {response.status}")
        payload = json.loads(response.read(1_000_000).decode("utf-8"))
    if payload.get("code") != "Ok" or not payload.get("routes"):
        return {"status":"unavailable","reason":"provider returned no route","provider_code":payload.get("code")}
    route = payload["routes"][0]
    distance, duration = route.get("distance"), route.get("duration")
    if not isinstance(distance,(int,float)) or not isinstance(duration,(int,float)) or distance < 0 or duration < 0:
        raise ValueError("provider returned invalid distance/duration")
    return {"status":"ok","provider":parsed.netloc,"distance_m":distance,"duration_s":duration,
            "retrieved_at":__import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()}
if __name__ == "__main__":
    if len(sys.argv) != 5: raise SystemExit("usage: cybra_taxi_route.py ORIGIN_LAT ORIGIN_LON DEST_LAT DEST_LON")
    try: print(json.dumps(get_route(*sys.argv[1:])))
    except Exception as exc:
        print(json.dumps({"status":"error","error":str(exc)}),file=sys.stderr); raise SystemExit(2)
