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


    def test_duplicate_dispatch(self):
        calls = []
        def submit(meta):
            calls.append(meta)
            return dict(status="cli_exit_ok_unverified", completed=False)
        dispatch_failure(self.db, self.result, submit)
        dispatch_failure(self.db, self.result, submit)
        self.assertEqual(len(calls), 1)

    def test_retry_limit(self):
        calls = []
        def submit(meta):
            calls.append(meta)
            raise RuntimeError("fixture")
        for _ in range(5):
            dispatch_failure(self.db, self.result, submit)
        self.assertLessEqual(len(calls), 3)

    def test_reopen_checkpoint(self):
        first = dispatch_failure(self.db, self.result, None)
        second = dispatch_failure(Path(str(self.db)), self.result, None)
        self.assertEqual(first, second)

    def test_checkpoint_digest(self):
        out = dispatch_failure(self.db, self.result, None)
        self.assertRegex(out["checkpoint"], r"^[0-9a-f]{64}$")
        self.assertEqual(out["checkpoint"], SmartDump(self.db).latest(self.task)["sha256"])

    def test_task_mapping(self):
        def submit(meta):
            self.assertEqual(meta["task"], self.task)
            return dict(status="cli_exit_ok_unverified", completed=False)
        self.assertEqual(dispatch_failure(self.db, self.result, submit)["status"],
                         "cli_exit_ok_unverified")

    def test_failure_preserves_detected_state(self):
        out = dispatch_failure(self.db, self.result, lambda _: None)
        self.assertFalse(out["completed"])
        self.assertEqual(SmartDump(self.db).latest(self.task)["state"], "detected")

    def test_mock_cycle_never_claims_verified(self):
        out = dispatch_failure(self.db, self.result,
                               lambda _: dict(status="cli_exit_ok_unverified", completed=False))
        self.assertEqual(out["status"], "cli_exit_ok_unverified")
        self.assertFalse(out["completed"])
        self.assertNotEqual(SmartDump(self.db).latest(self.task)["state"], "verified")

if __name__ == "__main__":
    unittest.main()
