import json
import tempfile
import unittest
from pathlib import Path
from qa.hub_actions_status import BASE, PATCH, digest, status


class HubActionsStatusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name)
        self.hub, self.ledger = "a" * 40, "b" * 40
        (self.state / "autostake").mkdir()
        (self.state / "board-target").write_text(f"/hub\n{self.hub}\n")
        (self.state / "ledger-target").write_text(f"/ledger\n{self.ledger}\n")

    def fixture(self, patch=False):
        payload = {n: b"fixture\n" for n in BASE | (PATCH if patch else set())}
        payload["targets.json"] = json.dumps({"hub": ["/hub", self.hub], "ledger": ["/ledger", self.ledger], "source_only": True, "production_ready": False}).encode()
        payload["actions.manifest"] = f"commit={self.hub}\nledger_commit={self.ledger}\nexit_code=0\nhub_exit=0\nledger_exit=0\nboard_exit=0\nledger_status=OFFLINE_PASS\nboard_status=LOCAL_GATE_PASS\nproduction_ready=false\nboard_published=false\ngolden_smart_dump=NOT_PROMOTED\n".encode()
        sums = "".join(digest(payload[n]) + "  " + n + "\n" for n in sorted(payload)).encode()
        p = self.state / "autostake" / ("stake." + digest(sums))
        p.mkdir()
        for n, v in payload.items():
            (p / n).write_bytes(v)
        (p / "SHA256SUMS").write_bytes(sums)
        return p

    def test_missing(self):
        self.assertEqual(status(self.state, self.ledger)["status"], "NOT_AVAILABLE")

    def test_verified(self):
        self.fixture(True)
        result = status(self.state, self.ledger)
        self.assertEqual(result["status"], "CHECKPOINT_PASS")
        self.assertTrue(result["patch_sources_present"])
        self.assertFalse(result["production_ready"])

    def test_legacy(self):
        self.fixture()
        result = status(self.state, self.ledger)
        self.assertEqual(result["status"], "CHECKPOINT_PASS")
        self.assertFalse(result["patch_sources_present"])

    def test_corruption(self):
        (self.fixture() / "sync.sh").write_text("tampered")
        self.assertEqual(status(self.state, self.ledger)["status"], "INVALID_EVIDENCE")

    def test_stale(self):
        self.fixture()
        (self.state / "board-target").write_text("/hub\n" + "c" * 40 + "\n")
        self.assertEqual(status(self.state, self.ledger)["status"], "STALE_CHECKPOINT")

    def test_wrong_ledger(self):
        self.fixture()
        self.assertEqual(status(self.state, "c" * 40)["status"], "LEDGER_SHA_MISMATCH")

    def test_pending(self):
        self.fixture()
        (self.state / "hub-activation.pending").touch()
        self.assertEqual(status(self.state, self.ledger)["status"], "ACTIVATION_PENDING")

    def test_symlink(self):
        p = self.fixture()
        (p / "sync.sh").unlink()
        (p / "sync.sh").symlink_to(p / "watchdog.sh")
        self.assertEqual(status(self.state, self.ledger)["status"], "INVALID_EVIDENCE")
