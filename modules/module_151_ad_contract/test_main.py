import importlib.util
import tempfile
import unittest
import stat
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("ad_contract", HERE / "main.py")
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class AdContractTests(unittest.TestCase):
    def values(self):
        return {"advertiser": "Advertiser", "campaign": "Campaign A",
                "placement": "homepage", "start_date": "2026-12-01",
                "end_date": "2026-12-10", "budget": "1200.00",
                "currency": "UAH", "deliverables": "3 banner variants",
                "kpi": "impressions", "contact": "contact@example.invalid"}

    def test_builds_non_executable_draft(self):
        draft = mod.build_draft(self.values(), datetime(2026, 11, 29, tzinfo=timezone.utc))
        self.assertEqual(draft["status"], "draft")
        self.assertFalse(draft["execution"]["signed"])
        self.assertFalse(draft["execution"]["payment_requested"])
        self.assertFalse(draft["execution"]["onchain_action"])

    def test_rejects_invalid_date_range(self):
        values = self.values()
        values["end_date"] = "2026-11-30"
        with self.assertRaises(ValueError):
            mod.build_draft(values)


    def test_rejects_path_traversal_draft_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            draft = mod.build_draft(self.values())
            draft["id"] = "../../outside"
            with self.assertRaises(ValueError):
                mod.save_draft(draft, Path(tmp))

    def test_persists_atomically_under_contracts(self):
        with tempfile.TemporaryDirectory() as tmp:
            draft = mod.build_draft(self.values())
            path = mod.save_draft(draft, Path(tmp))
            self.assertTrue(path.is_file())
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
            self.assertFalse(path.with_name(path.name + ".tmp").exists())


if __name__ == "__main__":
    unittest.main()
