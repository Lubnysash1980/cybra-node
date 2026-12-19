"""Independent comparison of normalized synthetic statement rows.
No balance mutations. Production transport and settlement normalization pending.
"""
def _index(rows):
    result = {}
    for row in rows:
        if set(row) != {"transaction_id", "amount_minor", "currency", "status"}:
            raise ValueError("invalid row shape")
        key = row["transaction_id"]
        if not isinstance(key, str) or not key or len(key)>128 or key in result:
            raise ValueError("missing or duplicate transaction ID")
        if type(row["amount_minor"]) is not int or row["amount_minor"] == 0 or row["currency"] != "UAH":
            raise ValueError("invalid UAH minor units")
        if row["status"] not in ("settled", "refunded", "chargeback"):
            raise ValueError("unrecognized settlement status")
        result[key] = (row["amount_minor"], row["currency"], row["status"])
    return result

def diff_statements(ledger_rows, statement_rows):
    ledger, psp = _index(ledger_rows), _index(statement_rows)
    missing = sorted(ledger.keys() - psp.keys())
    extra = sorted(psp.keys() - ledger.keys())
    mismatch = sorted(k for k in ledger.keys() & psp.keys() if ledger[k] != psp[k])
    return {"status": "RECON_DIFF" if missing or extra or mismatch else "matched",
            "missing": missing, "extra": extra, "mismatched": mismatch,
            "scope": "normalized_sandbox_rows", "financial_posting": False}
