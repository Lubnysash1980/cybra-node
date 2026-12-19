"""Offline incoming bank fixtures only. No connection, account credit or payout."""
import re
import sqlite3
from contextlib import closing


def ref(value):
    if not isinstance(value, str) or not re.fullmatch(r"TEST-[A-Za-z0-9._-]{1,70}", value):
        raise ValueError("synthetic reference required")
    return value


class IncomingHolds:
    """Use a separate sandbox database. Keys are receiving account + bank entry ID."""

    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS incoming_fixture(
                account TEXT NOT NULL, entry TEXT NOT NULL, sender_bank TEXT NOT NULL,
                amount_minor INTEGER NOT NULL CHECK(amount_minor>0), currency TEXT NOT NULL,
                received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                destination TEXT, assigned_at TEXT,
                state TEXT NOT NULL DEFAULT 'HELD' CHECK(state='HELD'),
                PRIMARY KEY(account,entry))""")

    def receive(self, account, entry, sender_bank, amount_minor, currency, *, confirmed=False):
        if confirmed is not True:
            raise ValueError("unconfirmed fixture")
        if type(amount_minor) is not int or not 0 < amount_minor <= 2**63-1:
            raise ValueError("positive integer minor units required")
        if not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency):
            raise ValueError("invalid currency format")
        key = ref(account), ref(entry)
        details = ref(sender_bank), amount_minor, currency
        with closing(sqlite3.connect(self.path)) as db, db:
            inserted = db.execute("""INSERT INTO incoming_fixture
                (account,entry,sender_bank,amount_minor,currency) VALUES(?,?,?,?,?)
                ON CONFLICT(account,entry) DO NOTHING""", key + details)
            saved = db.execute("""SELECT sender_bank,amount_minor,currency
                FROM incoming_fixture WHERE account=? AND entry=?""", key).fetchone()
            if saved != details:
                raise ValueError("conflicting bank entry")
            return inserted.rowcount == 1

    def assign(self, account, entry, destination):
        key = ref(account), ref(entry)
        if ref(destination) == account:
            raise ValueError("separate destination required")
        with closing(sqlite3.connect(self.path)) as db, db:
            row = db.execute("""UPDATE incoming_fixture SET destination=?,
                assigned_at=CURRENT_TIMESTAMP WHERE account=? AND entry=?
                AND destination IS NULL AND state='HELD'""", (destination,) + key)
            if row.rowcount != 1:
                raise ValueError("missing or already assigned")

    def read(self, account, entry):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM incoming_fixture WHERE account=? AND entry=?",
                             (ref(account), ref(entry))).fetchone()
            if row is None:
                raise KeyError("unknown bank entry")
            return dict(row)


def compare_quotes(book, account, entry, target, providers, *, now):
    """Synthetic only. Ratio in target minor units per source minor unit.
    Fees in target minor units. No account identifiers leave the book.
    """
    row = book.read(account, entry)
    source, amount = row["currency"], row["amount_minor"]
    if (row["state"] != "HELD" or target == source or not isinstance(target, str)
            or not re.fullmatch("[A-Z]{3}", target) or type(now) is not int or now < 0):
        raise ValueError("invalid preview")
    results = []
    seen = set()
    for provider in providers:
        name = ref(provider.name)
        if name in seen:
            raise ValueError("duplicate provider")
        seen.add(name)
        quote = provider.preview(source, target, amount)
        if (quote["source"], quote["target"], quote["amount"]) != (source, target, amount):
            raise ValueError("wrong quote")
        num, den, fee, expiry = (quote[k] for k in ("num", "den", "fee", "expiry"))
        if (any(type(x) is not int or not 0 <= x <= 2**63-1
                for x in (quote["amount"], num, den, fee, expiry))
                or not num or not den or expiry <= now):
            raise ValueError("invalid or stale quote")
        net = amount * num // den - fee
        if not 0 < net <= 2**63-1:
            raise ValueError("invalid net")
        results.append(dict(provider=name, source=source, target=target, amount=amount,
                            num=num, den=den, fee=fee, net=net, expiry=expiry))
    return sorted(results, key=lambda item: (-item["net"], item["provider"]))
