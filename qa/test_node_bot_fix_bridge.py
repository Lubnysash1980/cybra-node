import importlib.util
import pathlib
import unittest
from unittest.mock import patch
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
    def profile(self, combined, committed_mismatch=False, read_error=False, no_bot_review=False):
        def git(root,*args):
            if args[0]=="rev-parse" and args[1]=="--show-toplevel":
                return str(p)
            if args[0]=="merge-base":
                if args[2]==bridge.NODE_BOT_REVIEW and no_bot_review:
                    raise bridge.subprocess.CalledProcessError(1,"git")
                if args[2]==bridge.NODE_LEDGER_REVIEW and not combined:
                    raise bridge.subprocess.CalledProcessError(1,"git")
                return ""
            if args[0]=="rev-parse" and args[1].startswith("HEAD:"):
                pins=bridge.NODE_LEDGER_FILES if combined else bridge.NODE_FILES
                return "0"*40 if committed_mismatch else pins[args[1][5:]]
            raise AssertionError(args)
        with patch.object(bridge,"git",side_effect=git), patch.object(bridge,"read_pinned",side_effect=ValueError("BLOB_MISMATCH") if read_error else None) as reader:
            result=bridge.verify_node_profile(p)
            self.assertEqual(reader.call_count,2)
            return result
    def test_original_profile_unchanged(self):
        self.assertEqual(self.profile(False),"PR88_STATIC_REVIEW")
    def test_combined_profile_uses_new_exact_pins(self):
        self.assertEqual(self.profile(True),"PR87_PR88_COMBINED_REVIEW")
    def test_combined_no_fallback_on_wrong_blob(self):
        with self.assertRaises(ValueError):
            self.profile(True,committed_mismatch=True)
        with self.assertRaises(ValueError):
            self.profile(True,read_error=True)
    def test_unrelated_checkout_rejected(self):
        with self.assertRaises(bridge.subprocess.CalledProcessError):
            self.profile(True,no_bot_review=True)
if __name__=="__main__":
    unittest.main()
