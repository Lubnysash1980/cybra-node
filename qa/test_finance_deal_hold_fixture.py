import unittest
from ledger.base.finance_deal_hold_fixture import DealHold, observe, request


class DealReservationFixtureTests(unittest.TestCase):
    def setUp(self):
        self.hold = DealHold("TEST-order", "TEST-mono-invoice", 12500)

    def bank(self, hold, status, revision, **kw):
        details = dict(order="TEST-order", invoice="TEST-mono-invoice",
                       amount_minor=12500, currency="UAH", revision=revision, status=status)
        return observe(hold, **(details | kw))

    def test_failed_deal_waits_for_provider_release(self):
        held = self.bank(self.hold, "hold", 1)
        self.assertEqual(held.state, "held")
        canceled = request(held, "cancel")
        self.assertEqual(canceled.state, "cancel_pending")
        self.assertEqual(self.bank(canceled, "hold", 2).state, "cancel_pending")
        self.assertEqual(self.bank(canceled, "reversed", 3).state, "reserve_released")

    def test_capture_and_full_refund_wait_for_confirmations(self):
        held = self.bank(self.hold, "hold", 1)
        capture = request(held, "release")
        self.assertEqual(capture.state, "release_pending")
        paid = self.bank(capture, "success", 2)
        self.assertEqual(paid.state, "captured")
        refund = request(paid, "cancel")
        self.assertEqual(refund.state, "cancel_pending")
        with self.assertRaisesRegex(ValueError, "full refund"):
            self.bank(refund, "reversed", 3, refunded_minor=5000)
        self.assertEqual(self.bank(refund, "reversed", 3, refunded_minor=12500).state, "refunded")

    def test_duplicates_old_events_and_revision_conflict(self):
        held = self.bank(self.hold, "hold", 3)
        self.assertIs(self.bank(held, "hold", 3), held)
        self.assertIs(self.bank(held, "processing", 2), held)
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.bank(held, "expired", 3)

    def test_wrong_order_invoice_amount_and_currency_blocked(self):
        for kw in [dict(order="wrong"), dict(invoice="wrong"), dict(amount_minor=1), dict(currency="USD")]:
            with self.subTest(kw=kw), self.assertRaisesRegex(ValueError, "does not match"):
                self.bank(self.hold, "hold", 1, **kw)

    def test_release_requires_reserved_funds(self):
        with self.assertRaises(ValueError):
            request(self.hold, "release")
        with self.assertRaisesRegex(ValueError, "unexpected settlement"):
            self.bank(self.hold, "success", 1)

    def test_expired_unpaid_invoice_is_not_a_refund(self):
        self.assertEqual(self.bank(self.hold, "expired", 2).state, "not_paid")

    def test_generic_failure_does_not_confirm_release(self):
        held = self.bank(self.hold, "hold", 1)
        pending = request(held, "cancel")
        with self.assertRaisesRegex(ValueError, "review required"):
            self.bank(pending, "failure", 2)
        self.assertEqual(pending.state, "cancel_pending")

    def test_mock_provider_cancel_ack_is_not_refund(self):
        from qa import test_finance_monobank as mono
        fake = mono.MonoTests()
        fake.setUp()
        self.addCleanup(fake.doCleanups)
        req = fake.req
        invoice = fake.p.hold(req)["provider_id"]
        hold = DealHold(req.reference, invoice, req.amount_minor)
        info = dict(order=req.reference, invoice=invoice, amount_minor=req.amount_minor, currency="UAH")
        pending = request(observe(hold, **info, status=fake.p.status(invoice)["status"], revision=1), "cancel")
        self.assertEqual(fake.p.void("invoice1")["status"], "cancel_requested")
        self.assertEqual(fake.p.void("invoice1")["status"], "cancel_requested")
        posts = [r for r in fake.calls if r.method == "POST" and r.url.path.endswith("/cancel")]
        self.assertEqual(len(posts), 1)
        self.assertEqual(pending.state, "cancel_pending")
        self.assertEqual(observe(pending, **info, status="reversed", revision=2).state, "reserve_released")
