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
