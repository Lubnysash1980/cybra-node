import unittest
from modules.cybra_pool.owner_token_sale_verifier import verify_fixture

class OwnerSaleFixtureTests(unittest.TestCase):
    def setUp(self):
        self.offer = dict(offer_id="TEST-OFFER", owner_asset="TEST-USD", price_atomic=3*10**18,
                          initial_hot=20, initial_cold=7, expires_at=100, revision=1)
        self.row = dict(order_id="TEST-O1", proof_id="TEST-P1", offer_id="TEST-OFFER",
                        owner_asset="TEST-USD", revision=1, timestamp=99, consent=True,
                        agreed=10, consideration=9, remainder=1, allocated_tokens=3,
                        extra_fee=0, customer_delta=0)
    def test_revenue_and_stock_conservation(self):
        got = verify_fixture(self.offer, [self.row])
        self.assertEqual((got["hot"],got["cold"],got["buyer_allocated"],got["owner_sale_proceeds"]), (17,7,3,9))
        self.assertEqual(got["customer_principal_delta"],0)
        self.assertFalse(got["financial_posting"])
        self.assertFalse(got["evidence_authenticated"])
    def test_rejects_tampering_and_overcharge(self):
        for k,v in (("consideration",10),("remainder",0),("allocated_tokens",4),
                    ("extra_fee",1),("customer_delta",1),("customer_delta",True),
                    ("owner_asset","TEST-EUR"),("revision",True),("timestamp",100),
                    ("consent",1),("proof_id","REAL-BANK-PROOF")):
            with self.subTest(k=k,v=v), self.assertRaises(ValueError):
                verify_fixture(self.offer,[dict(self.row, **{k:v})])
    def test_rejects_duplicates_and_overstock(self):
        for row in (dict(self.row), dict(self.row,order_id="TEST-O2"),
                    dict(self.row,proof_id="TEST-P2"),
                    dict(self.row,order_id="TEST-P1",proof_id="TEST-P2"),
                    dict(self.row,order_id="TEST-O2",proof_id="TEST-P2",agreed=100,
                         consideration=99,remainder=1,allocated_tokens=33)):
            with self.assertRaises(ValueError):
                verify_fixture(self.offer,[self.row,row])
    def test_exact_schema_and_non_fixture_rejected(self):
        with self.assertRaises(ValueError):
            verify_fixture(dict(self.offer,owner_asset="USD"),[])
        with self.assertRaises(ValueError):
            verify_fixture(self.offer,[dict(self.row, financial_posting=True)])
    def test_rounding_ceil_owner_consideration(self):
        offer=dict(self.offer,price_atomic=3*10**18//2)
        row=dict(self.row,agreed=4,allocated_tokens=2,consideration=3,remainder=1)
        self.assertEqual(verify_fixture(offer,[row])["owner_sale_proceeds"],3)
