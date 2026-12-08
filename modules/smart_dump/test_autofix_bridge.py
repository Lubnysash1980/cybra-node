import tempfile
import unittest
from pathlib import Path
from .autofix_bridge import dispatch_failure
from .smart_dump import SmartDump

class BridgeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "test.sqlite"
        self.result = dict(type="test_basic_task", status="failed",
                           double_sha="a"*64, execution={"returncode":1}, time=1)
        self.task = "executor-" + "a"*64

    def test_checkpoint_before_dispatch(self):
        def submit(meta):
            row = SmartDump(self.db).latest(self.task)
            self.assertEqual(meta["checkpoint"], row["sha256"])
            self.assertEqual(row["state"], "detected")
            return dict(status="cli_exit_ok_unverified", completed=False)
        out = dispatch_failure(self.db, self.result, submit)
        self.assertEqual(out["status"], "cli_exit_ok_unverified")
        self.assertIs(out["completed"], False)

    def test_missing_callback(self):
        self.assertEqual(dispatch_failure(self.db, self.result, None)["status"],
                         "blocked_pending_review")

    def test_false_completion(self):
        out = dispatch_failure(self.db, self.result,
                               lambda _: dict(status="cli_exit_ok_unverified", completed=True))
        self.assertEqual(out["status"], "dispatch_failed")
        self.assertIs(out["completed"], False)

    def test_exception(self):
        def submit(_):
            raise RuntimeError("synthetic failure")
        self.assertEqual(dispatch_failure(self.db, self.result, submit)["status"],
                         "dispatch_failed")

    def test_unsupported(self):
        out = dispatch_failure(self.db, dict(self.result, status="success"),
                               lambda _: self.fail("unexpected dispatch"))
        self.assertEqual(out["status"], "unsupported")

    def test_retry_checkpoint_dedup(self):
        a = dispatch_failure(self.db, self.result, None)
        b = dispatch_failure(self.db, self.result, None)
        self.assertEqual(a, b)
        self.assertEqual(len(SmartDump(self.db).history(self.task)), 1)

    def test_invalid_metadata(self):
        with self.assertRaises(ValueError):
            dispatch_failure(self.db, dict(self.result, execution={"returncode":0}), None)

if __name__ == "__main__":
    unittest.main()
