import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

MODULE = Path(__file__).with_name("cybra-7levels-pm2.py")
SPEC = importlib.util.spec_from_file_location("cybra_levels", MODULE)
levels = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(levels)


class SevenLevelTests(unittest.TestCase):
    def test_pressure_maps_to_seven_levels(self):
        cases = [
            ((95, 10, 20, 0), 1),
            ((88, 10, 20, 0), 2),
            ((80, 10, 20, 0), 3),
            ((72, 10, 20, 0), 4),
            ((64, 10, 20, 0), 5),
            ((54, 10, 20, 0), 6),
            ((40, 20, 30, 0), 7),
        ]
        for metrics, expected in cases:
            with self.subTest(metrics=metrics):
                self.assertEqual(levels.classify_complexity(*metrics)[0], expected)

    def test_workload_footprint_can_reduce_complexity(self):
        self.assertEqual(levels.classify_complexity(20, 20, 20, 95), (1, 95.0))
        self.assertEqual(levels.classify_complexity(20, 20, 20, 70), (4, 70.0))

    def test_malformed_telemetry_fails_closed(self):
        self.assertEqual(levels.classify_complexity("unknown", 10, 20, 0), (1, 100.0))
        self.assertEqual(levels.classify_complexity(10, 10, 20, float("nan")), (1, 100.0))
        self.assertEqual(levels.classify_complexity(True, 10, 20, 0), (1, 100.0))

    def test_missing_telemetry_fails_closed(self):
        self.assertEqual(levels.classify_complexity(None, None, None), (1, 100.0))

    def test_workload_scan_is_bounded_and_excludes_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            module = root / "modules" / "module_demo"
            module.mkdir(parents=True)
            (module / "a.py").write_bytes(b"1234")
            (module / "b.py").write_bytes(b"56")
            outside = root / "outside.bin"
            outside.write_bytes(b"x" * 1000)
            (module / "linked.bin").symlink_to(outside)
            with patch.multiple(levels, ROOT=root, WORKLOAD_MAX_FILES=100):
                self.assertEqual(levels.read_workload_bytes(), 6)
            with patch.multiple(levels, ROOT=root, WORKLOAD_MAX_FILES=1):
                self.assertIsNone(levels.read_workload_bytes())

    def test_unreadable_workload_directory_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "modules").mkdir()
            def unreadable(_base, followlinks=False, onerror=None):
                if onerror:
                    onerror(PermissionError("denied"))
                return iter(())
            with patch.multiple(levels, ROOT=root), patch.object(levels.os, "walk", side_effect=unreadable):
                self.assertIsNone(levels.read_workload_bytes())

    def test_level_change_requires_two_confirmations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.multiple(
                levels,
                ROOT=root,
                STATE_FILE=root / "state.json",
                LOG=root / "levels.log",
                TASKS_DIR=root / "tasks",
                read_ram_pct=lambda: 20.0,
                read_cpu_pct=lambda: 10.0,
                read_disk_pct=lambda: 15.0,
                read_workload_bytes=lambda: 1024,
                read_available_ram_bytes=lambda: 1024 * 1024,
            ):
                levels.save_state({"level": 1, "pending_level": None, "pending_count": 0})
                first = levels.sample()
                self.assertEqual(first["level"], 1)
                second = levels.sample()
                self.assertEqual(second["level"], 7)
                self.assertEqual(second["level_name"], "MAX")
                self.assertEqual(second["workload_bytes"], 1024)
                self.assertAlmostEqual(second["workload_pct"], 0.09765625)

    def test_critical_transition_creates_review_only_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.multiple(
                levels,
                ROOT=root,
                STATE_FILE=root / "state.json",
                LOG=root / "levels.log",
                TASKS_DIR=root / "tasks",
                read_ram_pct=lambda: 96.0,
                read_cpu_pct=lambda: 30.0,
                read_disk_pct=lambda: 40.0,
            ):
                levels.save_state({"level": 7, "pending_level": None, "pending_count": 0})
                levels.sample()
                state = levels.sample()
                tasks = list((root / "tasks").glob("LEVEL-*.json"))
                self.assertEqual(state["level"], 1)
                self.assertEqual(len(tasks), 1)
                self.assertIn("Review-only", tasks[0].read_text())


if __name__ == "__main__":
    unittest.main()
