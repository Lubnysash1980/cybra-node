import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

MODULE = Path(__file__).resolve().parents[1] / "bin" / "cybra_taxi_events.py"

class TaxiWorkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"CYBRA_HOME": self.tmp.name}, clear=False)
        self.env.start()
        spec = importlib.util.spec_from_file_location("taxi_worker", MODULE)
        self.worker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.worker)
        self.worker.CYBRA = Path(self.tmp.name)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_valid_event_gets_id_and_schema_version(self):
        event = self.worker.validate_event({"type": "ride.created", "data": {"ride_id": "r-1"}})
        self.assertTrue(event["id"])
        self.assertEqual(event["schema_version"], 1)

    def test_rejects_unknown_type(self):
        with self.assertRaises(ValueError):
            self.worker.validate_event({"id": "x", "type": "ride.teleport", "data": {}})

    def test_rejects_non_object_data(self):
        with self.assertRaises(ValueError):
            self.worker.validate_event({"id": "x", "type": "ride.created", "data": []})

    def test_build_args_for_ride(self):
        event = {"type": "ride.created", "data": {"ride_id": "r-2"}}
        self.assertEqual(self.worker.build_args(event), ["created", "r-2"])

    def test_duplicate_module_directories_fail_closed(self):
        modules = Path(self.tmp.name) / "modules"
        for name in ("module_217_dispatch_nearest", "module_217_dispatch_alt"):
            folder = modules / name
            folder.mkdir(parents=True)
            (folder / "main.sh").write_text("exit 0", encoding="utf-8")
        with self.assertRaises(RuntimeError):
            self.worker.resolve_module(217)

    def test_single_module_resolves(self):
        folder = Path(self.tmp.name) / "modules" / "module_217_dispatch_nearest"
        folder.mkdir(parents=True)
        handler = folder / "main.sh"
        handler.write_text("exit 0", encoding="utf-8")
        self.assertEqual(self.worker.resolve_module(217), handler)

if __name__ == "__main__":
    unittest.main()
