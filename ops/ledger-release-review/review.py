"""Read-only, synthetic Ledger/Pool evidence review. Never an authorization."""
import hashlib
import json
import re

RAILS = {
    "UAH_HOLD": ("UAH", 0, "BANK_HOLD"),
    "BSC_TOKEN": ("CYBRA", 97, "TOKEN_RESERVE"),
    "POOL_PSP": ("UAH", 0, "SEGREGATED_PSP"),
}
GATES = (
    "legal_provider_scope", "provider_sandbox", "device_address_on_screen",
    "device_clear_signing", "independent_finality", "segregated_asset_reconciliation",
    "per_transaction_consent", "replay_and_limits", "isolated_recovery",
    "incident_stop", "independent_review", "exact_release_deployment",
)
FIELDS = {"rail", "reference", "asset", "chain_id", "amount_minor", "recipient_ref",
          "kind", "state", "evidence_ref"}
SCOPE = {"schema", "head", "synthetic", "intent", "provider_observation"}

def strict_json(raw):
    def unique(pairs):
        obj = {}
        for k, v in pairs:
            if k in obj:
                raise ValueError("duplicate key")
            obj[k] = v
        return obj
    if not isinstance(raw, bytes) or not 0 < len(raw) <= 16384:
        raise ValueError("bounded JSON bytes required")
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite")))

def exact(value, fields):
    if type(value) is not dict or set(value) != fields:
        raise ValueError("invalid fields")

def fixture_ref(value):
    if type(value) is not str or not re.fullmatch(r"TEST-[A-Za-z0-9._-]{1,70}", value):
        raise ValueError("synthetic reference required")
    return value

def record(value, observation):
    exact(value, FIELDS)
    rail = value["rail"]
    if type(rail) is not str or rail not in RAILS:
        raise ValueError("unknown rail")
    asset, chain, kind = RAILS[rail]
    if (value["asset"] != asset or type(value["chain_id"]) is not int
            or value["chain_id"] != chain or value["kind"] != kind):
        raise ValueError("wrong rail, asset or chain")
    if type(value["amount_minor"]) is not int or not 0 < value["amount_minor"] <= 2**63-1:
        raise ValueError("invalid amount")
    for key in ("reference", "recipient_ref", "evidence_ref"):
        fixture_ref(value[key])
    states = {"HELD", "PENDING", "UNKNOWN", "REVERSED"} if observation else {"HELD"}
    if type(value["state"]) is not str or value["state"] not in states:
        raise ValueError("invalid state")

def review(raw, expected_head):
    if type(expected_head) is not str or not re.fullmatch(r"[a-f0-9]{40}", expected_head) or expected_head == "0"*40:
        raise ValueError("invalid release")
    doc = strict_json(raw)
    exact(doc, SCOPE)
    if (type(doc["schema"]) is not int or doc["schema"] != 1
            or doc["head"] != expected_head or doc["synthetic"] is not True):
        raise ValueError("exact synthetic release required")
    intent, observed = doc["intent"], doc["provider_observation"]
    record(intent, False)
    record(observed, True)
    if intent["evidence_ref"] == observed["evidence_ref"]:
        raise ValueError("separate fixture sources required")
    fields = ("rail", "reference", "asset", "chain_id", "amount_minor", "recipient_ref", "kind")
    differences = [key for key in fields if intent[key] != observed[key]]
    if differences:
        result = "MISMATCH"
    elif observed["state"] != "HELD":
        result = "RECONCILIATION_REQUIRED"
    else:
        result = "FIXTURE_MATCH_ONLY"
    return {
        "schema": 1, "kind": "cybra_ledger_release_advisory", "head": expected_head,
        "synthetic": True, "input_sha256": hashlib.sha256(raw).hexdigest(),
        "comparison": result, "different_fields": differences,
        "live_gates": {gate: "UNVERIFIED" for gate in GATES},
        "ai_advisory_only": True, "hardware_verified": False,
        "provider_contacted": False, "custody_verified": False,
        "financial_posting": False, "transaction_authorized": False,
        "runtime_dispatch": False, "production_ready": False,
    }
