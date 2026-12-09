import tempfile
import unittest
from pathlib import Path
from store import Clips

class ClipTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clips = Clips(Path(self.tmp.name) / "clips.sqlite")

    def test_publish_feed_unpublish(self):
        a = self.clips.publish("alice", "Відео", "https://example.org/clip.mp4")
        self.assertEqual(len(self.clips.feed()), 1)
        with self.assertRaises(PermissionError):
            self.clips.unpublish(a["id"], "bob")
        self.clips.unpublish(a["id"], "alice")
        self.assertEqual(self.clips.feed(), [])

    def test_rejects_non_https(self):
        for url in ("file:///tmp/a", "http://example.org/a", "data:video/mp4;base64,AAA", "https://user:pass@example.org/a"):
            with self.assertRaises(ValueError):
                self.clips.publish("alice", "Clip", url)

if __name__ == "__main__":
    unittest.main()
