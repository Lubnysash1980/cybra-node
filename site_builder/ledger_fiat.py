"""CYBRA Ledger fiat amount validation; no custody or transfer execution."""
from decimal import Decimal, InvalidOperation

FIAT_MINOR_UNITS = {"UAH": 2, "USD": 2, "EUR": 2, "CHF": 2, "JPY": 0, "GBP": 2, "PLN": 2, "CAD": 2}
ALLOWED_OPERATIONS = ("balance", "hold", "release", "transfer")

def parse_fiat_amount(currency, amount):
    if not isinstance(currency, str) or currency not in FIAT_MINOR_UNITS:
        raise ValueError("Unsupported fiat currency")
    if not isinstance(amount, str) or not amount or amount.strip() != amount:
        raise ValueError("Amount must be a canonical decimal string")
    if not all(ch in "0123456789." for ch in amount) or amount.count(".") > 1:
        raise ValueError("Invalid decimal syntax")
    parts = amount.split(".")
    if not parts[0] or (len(parts) == 2 and not parts[1]):
        raise ValueError("Invalid decimal syntax")
    if len(parts) == 2 and len(parts[1]) > FIAT_MINOR_UNITS[currency]:
        raise ValueError("Excess precision for currency")
    if len(parts[0]) > 18:
        raise ValueError("Amount too large")
    try:
        value = Decimal(amount)
    except InvalidOperation as exc:
        raise ValueError("Invalid amount") from exc
    if not value.is_finite() or value <= 0:
        raise ValueError("Amount must be positive")
    return {"currency": currency, "minor_units": FIAT_MINOR_UNITS[currency],
            "minor_amount": int(value * (10 ** FIAT_MINOR_UNITS[currency]))}

def fiat_operation_status(operation, currency, amount, *, provider_evidence=None):
    if operation not in ALLOWED_OPERATIONS:
        raise ValueError("Unsupported operation")
    parsed = parse_fiat_amount(currency, amount)
    # Evidence of a provider is not permission to execute a transfer.
    # Live banking integration requires authorization and server-side verification.
    return {"operation": operation, **parsed, "state": "unavailable",
            "executable": False, "reason": "No authorized live banking adapter"}
