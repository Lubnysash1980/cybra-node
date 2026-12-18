"""Always-required authorization for UAH acquiring dispatch.

No signer provisioning, Ledger settlement, or automatic retries.
A reservation is consumed before any transport call. An ambiguous or
interrupted reservation is never permission to retry. Existing mock paths
are explicitly synthetic and cannot satisfy this production boundary.
"""
import hashlib
import json
import re
import time
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

import finance_live_controller as live
import finance_kill_switch as kill

INTENT_TTL = 120
RISK_TTL = 60
MAX_REQUEST = 32768
ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
RISK_CHECKS = ("payer_authorized","limits_reserved","blacklist_clear","fraud_clear",
               "beneficiary_verified","operation_authorized")
BINDING = ("schema","rail","provider","release_sha","merchant_binding_sha256",
           "epoch","reservation_store_id","operation","issued_at","expires_at")
COMMAND_FIELDS=("operation","reference","amount_minor","currency","payer_sha256","beneficiary_sha256","provider_request_sha256")
INTENT_FIELDS = BINDING + ("reference","idempotency_key","amount_minor","currency",
                            "payer_sha256","beneficiary_sha256","request_sha256")
RISK_FIELDS = BINDING + ("intent_sha256","decision","checks","risk_evidence_sha256")

class TransactionDenied(RuntimeError):
    """Fixed redacted error. Never include signed payload or payment details."""

def _hex(value):
    return type(value) is str and bool(live.HEX64.fullmatch(value)) and value!="0"*64

def _digest(value):
    return hashlib.sha256(value).hexdigest()

def _envelope(raw, key, domain, fields):
    if type(raw) is not bytes or not 0<len(raw)<=65536:
        raise ValueError("signed envelope required")
    obj=json.loads(raw.decode("utf-8"), object_pairs_hook=live._strict_object,
                   parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid constant")))
    live._exact(obj,("payload","signature"))
    p,sig=obj["payload"],obj["signature"]
    live._exact(p,fields)
    if type(sig) is not str or not live.HEX128.fullmatch(sig):
        raise ValueError("signature required")
    Ed25519PublicKey.from_public_bytes(key).verify(bytes.fromhex(sig),domain+b"\0"+live._canonical(p))
    return p,_digest(live._canonical(p))

def _binding(p,policy,epoch,operation,now,ttl):
    if (type(p["schema"]) is not int or p["schema"]!=1 or p["rail"]!="UAH"
        or p["provider"]!="monobank-acquiring" or p["release_sha"]!=policy.release_sha
        or p["merchant_binding_sha256"]!=policy.merchant_binding_sha256
        or p["epoch"]!=epoch or p["reservation_store_id"]!=policy.reservation_store_id
        or p["operation"]!=operation):
        raise ValueError("binding mismatch")
    live._now_window(p,now,ttl)

def reservation_id(merchant,operation,reference):
    """Stable scope across grant/epoch/release rotation; no caller-picked replay key."""
    if not _hex(merchant) or operation not in live.OPERATIONS or type(reference) is not str or not ID.fullmatch(reference):
        raise ValueError("invalid transaction identity")
    family="create" if operation in ("invoice","hold") else operation
    return _digest(b"cybra.live.reservation.v1\0"+live._canonical([merchant,family,reference]))

def _store(root,policy):
    # No automatic create/reset, even when a directory is missing after a crash.
    root=kill.private_dir(root)
    directory=kill.private_dir(root/"live-tx-reservations")
    identity=live._read(directory/"identity.json")
    live._exact(identity,("schema","reservation_store_id","merchant_binding_sha256"))
    if (type(identity["schema"]) is not int or identity["schema"]!=1
        or identity["reservation_store_id"]!=policy.reservation_store_id
        or identity["merchant_binding_sha256"]!=policy.merchant_binding_sha256):
        raise ValueError("reservation store not provisioned for this merchant")
    return directory

def _authorize(operation,request_bytes,authorization,risk_approval,*,dispatch=None):
    policy=live._policy()
    if type(operation) is not str or operation not in policy.operations:
        raise ValueError("operation denied")
    if type(request_bytes) is not bytes or not 0<len(request_bytes)<=MAX_REQUEST:
        raise ValueError("exact serialized request command required")
    command=json.loads(request_bytes.decode("utf-8"),object_pairs_hook=live._strict_object,
                       parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid constant")))
    live._exact(command,COMMAND_FIELDS)
    if live._canonical(command)!=request_bytes or not _hex(command["provider_request_sha256"]):
        raise ValueError("canonical command and exact provider request digest required")
    control=kill.KillSwitch()
    with control.lock():
        now=int(time.time())
        state=live._state(control,now)
        if not state["live_allowed"]:
            raise ValueError("readiness denied")
        epoch=state["epoch"]
        intent,intent_sha=_envelope(authorization,policy.transaction_key,
                                   b"cybra.live.transaction.v1",INTENT_FIELDS)
        _binding(intent,policy,epoch,operation,now,INTENT_TTL)
        if (intent["currency"]!="UAH" or type(intent["amount_minor"]) is not int
            or not 0<intent["amount_minor"]<=10**15
            or not all(_hex(intent[k]) for k in ("payer_sha256","beneficiary_sha256","request_sha256"))
            or intent["request_sha256"]!=_digest(request_bytes)):
            raise ValueError("request or amount binding mismatch")
        # Independently compare semantics, not only the signed byte digest.
        if (type(command["amount_minor"]) is not int
            or any(command[k]!=intent[k] for k in COMMAND_FIELDS if k!="provider_request_sha256")):
            raise ValueError("command semantics differ from approved intent")
        key=reservation_id(policy.merchant_binding_sha256,operation,intent["reference"])
        if intent["idempotency_key"]!=key:
            raise ValueError("idempotency identity mismatch")
        risk,_=_envelope(risk_approval,policy.verifier_key,b"cybra.live.risk.v1",RISK_FIELDS)
        _binding(risk,policy,epoch,operation,now,RISK_TTL)
        live._exact(risk["checks"],RISK_CHECKS)
        if (risk["intent_sha256"]!=intent_sha or risk["decision"]!="ALLOW"
            or not all(x is True for x in risk["checks"].values())
            or not _hex(risk["risk_evidence_sha256"])
            or risk["issued_at"]<intent["issued_at"] or risk["expires_at"]>intent["expires_at"]):
            raise ValueError("transaction risk denied")
        directory=_store(control.root,policy)
        control.require_mutation("live.transaction."+operation)
        # Exclusive, durable one-time record. No deleting or reuse on error.
        # Even an empty file after an interrupted write blocks this identity.
        kill.exclusive_json(directory/(key+".json"),
            {"schema":1,"reservation_id":key,"intent_sha256":intent_sha,
             "request_sha256":intent["request_sha256"],
             "provider_request_sha256":command["provider_request_sha256"],
             "epoch":epoch,"release_sha":policy.release_sha,
             "risk_evidence_sha256":risk["risk_evidence_sha256"],
             "state":"RESERVED_NO_AUTOMATIC_RETRY","ts":now})
        # A failed audit consumes the reservation but never grants permission.
        control.audit("live_transaction.reserved",reservation_id=key,operation=operation,
                      intent_sha256=intent_sha,decision="allow")
        # Recheck freshness and emergency state after durable I/O, before approval.
        end=int(time.time())
        if end<now or not live._state(control,end)["live_allowed"]:
            raise ValueError("readiness changed")
        live._now_window(intent,end,INTENT_TTL)
        live._now_window(risk,end,RISK_TTL)
        if live._epoch(control.root)!=epoch:
            raise ValueError("epoch changed")
        control.require_mutation("live.transaction."+operation)
        receipt={"transaction_protection":"REQUIRED","transaction_authorized":True,
                "reservation_id":key,"provider_request_sha256":command["provider_request_sha256"],"state":"RESERVED_NO_AUTOMATIC_RETRY",
                "retry_allowed":False,"financial_posting":False}
        # Internal reviewed adapter only: transmit under the emergency lock,
        # never hold this lock while waiting for the response.
        if dispatch is not None: dispatch(receipt)
        return receipt

def authorize(operation,request_bytes,authorization,risk_approval):
    """No public argument can disable protection or provide a trust anchor.

    This validates an external attestation and durably reserves, but does not
    send the request. The reviewed live adapter uses the exact bytes and
    a guarded dispatch boundary; no permission for a stale/replayed receipt.
    """
    try:
        return _authorize(operation,request_bytes,authorization,risk_approval)
    except Exception:
        raise TransactionDenied("transaction blocked by mandatory protection") from None
