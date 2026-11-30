import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]

def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "bin" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

fidic = load("fidic-engine")
levels = load("cybra-7levels-pm2")

class FidicLevelsTests(unittest.TestCase):
    def test_draft_no_overwrite_and_validation_read_only(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            fidic.create_fidic_draft("DEMO", root)
            path = fidic.contract_path("DEMO", root)
            before = path.read_bytes()
            with self.assertRaises(FileExistsError):
                fidic.create_fidic_draft("DEMO", root)
            result = fidic.validate_contract("DEMO", root)
            self.assertEqual(result["structural_validation"], "fail")
            self.assertEqual(path.read_bytes(), before)
            self.assertFalse(result["signed"])

    def test_invalid_paths(self):
        with tempfile.TemporaryDirectory() as d:
            for cid in ("../x", "/tmp/x", "", "a/b"):
                with self.assertRaises(ValueError):
                    fidic.create_fidic_draft(cid, Path(d))

    def test_valid_structure_not_legal_approval(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            data = fidic.create_fidic_draft("DEMO", root)
            data["general_conditions"].update(employer="Example A", contractor="Example B")
            data["boq"] = [{"qty": 1, "rate": 2}]
            path = fidic.contract_path("DEMO", root)
            path.write_text(json.dumps(data))
            result = fidic.validate_contract("DEMO", root)
            self.assertEqual(result["structural_validation"], "pass")
            self.assertFalse(result["legal_validation"])
            self.assertFalse(result["state_changed"])

    def test_levels_diagnostic_no_write(self):
        with patch.multiple(levels, read_ram_pct=lambda: 20, read_cpu_pct=lambda: 20,
                            read_disk_pct=lambda: 20, read_workload_bytes=lambda: 10,
                            read_available_ram_bytes=lambda: 100):
            with patch.object(levels, "save_state") as save, patch.object(levels, "create_pressure_task") as task:
                result = levels.diagnose()
                save.assert_not_called()
                task.assert_not_called()
                self.assertFalse(result["pm2_changed"])
                self.assertIn(result["recommended_level"], range(1, 8))

if __name__ == "__main__":
    unittest.main()
