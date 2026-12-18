"""Fail-closed UAH foundation. No live adapter is installed."""
import os

GATES = {
    "G1": "merchant agreement and permitted business model",
    "G2": "applicable KYC/AML and authorization",
    "G3": "production secret provisioning",
    "G4": "provider idempotency and recovery of uncertain requests",
    "G5": "independent PSP settlement and double-entry reconciliation",
    "G6": "authorized hold/capture/void/refund end-to-end",
    "G7": "approved risk limits and fraud checks",
    "G8": "kill switch, alerts, on-call, recovery and approval",
}
# Evidence cannot be supplied by request parameters or environment flags.
FINANCE_UAH_LIVE = False
FINANCE_BSC_LIVE = False
LIVE_ADAPTER_IMPLEMENTED = False

def assert_sandbox_only(env=None):
    env = os.environ if env is None else env
    for name in ("FINANCE_UAH_LIVE", "FINANCE_BSC_LIVE"):
        if env.get(name, "false") != "false":
            raise RuntimeError(f"{name} blocked: live gates not implemented")
    if FINANCE_UAH_LIVE is not False or FINANCE_BSC_LIVE is not False or LIVE_ADAPTER_IMPLEMENTED is not False:
        raise RuntimeError("unreviewed adapter promotion")
    return {"mode": "sandbox", "financial_posting": False,
            "live_gates": {key: "OPEN" for key in GATES}}

def assert_live_allowed(operation=None):
    # Readiness prerequisite only; never a transaction permission.
    from finance_live_controller import require_live
    return require_live(operation)


def authorize_live_transaction(operation, request_bytes, authorization, risk_approval):
    """Mandatory future UAH transaction boundary; no network or fallback."""
    from finance_transaction_guard import authorize
    return authorize(operation, request_bytes, authorization, risk_approval)
