import importlib.util
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("cybra_level_controller", HERE / "level_controller.py")
controller = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(controller)


class EvoLevelGateTests(unittest.TestCase):
    def test_level_two_requires_fresh_complete_telemetry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(controller, "H", root):
                self.assertFalse(controller._telemetry_ok())
                state = root / "state" / "7levels_state.json"
                state.parent.mkdir(parents=True)
                data = {
                    "updated": datetime.now(timezone.utc).isoformat(),
                    "telemetry_complete": True,
                    "ram_pct": 50, "cpu_pct": 30, "disk_pct": 40, "pressure_pct": 50,
                    "level": 5
                }
                state.write_text(json.dumps(data), encoding="utf-8")
                self.assertTrue(controller._telemetry_ok())
                data["telemetry_complete"] = False
                state.write_text(json.dumps(data), encoding="utf-8")
                self.assertFalse(controller._telemetry_ok())

    def test_level_three_requires_recent_successful_task_engine_cycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stats = root / "modules" / "module_405_task_engine" / "data" / "stats.json"
            stats.parent.mkdir(parents=True)
            with patch.object(controller, "H", root):
                self.assertFalse(controller._task_engine_ready())
                data = {
                    "at": datetime.now(timezone.utc).isoformat(),
                    "results": {"created": 3, "tested": 2, "skipped": 1, "failed": 0}
                }
                stats.write_text(json.dumps(data), encoding="utf-8")
                self.assertTrue(controller._task_engine_ready())
                data["results"]["failed"] = 1
                stats.write_text(json.dumps(data), encoding="utf-8")
                self.assertFalse(controller._task_engine_ready())

    def test_level_one_does_not_advance_without_telemetry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / "data" / "state.json"
            state.parent.mkdir(parents=True)
            with patch.object(controller, "H", root), patch.object(controller, "STATE", state):
                controller.save({"level": 1, "history": [], "unlocked": [1]})
                ok, message = controller.try_advance()
                self.assertFalse(ok)
                self.assertEqual(controller.current_level(), 1)
                self.assertEqual(message, "conditions not met")


if __name__ == "__main__":
    unittest.main()
