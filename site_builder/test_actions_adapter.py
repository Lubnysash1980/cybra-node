import unittest
from site_builder.actions_adapter import from_actions

SHA = "a" * 40
def runs():
    return [{"name": name, "head_sha": SHA, "event": "push",
             "status": "completed", "conclusion": "success"}
            for name in ("Node.js CI", "CYBRA Site Builder", "CYBRA Release Status")]

class ActionsAdapterTests(unittest.TestCase):
    def test_green_checks_do_not_claim_publication(self):
        result = from_actions(runs(), SHA, integrity="passed", sync="passed")
        self.assertTrue(result["release_allowed"])
        self.assertFalse(result["published"])
    def test_missing_check_blocks(self):
        self.assertFalse(from_actions(runs()[:-1], SHA, integrity="passed", sync="passed")["release_allowed"])
    def test_stale_sha_blocks(self):
        self.assertFalse(from_actions(runs(), "b"*40, integrity="passed", sync="passed")["release_allowed"])
    def test_pending_blocks(self):
        data = runs()
        data[0]["status"] = "in_progress"
        self.assertFalse(from_actions(data, SHA, integrity="passed", sync="passed")["release_allowed"])
    def test_duplicate_blocks(self):
        data = runs()
        data.append(dict(data[0]))
        self.assertFalse(from_actions(data, SHA, integrity="passed")["release_allowed"])
    def test_sync_requires_separate_evidence(self):
        self.assertFalse(from_actions(runs(), SHA, integrity="passed")["release_allowed"])
    def test_integrity_unavailable_blocks(self):
        self.assertFalse(from_actions(runs(), SHA)["release_allowed"])

if __name__ == "__main__":
    unittest.main()
