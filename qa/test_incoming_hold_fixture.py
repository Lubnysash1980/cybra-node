import tempfile
import unittest
from pathlib import Path
from ledger.base.incoming_hold_fixture import IncomingHolds


class IncomingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'sandbox.db'
        self.book = IncomingHolds(self.path)
        self.key = ('TEST-in', 'TEST-1')

    def receive(self, amount=1234):
        return self.book.receive(*self.key, 'TEST-bank1', amount, 'EUR', confirmed=True)

    def test_restart_without_recipient(self):
        self.receive()
        row = IncomingHolds(self.path).read(*self.key)
        self.assertEqual((row['state'], row['destination'], row['amount_minor']), ('HELD', None, 1234))
        self.assertNotIn('expires_at', row)

    def test_assign_never_pays(self):
        self.receive()
        self.book.assign(*self.key, 'TEST-out')
        self.assertFalse(self.receive())
        row = IncomingHolds(self.path).read(*self.key)
        self.assertEqual((row['state'], row['destination'], row['amount_minor']), ('HELD', 'TEST-out', 1234))
        with self.assertRaises(ValueError):
            self.book.assign(*self.key, 'TEST-other')

    def test_two_banks(self):
        self.receive()
        self.book.receive('TEST-in','TEST-2','TEST-bank2',456,'UAH',confirmed=True)
        self.assertEqual(self.book.read('TEST-in','TEST-2')['sender_bank'], 'TEST-bank2')

    def test_replay(self):
        self.assertTrue(self.receive())
        self.assertFalse(self.receive())
        with self.assertRaises(ValueError):
            self.receive(2000)

    def test_invalid(self):
        for amount in [0,-1,True,1.1,2**63]:
            with self.assertRaises(ValueError):
                self.receive(amount)
        with self.assertRaises(ValueError):
            self.book.receive(*self.key,'TEST-bank1',1234,'EUR')
        with self.assertRaises(KeyError):
            self.book.read(*self.key)

    def test_assignment_guard(self):
        with self.assertRaises(ValueError):
            self.book.assign(*self.key, 'TEST-out')
        self.receive()
        with self.assertRaises(ValueError):
            self.book.assign(*self.key, self.key[0])

    def test_parallel_delivery(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.receive(), range(12)))
        self.assertEqual(sum(results), 1)
        self.assertEqual(self.book.read(*self.key)['amount_minor'], 1234)

    def test_conflicting_origin_or_currency(self):
        self.receive()
        for bank, currency in [('TEST-bank2', 'EUR'), ('TEST-bank1', 'USD')]:
            with self.assertRaises(ValueError):
                self.book.receive(*self.key, bank, 1234, currency, confirmed=True)
        self.assertEqual(self.book.read(*self.key)['currency'], 'EUR')

    def test_scope_and_no_cross_assignment(self):
        self.receive()
        self.book.receive('TEST-in2', 'TEST-1', 'TEST-bank1', 1234, 'EUR', confirmed=True)
        self.book.assign(*self.key, 'TEST-out')
        self.assertIsNone(self.book.read('TEST-in2', 'TEST-1')['destination'])

    def test_race_to_assign(self):
        from concurrent.futures import ThreadPoolExecutor
        self.receive()

        def assign(dest):
            try:
                self.book.assign(*self.key, dest)
                return dest
            except ValueError:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            winners = list(filter(None, pool.map(assign, ['TEST-out1', 'TEST-out2'])))
        self.assertEqual(len(winners), 1)
        row = self.book.read(*self.key)
        self.assertEqual((row['destination'], row['state']), (winners[0], 'HELD'))

