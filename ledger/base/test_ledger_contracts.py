#!/usr/bin/env python3
"""Scenario-addressable tests exercising real SQLite transactions, not mocks.

Only bank external settlement is intentionally a no-money sandbox fixture.
"""
from contextlib import closing
import concurrent.futures
import sqlite3
import tempfile
import unittest
from pathlib import Path

import ledger_db
import ledger_contracts as service
import verify_ledger_contracts as independent


class LedgerContractTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "contracts.sqlite3"
        self.db = ledger_db.connect(self.path)
        self.addCleanup(self.db.close)
        ledger_db.initialize(self.db)
        for account in ("reserve", "payer", "beneficiary", "other"):
            ledger_db.create_account(self.db, account, "UAH")
        # Isolated funded test fixture, NOT a production mint/deposit.
        # The separate base verifier deliberately rejects this negative reserve.
        with self.db:
            self.db.execute("INSERT INTO events(event_id,digest) VALUES ('fixture','fixture')")
            self.db.executemany(
                "INSERT INTO entries(entry_id,account_id,amount_minor,event_id)"
                " VALUES (?,?,?,'fixture')",
                [("fixture:debit", "reserve", -1000),
                 ("fixture:credit", "payer", 1000)])
        service.initialize_contracts(self.db)
        self.assertEqual(independent.verify(self.path)["status"], "verified")

    def check(self):
        result = independent.verify(self.path)
        self.assertEqual(result["status"], "verified", result["errors"])
        self.assertEqual(result["negative_balances"], 1)  # Fixture-only known defect.
        return result

    def reserve(self, label="h1", amount=200):
        return service.hold(self.db, label, "payer", "beneficiary",
                            amount, 200, now=100)

    def test_reserved_accounts_and_event_ids(self):
        self.reserve()
        before = list(self.db.iterdump())
        actions = [
            lambda: ledger_db.create_account(self.db, "escrow:next", "UAH"),
            lambda: ledger_db.transfer(self.db, "out", "escrow:h1", "other", 1),
            lambda: ledger_db.transfer(self.db, "in", "payer", "escrow:h1", 1),
            lambda: service.hold(self.db, "h2", "escrow:h1", "other", 1, 200, now=100),
            lambda: service.hold(self.db, "h3", "payer", "escrow:h1", 1, 200, now=100),
            lambda: service.mock_payment(self.db, "m1", "inbound", "escrow:h1", 1, "UAH"),
            lambda: service.qr_create(self.db, "q1", "escrow:h1", 1, "UAH"),
        ]
        for prefix in ("hold:", "released:", "refunded:", "bank:"):
            actions.append(lambda p=prefix: ledger_db.transfer(
                self.db, p+"next", "payer", "other", 1))
        for n, action in enumerate(actions):
            with self.subTest(case=n):
                with self.assertRaises(ValueError):
                    action()
                self.assertFalse(self.db.in_transaction)
                self.assertEqual(list(self.db.iterdump()), before)
        self.assertEqual(service.release(self.db, "h1", "payer", now=150), "released")
        self.check()

    def test_unexpected_escrow_history_is_rejected_even_when_net_zero(self):
        self.reserve()
        with self.db:
            for event, amount in (("extra1", 1), ("extra2", -1)):
                self.db.execute("INSERT INTO events(event_id,digest) VALUES (?,?)", (event, "fixture"))
                self.db.executemany("INSERT INTO entries(entry_id,account_id,amount_minor,event_id)"
                                    " VALUES (?,?,?,?)", [(event+"a","escrow:h1",amount,event),
                                                          (event+"b","payer",-amount,event)])
        self.assertEqual(independent.verify(self.path)["status"], "failed")
        with self.assertRaises(ValueError):
            service.release(self.db, "h1", "payer", now=150)
        self.assertEqual(ledger_db.balance(self.db, "escrow:h1"), 200)

    def test_damaged_funding_blocks_settlement(self):
        self.reserve()
        with self.db:
            self.db.execute("UPDATE events SET digest='damaged' WHERE event_id='hold:h1'")
        self.assertEqual(independent.verify(self.path)["status"], "failed")
        before = list(self.db.iterdump())
        for settle in (service.release, service.refund):
            with self.assertRaisesRegex(ValueError, "funding"):
                settle(self.db, "h1", "payer", now=150)
        self.assertEqual(list(self.db.iterdump()), before)

    def test_credit_limit_atomic_for_transfer_and_release(self):
        limit = 2**63 - 1
        ledger_db.create_account(self.db, "reserve2", "UAH")
        with self.db:
            self.db.execute("INSERT INTO events(event_id,digest) VALUES ('big','fixture')")
            self.db.executemany("INSERT INTO entries(entry_id,account_id,amount_minor,event_id)"
                                " VALUES (?,?,?,'big')", [("big-d","reserve2",1-limit),
                                                           ("big-c","beneficiary",limit-1)])
        self.reserve()
        self.assertEqual(ledger_db.transfer(self.db,"last","payer","beneficiary",1),"applied")
        self.assertEqual(ledger_db.transfer(self.db,"last","payer","beneficiary",1),"already_applied")
        before = list(self.db.iterdump())
        with self.assertRaises(ValueError):
            ledger_db.transfer(self.db,"overflow","payer","beneficiary",1)
        with self.assertRaises(ValueError):
            service.release(self.db,"h1","payer",now=150)
        self.assertEqual(list(self.db.iterdump()), before)
        self.assertEqual(service.refund(self.db,"h1","payer"),"refunded")

    # Canonical escrow.01
    def test_hold(self):
        self.assertEqual(self.reserve(), "held")
        self.assertEqual(ledger_db.balance(self.db, "escrow:h1"), 200)
        self.assertEqual(ledger_db.balance(self.db, "payer"), 800)
        self.assertEqual(self.check()["escrows"], 1)

    # Canonical escrow.02
    def test_release(self):
        self.reserve()
        self.assertEqual(service.release(self.db, "h1", "payer", now=150), "released")
        self.assertEqual(ledger_db.balance(self.db, "beneficiary"), 200)
        self.assertEqual(ledger_db.balance(self.db, "escrow:h1"), 0)
        self.check()

    # Canonical escrow.03
    def test_refund(self):
        self.reserve()
        self.assertEqual(service.refund(self.db, "h1", "payer", now=110), "refunded")
        self.assertEqual(ledger_db.balance(self.db, "payer"), 1000)
        self.assertEqual(ledger_db.balance(self.db, "beneficiary"), 0)
        self.check()

    # Canonical escrow.04
    def test_timeout(self):
        self.reserve()
        with self.assertRaisesRegex(ValueError, "not expired"):
            service.timeout_hold(self.db, "h1", now=199)
        self.assertEqual(service.timeout_hold(self.db, "h1", now=200), "refunded")
        self.assertEqual(ledger_db.balance(self.db, "payer"), 1000)
        self.check()

    # Canonical escrow.05
    def test_unauthorized_release(self):
        self.reserve()
        with self.assertRaises(PermissionError):
            service.release(self.db, "h1", "beneficiary", now=150)
        self.assertEqual(ledger_db.balance(self.db, "escrow:h1"), 200)
        self.assertEqual(self.db.execute("SELECT status FROM escrow_holds").fetchone()[0], "held")
        self.check()

    # Canonical escrow.06
    def test_repeat_operation(self):
        self.assertEqual(self.reserve(), "held")
        self.assertEqual(self.reserve(), "already_held")
        self.assertEqual(service.release(self.db, "h1", "payer", now=150), "released")
        self.assertEqual(service.release(self.db, "h1", "payer", now=150), "already_released")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM events "
                                        "WHERE event_id LIKE '%:h1'").fetchone()[0], 2)
        self.check()

    # Canonical escrow.07
    def test_double_debit(self):
        self.assertEqual(self.reserve("first", 800), "held")
        with self.assertRaisesRegex(ValueError, "insufficient"):
            self.reserve("second", 400)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM escrow_holds").fetchone()[0], 1)
        self.assertIsNone(self.db.execute(
            "SELECT account_id FROM accounts WHERE account_id='escrow:second'").fetchone())
        self.assertEqual(ledger_db.balance(self.db, "payer"), 200)
        self.check()

    # Canonical escrow.08
    def test_mid_operation_failure(self):
        self.reserve()
        self.db.execute("""
        CREATE TRIGGER fail_release BEFORE INSERT ON entries
        WHEN NEW.entry_id='released:h1:credit'
        BEGIN SELECT RAISE(ABORT, 'injected escrow write failure'); END
        """)
        with self.assertRaisesRegex(sqlite3.DatabaseError, "injected escrow"):
            service.release(self.db, "h1", "payer", now=150)
        self.assertEqual(self.db.execute("SELECT status FROM escrow_holds").fetchone()[0], "held")
        self.assertEqual(ledger_db.balance(self.db, "escrow:h1"), 200)
        self.assertIsNone(self.db.execute(
            "SELECT event_id FROM events WHERE event_id='released:h1'").fetchone())
        self.db.execute("DROP TRIGGER fail_release")
        self.assertEqual(service.release(self.db, "h1", "payer", now=150), "released")
        self.check()

    # Canonical bank.01
    def test_inbound_mock_payment(self):
        before = ledger_db.balance(self.db, "payer")
        self.assertEqual(service.mock_payment(self.db, "in1", "inbound", "payer", 123, "UAH"), "pending")
        self.assertEqual(ledger_db.balance(self.db, "payer"), before)
        self.assertEqual(self.check()["bank_mocks"], 1)

    # Canonical bank.02
    def test_outbound_mock_payment(self):
        self.assertEqual(service.mock_payment(self.db, "out1", "outbound", "payer", 55, "UAH"), "pending")
        self.assertEqual(service.bank_webhook(self.db, "out1", "webout", "confirmed"), "confirmed")
        self.assertEqual(ledger_db.balance(self.db, "payer"), 1000)
        self.check()

    # Canonical bank.03
    def test_pending_payment(self):
        self.assertEqual(service.mock_payment(self.db, "pending", "inbound", "payer", 10, "UAH"), "pending")
        self.assertEqual(service.mock_payment(self.db, "pending", "inbound", "payer", 10, "UAH"), "already_pending")
        with self.assertRaisesRegex(ValueError, "conflicting mock"):
            service.mock_payment(self.db, "pending", "inbound", "payer", 11, "UAH")
        self.assertEqual(self.db.execute("SELECT status FROM bank_mock_payments").fetchone()[0], "pending")
        self.check()

    # Canonical bank.04
    def test_confirmed_rejected_payment(self):
        service.mock_payment(self.db, "yes", "inbound", "payer", 20, "UAH")
        service.mock_payment(self.db, "no", "outbound", "payer", 21, "UAH")
        self.assertEqual(service.bank_webhook(self.db, "yes", "yeshook", "confirmed"), "confirmed")
        self.assertEqual(service.bank_webhook(self.db, "no", "nohook", "rejected"), "rejected")
        self.assertEqual(ledger_db.balance(self.db, "payer"), 1000)
        self.check()

    # Canonical bank.05
    def test_webhook_replay(self):
        service.mock_payment(self.db, "in1", "inbound", "payer", 33, "UAH")
        self.assertEqual(service.bank_webhook(self.db, "in1", "web1", "confirmed"), "confirmed")
        self.assertEqual(service.bank_webhook(self.db, "in1", "web1", "confirmed"), "already_confirmed")
        with self.assertRaisesRegex(ValueError, "conflicting"):
            service.bank_webhook(self.db, "in1", "web2", "rejected")
        service.mock_payment(self.db, "in2", "inbound", "payer", 34, "UAH")
        with self.assertRaises(sqlite3.IntegrityError):
            service.bank_webhook(self.db, "in2", "web1", "confirmed")
        self.assertEqual(self.db.execute("SELECT status FROM bank_mock_payments "
                                        "WHERE payment_id='in2'").fetchone()[0], "pending")
        self.check()

    # Canonical bank.06
    def test_reconciliation(self):
        service.mock_payment(self.db, "p1", "inbound", "payer", 40, "UAH")
        service.qr_create(self.db, "qr1", "payer", 40, "UAH")
        service.qr_link_payment(self.db, "qr1", "p1")
        self.assertEqual(service.reconcile_bank(self.db)["status"], "matched")
        self.check()
        self.db.execute("UPDATE bank_mock_payments SET amount_minor=41 WHERE payment_id='p1'")
        self.db.commit()
        self.assertEqual(service.reconcile_bank(self.db)["status"], "mismatch")
        self.assertEqual(independent.verify(self.path)["status"], "failed")

    # Canonical qr.01
    def test_qr_payload(self):
        payload = service.qr_create(self.db, "qr1", "payer", 42, "UAH")
        self.assertEqual(payload, {"version": 1, "intent_id": "qr1",
                                   "account_id": "payer", "amount_minor": 42,
                                   "currency": "UAH"})
        self.assertEqual(service.qr_scan(self.db, "qr1")["payload"], payload)
        self.check()

    # Canonical qr.02
    def test_qr_account_details(self):
        with self.assertRaisesRegex(ValueError, "unknown ledger"):
            service.qr_create(self.db, "bad", "unknown", 30, "UAH")
        with self.assertRaisesRegex(ValueError, "currency mismatch"):
            service.qr_create(self.db, "wrong", "payer", 30, "EUR")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM qr_intents").fetchone()[0], 0)
        self.check()

    # Canonical qr.03
    def test_qr_amount_currency(self):
        with self.assertRaisesRegex(ValueError, "positive integer"):
            service.qr_create(self.db, "bad", "payer", 0, "UAH")
        with self.assertRaisesRegex(ValueError, "unsupported currency"):
            service.qr_create(self.db, "bad", "payer", 40, "CHF")
        self.assertEqual(service.qr_create(self.db, "ok", "payer", 11, "UAH")["amount_minor"], 11)
        self.check()

    # Canonical qr.04
    def test_repeat_scan(self):
        service.qr_create(self.db, "qr1", "payer", 55, "UAH")
        first = service.qr_scan(self.db, "qr1")
        second = service.qr_scan(self.db, "qr1")
        self.assertEqual(first, second)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM qr_intents").fetchone()[0], 1)
        self.check()

    # Canonical qr.05
    def test_qr_confirmation_by_sandbox_webhook(self):
        service.qr_create(self.db, "qr1", "payer", 80, "UAH")
        service.mock_payment(self.db, "p1", "inbound", "payer", 80, "UAH")
        self.assertEqual(service.qr_link_payment(self.db, "qr1", "p1"), "linked")
        self.assertEqual(service.qr_scan(self.db, "qr1")["status"], "pending")
        self.assertEqual(service.bank_webhook(self.db, "p1", "hook1", "confirmed"), "confirmed")
        self.assertEqual(service.qr_scan(self.db, "qr1")["status"], "confirmed")
        self.assertEqual(service.bank_webhook(self.db, "p1", "hook1", "confirmed"), "already_confirmed")
        self.assertEqual(ledger_db.balance(self.db, "payer"), 1000)
        self.check()

    def test_qr_tamper_blocks_scan_link_and_webhook(self):
        service.qr_create(self.db, "qr1", "payer", 1, "UAH")
        service.mock_payment(self.db, "p1", "inbound", "payer", 1, "UAH")
        service.qr_link_payment(self.db, "qr1", "p1")
        original = self.db.execute("SELECT payload FROM qr_intents").fetchone()[0]
        for value in ("true", "1.0", "2", '2,"amount_minor":1'):
            with self.subTest(value=value):
                with self.db:
                    self.db.execute("UPDATE qr_intents SET payload=?",
                                    (original.replace('"amount_minor":1', '"amount_minor":'+value),))
                before = list(self.db.iterdump())
                with self.assertRaises(ValueError):
                    service.qr_scan(self.db, "qr1")
                with self.assertRaises(ValueError):
                    service.qr_link_payment(self.db, "qr1", "p1")
                with self.assertRaises(ValueError):
                    service.bank_webhook(self.db, "p1", "hook1", "confirmed")
                self.assertEqual(service.reconcile_bank(self.db)["status"], "mismatch")
                self.assertEqual(independent.verify(self.path)["status"], "failed")
                self.assertEqual(list(self.db.iterdump()), before)

    def test_linked_payment_changed_before_confirmation(self):
        service.qr_create(self.db, "qr1", "payer", 12, "UAH")
        service.mock_payment(self.db, "p1", "inbound", "payer", 12, "UAH")
        service.qr_link_payment(self.db, "qr1", "p1")
        with self.db:
            self.db.execute("UPDATE bank_mock_payments SET amount_minor=13")
        with self.assertRaises(ValueError):
            service.bank_webhook(self.db, "p1", "hook", "confirmed")
        self.assertEqual(self.db.execute("SELECT status, webhook_id FROM bank_mock_payments").fetchone(),
                         ("pending", None))
        with self.db:
            self.db.execute("UPDATE bank_mock_payments SET amount_minor=12")
        self.assertEqual(service.bank_webhook(self.db, "p1", "hook", "confirmed"), "confirmed")
        self.assertEqual(service.qr_link_payment(self.db, "qr1", "p1"), "already_linked")
        self.check()

    def test_reconcile_orphan_confirmation_and_rejected_link(self):
        service.qr_create(self.db, "qr1", "payer", 1, "UAH")
        service.mock_payment(self.db, "p1", "inbound", "payer", 1, "UAH")
        service.bank_webhook(self.db, "p1", "hook", "rejected")
        for status, payment in (("confirmed", None), ("pending", "p1")):
            with self.subTest(status=status), self.db:
                self.db.execute("UPDATE qr_intents SET status=?,payment_id=?", (status, payment))
            self.assertEqual(service.reconcile_bank(self.db)["status"], "mismatch")
            self.assertEqual(independent.verify(self.path)["status"], "failed")
            with self.assertRaises(ValueError):
                service.qr_scan(self.db, "qr1")

    def test_independent_verifier_rejects_injected_escrow_corruption(self):
        self.reserve()
        self.db.execute("UPDATE escrow_holds SET status='released' WHERE hold_id='h1'")
        self.db.commit()
        outcome = independent.verify(self.path)
        self.assertEqual(outcome["status"], "failed")
        self.assertTrue(any("escrow" in e for e in outcome["errors"]))


    def test_rejected_qr_payment_can_retry(self):
        service.qr_create(self.db, "qr1", "payer", 80, "UAH")
        service.mock_payment(self.db, "p1", "inbound", "payer", 80, "UAH")
        self.assertEqual(service.qr_link_payment(self.db, "qr1", "p1"), "linked")
        self.assertEqual(service.bank_webhook(self.db, "p1", "reject1", "rejected"), "rejected")
        self.assertEqual(service.qr_scan(self.db, "qr1")["status"], "pending")
        self.assertIsNone(self.db.execute(
            "SELECT payment_id FROM qr_intents WHERE intent_id='qr1'").fetchone()[0])
        service.mock_payment(self.db, "p2", "inbound", "payer", 80, "UAH")
        self.assertEqual(service.qr_link_payment(self.db, "qr1", "p2"), "linked")
        self.assertEqual(service.bank_webhook(self.db, "p2", "confirm2", "confirmed"), "confirmed")
        self.assertEqual(service.qr_scan(self.db, "qr1")["status"], "confirmed")
        self.check()

    def test_concurrent_holds_allow_one_debit_only(self):
        def reserve_once(label):
            with closing(ledger_db.connect(self.path)) as db:
                try:
                    return service.hold(db, label, "payer", "beneficiary", 700, 200, now=100)
                except ValueError as err:
                    return str(err)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(reserve_once, ("first", "second")))
        self.assertEqual(results.count("held"), 1)
        self.assertEqual(sum("insufficient" in item for item in results), 1)
        self.assertEqual(ledger_db.balance(self.db, "payer"), 300)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM escrow_holds").fetchone()[0], 1)
        self.check()

    def test_reinitialize_base_with_additive_contracts(self):
        ledger_db.initialize(self.db)
        service.initialize_contracts(self.db)
        self.check()


if __name__ == "__main__":
    unittest.main()
