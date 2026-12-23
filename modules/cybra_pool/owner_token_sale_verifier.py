"""Read-only independent checker of synthetic owner token sales.

No storage, network, keys, signing, settlement, or Ledger mutators. A PASS
only reconciles the supplied TEST fixture. It does not authenticate evidence
or authorize financial posting. Canonical scenario IDs remain unchanged.
"""
import re

MAX = 2**127 - 1
TOKEN_SCALE = 10**18

def _units(n, *, positive=False):
    if type(n) is not int or not (int(positive) <= n <= MAX):
        raise ValueError("invalid synthetic integer")
    return n

def _ident(s):
    if type(s) is not str or not re.fullmatch(r"TEST-[A-Z0-9-]{1,48}", s):
        raise ValueError("TEST reference required")
    return s

def _schema(row, fields):
    if type(row) is not dict or set(row) != set(fields.split()):
        raise ValueError("unknown or missing field")

def verify_fixture(offer, events):
    _schema(offer, "offer_id owner_asset price_atomic initial_hot initial_cold expires_at revision")
    _ident(offer["offer_id"])
    _ident(offer["owner_asset"])
    price = _units(offer["price_atomic"], positive=True)
    hot = _units(offer["initial_hot"])
    cold = _units(offer["initial_cold"])
    total = _units(hot + cold)
    expiry = _units(offer["expires_at"], positive=True)
    revision = _units(offer["revision"], positive=True)
    if type(events) is not list or len(events) > 1000:
        raise ValueError("bounded synthetic event list required")
    allocated = proceeds = 0
    seen_orders, seen_proofs = set(), set()
    for row in events:
        _schema(row, "order_id proof_id offer_id owner_asset revision timestamp consent agreed consideration remainder allocated_tokens extra_fee customer_delta")
        order, proof = _ident(row["order_id"]), _ident(row["proof_id"])
        if order == proof or order in seen_orders or proof in seen_proofs or order in seen_proofs or proof in seen_orders:
            raise ValueError("duplicate or non-independent synthetic reference")
        if (row["offer_id"] != offer["offer_id"] or row["owner_asset"] != offer["owner_asset"]
                or _units(row["revision"], positive=True) != revision
                or _units(row["timestamp"], positive=True) >= expiry
                or row["consent"] is not True):
            raise ValueError("unbound, expired or unconsented sale")
        agreed = _units(row["agreed"], positive=True)
        expected_tokens = _units(agreed * TOKEN_SCALE // price, positive=True)
        expected_used = _units((expected_tokens * price + TOKEN_SCALE - 1) // TOKEN_SCALE, positive=True)
        expected_remainder = agreed - expected_used
        if (expected_remainder < 0 or _units(row["allocated_tokens"], positive=True) != expected_tokens
                or _units(row["consideration"], positive=True) != expected_used
                or _units(row["remainder"]) != expected_remainder
                or _units(row["extra_fee"]) != 0 or _units(row["customer_delta"]) != 0
                or hot < expected_tokens):
            raise ValueError("inconsistent sale, extra fee, principal movement or insufficient hot stock")
        hot -= expected_tokens
        allocated = _units(allocated + expected_tokens)
        proceeds = _units(proceeds + expected_used)
        seen_orders.add(order); seen_proofs.add(proof)
    if hot + cold + allocated != total:
        raise ValueError("token conservation failure")
    return {"scope": "TEST_FIXTURE_ONLY", "sales": len(events), "hot": hot,
            "cold": cold, "buyer_allocated": allocated, "owner_asset": offer["owner_asset"],
            "owner_sale_proceeds": proceeds, "customer_principal_delta": 0,
            "evidence_authenticated": False, "financial_posting": False,
            "production_ready": False}
