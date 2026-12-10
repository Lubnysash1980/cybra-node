import io
import json
import unittest
from site_builder.actions_collector import fetch_runs

SHA = "a" * 40
class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self
    def __exit__(self, *args):
        self.close()

class CollectorTests(unittest.TestCase):
    def test_read_only_snapshot(self):
        def opener(req, timeout):
            self.assertEqual(req.get_method(), "GET")
            self.assertIn("head_sha=" + SHA, req.full_url)
            self.assertEqual(timeout, 15)
            return FakeResponse(json.dumps({"workflow_runs": [
                {"name": "Node.js CI", "head_sha": SHA, "event": "push",
                 "status": "completed", "conclusion": "success", "secret": "excluded"}
            ]}).encode())
        self.assertEqual(fetch_runs("Lubnysash1980/cybra-node", SHA, "token", opener)[0]["name"], "Node.js CI")
        self.assertNotIn("secret", fetch_runs("Lubnysash1980/cybra-node", SHA, "token", opener)[0])
    def test_missing_token(self):
        with self.assertRaises(ValueError):
            fetch_runs("Lubnysash1980/cybra-node", SHA, "")
    def test_bad_sha(self):
        with self.assertRaises(ValueError):
            fetch_runs("Lubnysash1980/cybra-node", "../bad", "token")
if __name__ == "__main__":
    unittest.main()
