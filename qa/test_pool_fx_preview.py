import unittest


class PoolFxTest(unittest.TestCase):
    def preview(self, *providers):
        from modules.cybra_pool.fx_preview import compare_quotes
        return compare_quotes("EUR", 1234, "USD", providers, now=100)

    def test_compare_after_fees(self):
        offers = self.preview(Offer("TEST-A", fee=20), Offer("TEST-B", fee=2))
        self.assertEqual([x["net"] for x in offers], [1355, 1337])
        self.assertEqual(offers[0]["provider"], "TEST-B")

    def test_invalid_quotes(self):
        for bad in [dict(expiry=100), dict(den=0), dict(fee=-1), dict(num=True),
                    dict(target="EUR"), dict(amount=1000), dict(fee=2000)]:
            with self.assertRaises(ValueError):
                self.preview(Offer("TEST-A", **bad))
        with self.assertRaises(ValueError):
            self.preview(Offer("TEST-A"), Offer("TEST-A"))


    def test_no_ledger_access(self):
        import inspect
        from modules.cybra_pool.fx_preview import compare_quotes
        self.assertEqual(list(inspect.signature(compare_quotes).parameters),
                         ["source", "amount", "target", "providers", "now"])
        for amount in (True, -1, 0, 1.5):
            with self.assertRaises(ValueError):
                compare_quotes("EUR", amount, "USD", [], now=100)


class Offer:
    def __init__(self, name, **changes):
        self.name, self.changes = name, changes

    def preview(self, source, target, amount):
        quote = dict(source=source, target=target, amount=amount,
                     num=11, den=10, fee=0, expiry=101)
        quote.update(self.changes)
        return quote
