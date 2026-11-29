import importlib.util, json, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod

worker = load("taxi_worker", "bin/cybra_taxi_events_v2.py")
dispatch = load("taxi_dispatch", "bin/cybra_taxi_dispatch.py")
route = load("taxi_route", "bin/cybra_taxi_route.py")

class WorkerValidationTests(unittest.TestCase):
    def event(self):
        return {"schema_version":1,"id":"evt-1","type":"ai.matched","source":"test",
                "occurred_at":"2026-11-30T12:00:00Z","data":{"ride_id":"ride-1","rider_lat":50.45,"rider_lon":30.52}}
    def test_valid_event(self): self.assertEqual(worker.valid_event(self.event()), (True, ""))
    def test_reject_array(self): self.assertFalse(worker.valid_event([])[0])
    def test_reject_unknown_type(self):
        e=self.event(); e["type"]="wallet.transfer"; self.assertFalse(worker.valid_event(e)[0])
    def test_reject_missing_ride_id(self):
        e=self.event(); e["data"]={"rider_lat":50.45,"rider_lon":30.52}; self.assertFalse(worker.valid_event(e)[0])
    def test_reject_bad_version(self):
        e=self.event(); e["schema_version"]=2; self.assertFalse(worker.valid_event(e)[0])
    def test_reject_missing_coordinates(self):
        e=self.event(); e["data"].pop("rider_lat"); self.assertFalse(worker.valid_event(e)[0])

class DispatchTests(unittest.TestCase):
    def test_zero_distance(self): self.assertAlmostEqual(dispatch.haversine_km(50,30,50,30),0,places=6)
    def test_distance_positive(self): self.assertGreater(dispatch.haversine_km(50,30,50.01,30.01),0)
    def test_reject_bad_coordinates(self):
        with self.assertRaises(ValueError): dispatch.haversine_km(91,30,50,30)
    def test_nearest_fresh_available(self):
        from datetime import datetime, timezone
        now=datetime.now(timezone.utc).isoformat()
        rows=[("b",json.dumps({"lat":50.01,"lon":30.01,"available":True,"updated_at":now})),
              ("a",json.dumps({"lat":50.001,"lon":30.001,"available":True,"updated_at":now}))]
        result=dispatch.choose_driver(rows,50,30,5,180)
        self.assertEqual(result[1],"a")
    def test_stale_driver_ignored(self):
        rows=[("a",json.dumps({"lat":50,"lon":30,"available":True,"updated_at":"2020-01-01T00:00:00+00:00"}))]
        self.assertIsNone(dispatch.choose_driver(rows,50,30,5,180))

class RouteTests(unittest.TestCase):
    def test_invalid_coordinate(self):
        with self.assertRaises(ValueError): route.validate_point(100,0)
    def test_missing_provider_is_explicit(self):
        import os
        old=os.environ.pop("CYBRA_ROUTING_BASE_URL",None)
        try: self.assertEqual(route.get_route(50,30,50.1,30.1)["status"],"unavailable")
        finally:
            if old is not None: os.environ["CYBRA_ROUTING_BASE_URL"]=old

if __name__ == "__main__": unittest.main()
