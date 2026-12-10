import tempfile
import unittest
from pathlib import Path
from modules.smart_dump.executor_bridge import capture_failure
from modules.smart_dump.smart_dump import SmartDump

class BridgeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "state.sqlite"
        self.event = dict(type="test_basic_task",status="failed",
                          double_sha="a"*64,time=100.0,
                          execution=dict(returncode=1,stderr="PRIVATE"),
                          topic="PRIVATE")
    def test_checkpoint(self):
        row = capture_failure(self.db,self.event)
        self.assertEqual(row["state"],"detected")
        self.assertEqual(row["attempt"],1)
        self.assertEqual(SmartDump(self.db).latest(row["task"]),row)
        self.assertNotIn("PRIVATE",str(row))
    def test_duplicate(self):
        a = capture_failure(self.db,self.event)
        self.assertEqual(a,capture_failure(self.db,self.event))
        self.assertEqual(len(SmartDump(self.db).history(a["task"])),1)
    def test_retry(self):
        a = capture_failure(self.db,self.event)
        self.event["time"] += 1
        b = capture_failure(self.db,self.event)
        self.assertEqual(b["attempt"],2)
        self.assertEqual(b["previous_sha"],a["sha256"])
    def test_corrupt_checkpoint_blocks_followup_sync(self):
        first = capture_failure(self.db, self.event)
        with SmartDump(self.db).connect() as db:
            db.execute("UPDATE checkpoints SET sha=? WHERE task=?",
                       ("0" * 64, first["task"]))
        self.event["time"] += 1
        with self.assertRaisesRegex(ValueError, "checkpoint integrity failure"):
            capture_failure(self.db, self.event)
        with SmartDump(self.db).connect() as db:
            count = db.execute("SELECT COUNT(*) FROM checkpoints").fetchone()[0]
        self.assertEqual(count, 1)

    def test_rollback_checkpoint_preserved_on_executor_retry(self):
        first = capture_failure(self.db, self.event)
        dump = SmartDump(self.db)
        rollback = dump.record(first["task"], "rollback-1", "rolled_back", 1)
        self.event["time"] += 1
        retried = capture_failure(self.db, self.event)
        self.assertEqual(retried["attempt"], 2)
        self.assertEqual(retried["previous_sha"], rollback["sha256"])
        self.assertEqual([x["state"] for x in dump.history(first["task"])],
                         ["detected", "rolled_back", "detected"])

    def test_excluded(self):
        self.event["type"] = "finance_token_profit_audit_task"
        self.assertIsNone(capture_failure(self.db,self.event))
        self.assertFalse(self.db.exists())
    def test_success(self):
        self.event["status"] = "executed"
        self.assertIsNone(capture_failure(self.db,self.event))
    def test_invalid(self):
        self.event["execution"]["returncode"] = 0
        with self.assertRaises(ValueError):
            capture_failure(self.db,self.event)
if __name__ == "__main__":
    unittest.main()
