import importlib.util
import pathlib
import unittest
p=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("bridge",p/"node_bot_fix_bridge.py")
bridge=importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)
class BridgeTests(unittest.TestCase):
    def test_pinned_receipt(self):
        data=(p/"node-bot-fix-review-receipt.json").read_bytes()
        x=bridge.verify_receipt(data)
        self.assertEqual(x["status"],"LOCAL_SYNTAX_AND_RECOVERY_PASS")
        self.assertFalse(x["candidate_execution"])
    def test_tampered_receipt(self):
        with self.assertRaises(ValueError):
            bridge.verify_receipt(b"{}")
    def test_wrong_checkout(self):
        with self.assertRaises((ValueError, OSError, bridge.subprocess.SubprocessError)):
            bridge.require_bot(p)
if __name__=="__main__":
    unittest.main()
