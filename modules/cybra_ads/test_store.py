import tempfile
import unittest
from pathlib import Path
from store import Ads

class AdsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ads = Ads(Path(self.tmp.name) / "ads.sqlite")

    def test_create_search_country(self):
        a = self.ads.create(title="Велосипед", description="Опис", country="UA", language="uk", seller_id="seller1")
        self.assertEqual(a["status"], "active")
        self.assertEqual(len(self.ads.search(country="UA")), 1)
        self.assertEqual(len(self.ads.search(country="PL")), 0)

    def test_seller_scoped_updates(self):
        a = self.ads.create(title="Річ", description="Опис", country="UA", language="uk", seller_id="seller1")
        with self.assertRaises(PermissionError):
            self.ads.update_status(a["id"], "other", "sold")
        updated = self.ads.update_status(a["id"], "seller1", "sold")
        self.assertEqual(updated["status"], "sold")
        self.assertEqual(self.ads.search(), [])
        self.assertEqual(len(self.ads.search(status="sold")), 1)

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            self.ads.create(title="", description="x", country="UA", language="uk", seller_id="s")
        with self.assertRaises(ValueError):
            self.ads.search(status="deleted")

if __name__ == "__main__":
    unittest.main()
