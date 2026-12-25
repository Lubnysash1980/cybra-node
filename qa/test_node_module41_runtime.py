import json
from pathlib import Path
import unittest
import node_module41_runtime as m
class PaperRuntime(unittest.TestCase):
 def setUp(self):
  self.report=Path(__file__).with_name("node_module41_runtime_receipt.json").read_bytes()
 def test_exact_receipt(self):
  r=m.verify_report(self.report)
  self.assertEqual(r["tests_passed"],16)
  self.assertTrue(r["safe_stop"]["exit_confirmed"])
  self.assertFalse(r["full_legacy_bot_executed"])
 def test_tamper_and_live_reject(self):
  for key,value in [("tests_passed",17),("live_order",True),("pm2_verified",True),("runner_sha256","0"*64)]:
   r=json.loads(self.report);r[key]=value
   with self.assertRaises(ValueError):m.verify_report(m.json_bytes(r))
if __name__=="__main__":unittest.main()
