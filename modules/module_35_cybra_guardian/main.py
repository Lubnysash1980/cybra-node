"""Review-only synthetic telemetry; separate from the existing AI Guardian 120."""
import json
import math

def evaluate(telemetry):
    if not isinstance(telemetry, dict) or set(telemetry) != {"cpu","ram","disk"}:
        return {"status":"unknown","recommendations":["Review missing telemetry"],"control":False}
    if any(type(v) not in (int,float) or not math.isfinite(v) or not 0 <= v <= 100 for v in telemetry.values()):
        return {"status":"unknown","recommendations":["Review invalid telemetry"],"control":False}
    alerts = [f"Review {k} pressure" for k,v in telemetry.items() if v >= 85]
    return {"status":"review" if alerts else "normal","recommendations":alerts,"control":False}

def main():
    print(json.dumps(evaluate({"cpu":20,"ram":40,"disk":30})))

if __name__ == "__main__":
    main()
