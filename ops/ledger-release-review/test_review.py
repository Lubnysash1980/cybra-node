import copy
import json
import unittest
from review import review, GATES

HEAD = "a"*40

def packet():
    intent = dict(rail="BSC_TOKEN", reference="TEST-order", asset="CYBRA", chain_id=97,
                  amount_minor=100, recipient_ref="TEST-wallet", kind="TOKEN_RESERVE",
                  state="HELD", evidence_ref="TEST-intent")
    return dict(schema=1, head=HEAD, synthetic=True, intent=intent,
                provider_observation=dict(intent,evidence_ref="TEST-observation"))

def run(p): return review(json.dumps(p).encode(), HEAD)

class ReviewTests(unittest.TestCase):
    def test_matching_is_not_authorization(self):
        result=run(packet())
        self.assertEqual(result["comparison"], "FIXTURE_MATCH_ONLY")
        self.assertEqual(set(result["live_gates"]),set(GATES))
        self.assertEqual(set(result["live_gates"].values()),{"UNVERIFIED"})
        for k in ("financial_posting","runtime_dispatch","production_ready",
                  "hardware_verified","provider_contacted","custody_verified","transaction_authorized"):
            self.assertIs(result[k],False)
    def test_amount(self):
        p=packet();p["provider_observation"]["amount_minor"]=101
        self.assertEqual(run(p)["different_fields"],["amount_minor"])
    def test_recipient(self):
        p=packet();p["provider_observation"]["recipient_ref"]="TEST-other"
        self.assertEqual(run(p)["comparison"],"MISMATCH")
    def test_reference(self):
        p=packet();p["provider_observation"]["reference"]="TEST-other"
        self.assertEqual(run(p)["comparison"],"MISMATCH")
    def test_pending(self):
        p=packet();p["provider_observation"]["state"]="PENDING"
        self.assertEqual(run(p)["comparison"],"RECONCILIATION_REQUIRED")
    def test_unknown(self):
        p=packet();p["provider_observation"]["state"]="UNKNOWN"
        self.assertEqual(run(p)["comparison"],"RECONCILIATION_REQUIRED")
    def test_reversed(self):
        p=packet();p["provider_observation"]["state"]="REVERSED"
        self.assertEqual(run(p)["comparison"],"RECONCILIATION_REQUIRED")
    def test_bank_hold_not_pool_custody(self):
        p=packet()
        for key,rail,kind in [("intent","UAH_HOLD","BANK_HOLD"),
                              ("provider_observation","POOL_PSP","SEGREGATED_PSP")]:
            p[key].update(rail=rail,asset="UAH",chain_id=0,kind=kind)
        self.assertEqual(run(p)["different_fields"],["rail","kind"])
    def test_wrong_mainnet_fixture(self):
        p=packet();p["provider_observation"]["chain_id"]=56
        with self.assertRaises(ValueError):run(p)
    def test_boolean_amount(self):
        p=packet();p["intent"]["amount_minor"]=True
        with self.assertRaises(ValueError):run(p)
    def test_overflow(self):
        p=packet();p["intent"]["amount_minor"]=2**63
        with self.assertRaises(ValueError):run(p)
    def test_untrusted_live_flag(self):
        p=packet();p["production_ready"]=True
        with self.assertRaises(ValueError):run(p)
    def test_wrong_revision(self):
        p=packet();p["head"]="b"*40
        with self.assertRaises(ValueError):run(p)
    def test_unverified_real_data_rejected(self):
        p=packet();p["synthetic"]=False
        with self.assertRaises(ValueError):run(p)
    def test_secret_or_address_rejected(self):
        p=packet();p["intent"]["recipient_ref"]="0x"+"f"*40
        with self.assertRaises(ValueError):run(p)
    def test_same_source_rejected(self):
        p=packet();p["provider_observation"]["evidence_ref"]=p["intent"]["evidence_ref"]
        with self.assertRaises(ValueError):run(p)
    def test_duplicate_json(self):
        with self.assertRaises(ValueError):review(b'{"schema":1,"schema":1}',HEAD)
    def test_oversize(self):
        with self.assertRaises(ValueError):review(b" "*16385,HEAD)
