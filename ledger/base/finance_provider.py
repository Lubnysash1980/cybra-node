"""Provider abstraction for the existing local ledger; not a bank API."""
from dataclasses import dataclass
from typing import Protocol
import tempfile
from pathlib import Path
import finance_gates
import finance_kill_switch
import ledger_db
import ledger_contracts

@dataclass(frozen=True)
class TransferReq:
    idempotency_key: str
    debit: str
    credit: str
    amount_minor: int
    currency: str = "UAH"

@dataclass(frozen=True)
class HoldReq:
    idempotency_key: str
    payer: str
    beneficiary: str
    amount_minor: int
    expires_at: int
    currency: str = "UAH"

class PaymentProvider(Protocol):
    def create_transfer(self, req: TransferReq) -> dict: ...
    def hold(self, req: HoldReq) -> dict: ...
    def capture(self, hold_id: str, caller: str) -> dict: ...
    def void(self, hold_id: str, caller: str) -> dict: ...
    def statement(self, from_epoch: int, to_epoch: int) -> list: ...

class SqliteProvider:
    """Private disposable WAL database; cannot open existing/live files."""
    def __init__(self):
        finance_gates.assert_sandbox_only()
        self._temp = tempfile.TemporaryDirectory(prefix="cybra-finance-sandbox-")
        try:
            self.db = ledger_db.connect(Path(self._temp.name) / "fixture.sqlite")
            try:
                ledger_contracts.initialize_contracts(self.db)
            except BaseException:
                self.db.close()
                raise
        except BaseException:
            self._temp.cleanup()
            raise

    def close(self):
        self.db.close()
        self._temp.cleanup()

    def _guard(self):
        finance_gates.assert_sandbox_only()

    def _uah(self, *accounts):
        finance_kill_switch.require_mutation('sqlite.mutation')
        self._guard()
        for account in accounts:
            row = self.db.execute("SELECT currency FROM accounts WHERE account_id=?", (account,)).fetchone()
            if row != ("UAH",):
                raise ValueError("UAH sandbox account required")

    @staticmethod
    def _receipt(status):
        return {"status": status, "mode": "sandbox", "financial_posting": False}

    def create_transfer(self, req):
        self._uah(req.debit, req.credit)
        if req.currency != "UAH":
            raise ValueError("UAH only")
        return self._receipt(ledger_db.transfer(self.db, req.idempotency_key, req.debit, req.credit, req.amount_minor))

    def hold(self, req):
        self._uah(req.payer, req.beneficiary)
        if req.currency != "UAH":
            raise ValueError("UAH only")
        return self._receipt(ledger_contracts.hold(self.db, req.idempotency_key, req.payer, req.beneficiary, req.amount_minor, req.expires_at))

    def capture(self, hold_id, caller):
        self._uah(caller)
        return self._receipt(ledger_contracts.release(self.db, hold_id, caller))

    def void(self, hold_id, caller):
        self._uah(caller)
        return self._receipt(ledger_contracts.refund(self.db, hold_id, caller))

    def statement(self, from_epoch, to_epoch):
        self._guard()
        if type(from_epoch) is not int or type(to_epoch) is not int or not 0 <= from_epoch < to_epoch:
            raise ValueError("invalid statement interval")
        # Local mock tables have no authoritative settlement timestamps.
        # Do not pretend they are a PSP statement.
        raise NotImplementedError("independent PSP statement adapter not installed")

def get_provider():
    finance_gates.assert_sandbox_only()
    return SqliteProvider()
