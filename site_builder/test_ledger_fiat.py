import unittest
from site_builder.ledger_fiat import parse_fiat_amount, fiat_operation_status

class FiatLedgerTests(unittest.TestCase):
    def test_real_fiat_currency_precision(self):
        for code in ("UAH", "USD", "EUR", "CHF", "GBP", "PLN", "CAD"):
            with self.subTest(code=code):
                self.assertEqual(parse_fiat_amount(code,"12.34")["minor_amount"],1234)
        self.assertEqual(parse_fiat_amount("JPY","12")["minor_amount"],12)
    def test_no_floating_point_rounding(self):
        self.assertEqual(parse_fiat_amount("EUR","0.01")["minor_amount"],1)
        self.assertEqual(parse_fiat_amount("USD","999999.99")["minor_amount"],99999999)
    def test_reject_invalid_amounts(self):
        for value in ("0","-1","+1","1e3","1.001","NaN","Infinity"," 1","1 ","1,00",".5","1.",""):
            with self.subTest(value=value),self.assertRaises(ValueError):
                parse_fiat_amount("UAH",value)
        with self.assertRaises(ValueError):
            parse_fiat_amount("JPY","1.01")
        with self.assertRaises(ValueError):
            parse_fiat_amount("BTC","1.00")
    def test_operations_fail_closed_even_with_fake_evidence(self):
        for operation in ("balance","hold","release","transfer"):
            with self.subTest(operation=operation):
                result=fiat_operation_status(operation,"UAH","10.00",
                      provider_evidence={"status":"passed","provider":"fake"})
                self.assertFalse(result["executable"])
                self.assertEqual(result["state"],"unavailable")
    def test_invalid_operation(self):
        with self.assertRaises(ValueError):
            fiat_operation_status("withdraw_all","USD","1.00")
if __name__=="__main__":
    unittest.main()
