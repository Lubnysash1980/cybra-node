"""Synthetic board mapping round-trip; no network or real financial data."""
import unittest
import tempfile
from pathlib import Path
from qa.ledger_coverage import MAPPING, COMPONENTS
from modules.cybra_ledger.journal import Ledger
from modules.smart_dump.smart_dump import SmartDump
from modules.smart_dump.golden_fixture_dump import create_fixture_dump, restore_fixture_dump, sha256

class BoardLedgerRoundtrip(unittest.TestCase):
    def test_all_mapping_ids_roundtrip(self):
        rows = [{"id": f"ledger.{COMPONENTS[group][0]}.{i:02d}",
                 "scenario": scenario}
                for group, scenarios in MAPPING.items()
                for i, scenario in enumerate(scenarios, 1)]
        self.assertEqual(len(rows), 50)
        self.assertEqual(len({r["id"] for r in rows}), 50)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = Ledger(root / "board.jsonl")
            db = SmartDump(root / "checkpoints.sqlite")
            for row in rows:
                ledger.append("board_mapping_fixture", row)
            original = ledger.verify()
            dump = root / "golden"
            create_fixture_dump(ledger.path, db.path, dump)
            dest = root / "restored"
            restore_fixture_dump(dump, dest, sha256(dump / "manifest.json"))
            restored = Ledger(dest / "ledger.jsonl").verify()
            self.assertEqual(restored, original)
            self.assertEqual([r["data"] for r in restored], rows)
            self.assertEqual([r["id"] for r in restored], list(range(1, 51)))

if __name__ == "__main__":
    unittest.main()
