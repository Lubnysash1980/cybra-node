import unittest
from site_builder.integration_contract import integration_status

SHA="a"*40

class IntegrationContractTests(unittest.TestCase):
    def test_ledger_and_hub_default_fail_closed(self):
        for module in ("ledger","hub"):
            with self.subTest(module=module):
                result=integration_status(module,revision=SHA)
                self.assertFalse(result["operational"])
                self.assertEqual(result["state"],"unavailable")
    def test_verified_offline_evidence_does_not_claim_live_connection(self):
        evidence={"module":"hub","revision":SHA,"state":"passed",
                  "tests_passed":True,"source":"offline CI"}
        result=integration_status("hub",revision=SHA,evidence=evidence)
        self.assertTrue(result["operational"])
        self.assertIn("live connectivity not verified",result["reason"])
    def test_rejects_stale_and_cross_module_evidence(self):
        evidence={"module":"ledger","revision":SHA,"state":"passed",
                  "tests_passed":True,"source":"offline CI"}
        for module,revision in (("hub",SHA),("ledger","b"*40)):
            with self.subTest(module=module,revision=revision):
                with self.assertRaises(ValueError):
                    integration_status(module,revision=revision,evidence=evidence)
    def test_failed_or_missing_tests_never_operational(self):
        for state,tests_passed in (("failed",True),("passed",False),("unavailable",True)):
            evidence={"module":"ledger","revision":SHA,"state":state,
                      "tests_passed":tests_passed,"source":"offline CI"}
            self.assertFalse(integration_status("ledger",revision=SHA,evidence=evidence)["operational"])
    def test_rejects_malformed_evidence(self):
        with self.assertRaises(ValueError):
            integration_status("ledger",revision=SHA,evidence={"state":"passed"})
        with self.assertRaises(ValueError):
            integration_status("ledger",revision="short")
        with self.assertRaises(ValueError):
            integration_status("wallet",revision=SHA)
if __name__=="__main__":
    unittest.main()
