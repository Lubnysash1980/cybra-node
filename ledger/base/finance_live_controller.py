"""Fail-closed UAH readiness controller. This release contains no live rail.

Only a reviewed deployment can install a trust policy and a real adapter.
A signed owner grant plus an explicit AUTO switch is conditional, not a
payment authorization. All evidence is checked again at the dispatch boundary.
"""
import argparse
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

import finance_gates as gates
import finance_kill_switch as kill

CHECKS = tuple(gates.GATES) + (
    "required_ci", "independent_review", "deployed_adapter", "runtime_health",
)
OPERATIONS = frozenset(("invoice", "hold", "capture", "void", "refund"))
EVIDENCE_TTL = 300
GRANT_TTL = 3600
HEX64 = re.compile(r"[0-9a-f]{64}")
HEX40 = re.compile(r"[0-9a-f]{40}")
HEX128 = re.compile(r"[0-9a-f]{128}")

@dataclass(frozen=True)
class ReleasePolicy:
    # Provision only by reviewed deployment code, not env, CLI or evidence.
    release_sha: str
    merchant_binding_sha256: str
    verifier_key: bytes
    owner_key: bytes
    operations: tuple
    transaction_key: bytes
    reservation_store_id: str

    def validate(self):
        if not HEX40.fullmatch(self.release_sha) or not HEX64.fullmatch(self.merchant_binding_sha256): raise ValueError("bad release binding")
        if any(type(k) is not bytes or len(k) != 32 for k in (self.verifier_key,self.owner_key,self.transaction_key)) or len({self.verifier_key,self.owner_key,self.transaction_key}) != 3: raise ValueError("three separate trust keys required")
        if not HEX64.fullmatch(self.reservation_store_id): raise ValueError("reservation store identity required")
        if type(self.operations) is not tuple or not self.operations or len(set(self.operations)) != len(self.operations) or not set(self.operations) <= OPERATIONS: raise ValueError("unapproved scope")

# Intentionally unprovisioned. Never accept a supplied trust anchor at runtime.
APPROVED_RELEASE = None

def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",",":"), ensure_ascii=True, allow_nan=False).encode("ascii")

def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result: raise ValueError("duplicate field")
        result[key] = value
    return result

def _read(path):
    return json.loads(kill.read_private(path), object_pairs_hook=_strict_object,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid constant")))

def _exact(obj, keys):
    if type(obj) is not dict or set(obj) != set(keys): raise ValueError("unexpected fields")

def _now_window(p, now, ttl):
    a,b=p["issued_at"],p["expires_at"]
    if type(a) is not int or type(b) is not int or not 0 < a <= now < b or b-a > ttl:
        raise ValueError("expired or invalid authorization")

def _signed(path, key, domain, fields):
    envelope = _read(path)
    _exact(envelope, ("payload","signature"))
    p,sig=envelope["payload"],envelope["signature"]
    _exact(p,fields)
    if type(sig) is not str or not HEX128.fullmatch(sig): raise ValueError("invalid signature format")
    Ed25519PublicKey.from_public_bytes(key).verify(bytes.fromhex(sig),domain+b"\0"+_canonical(p))
    return p,hashlib.sha256(_canonical(envelope)).hexdigest()

def _binding(p, policy, epoch):
    if (type(p["schema"]) is not int or p["schema"] != 1 or p["rail"] != "UAH"
        or p["provider"] != "monobank-acquiring" or p["release_sha"] != policy.release_sha
        or p["merchant_binding_sha256"] != policy.merchant_binding_sha256 or p["epoch"] != epoch
        or p["operations"] != list(policy.operations)):
        raise ValueError("binding mismatch")

_COMMON=("schema","rail","provider","release_sha","merchant_binding_sha256","epoch","operations","issued_at","expires_at")

def _epoch(root):
    value = _read(root/"LIVE_EPOCH")
    _exact(value,("epoch",))
    if type(value["epoch"]) is not str or not HEX64.fullmatch(value["epoch"]): raise ValueError("invalid epoch")
    return value["epoch"]

def _grant(root,policy,epoch,now):
    p,digest=_signed(root/"live-owner-grant.json",policy.owner_key,b"cybra.live.owner.v1",_COMMON+("intent",))
    _binding(p,policy,epoch); _now_window(p,now,GRANT_TTL)
    if p["intent"] != "AUTO_WHEN_ALL_READY": raise ValueError("owner intent required")
    return digest

def _readiness(root,policy,epoch,now):
    p,_=_signed(root/"live-readiness.json",policy.verifier_key,b"cybra.live.readiness.v1",_COMMON+("checks",))
    _binding(p,policy,epoch); _now_window(p,now,EVIDENCE_TTL)
    _exact(p["checks"],CHECKS)
    result={}
    for name, row in p["checks"].items():
        _exact(row,("status","evidence_sha256"))
        if (row["status"] not in ("PASS","BLOCKED") or type(row["evidence_sha256"]) is not str
            or not HEX64.fullmatch(row["evidence_sha256"]) or row["evidence_sha256"] == "0"*64):
            raise ValueError("invalid evidence reference")
        result[name] = row["status"] == "PASS"
    return result

def _policy():
    if APPROVED_RELEASE is None and gates.LIVE_ADAPTER_IMPLEMENTED is False:
        # Real runtime uses fixed private configuration plus signed deployment.
        # Missing any part fails closed; old explicit fixture policy stays isolated.
        from finance_live_deployment import load_live_policy
        return load_live_policy()
    if type(APPROVED_RELEASE) is not ReleasePolicy or gates.LIVE_ADAPTER_IMPLEMENTED is not True:
        raise RuntimeError("reviewed live adapter and trust policy not installed")
    try:
        APPROVED_RELEASE.validate()
    except Exception:
        raise RuntimeError("invalid reviewed release policy") from None
    return APPROVED_RELEASE

def _state(control, now):
    # Internal helper only; public entrypoints always use the actual clock/root.
    result={"mode":"OFF","requested":"OFF","ready":False,"live_allowed":False,
            "financial_posting":False,"transaction_authorized":False,"transaction_protection":"REQUIRED","rail":"UAH","bsc_live":False,
            "checks":{k:False for k in CHECKS},"passed":0,"total":len(CHECKS),
            "percent":0,"blockers":[]}
    def block(reason): result["blockers"].append(reason)
    if control.status()["active"]: block("KILL_SWITCH")
    if os.environ.get("FINANCE_BSC_LIVE","false") != "false": block("BSC_NOT_SUPPORTED")
    if os.environ.get("FINANCE_UAH_LIVE","false") != "false": block("RAW_LIVE_FLAG_NOT_AUTHORITY")
    try:
        policy=_policy()
    except Exception:
        block("LIVE_ADAPTER_OR_TRUST_POLICY_MISSING"); return result
    try:
        root=kill.private_dir(control.root); epoch=_epoch(root)
        result["epoch"]=epoch
    except Exception:
        block("EPOCH_MISSING_OR_INVALID"); return result
    try:
        from finance_transaction_guard import _store
        _store(root,policy)
    except Exception:
        block("TRANSACTION_STORE_MISSING_OR_INVALID")
    try:
        checks=_readiness(root,policy,epoch,now)
        result["checks"]=checks
        result["passed"]=sum(checks.values())
        result["percent"]=100*result["passed"]//len(CHECKS)
        if not all(checks.values()): block("READINESS_INCOMPLETE")
    except Exception:
        block("READINESS_MISSING_INVALID_OR_STALE")
    try:
        digest=_grant(root,policy,epoch,now)
        arm=_read(root/"LIVE_AUTO"); _exact(arm,("epoch","grant_sha256"))
        if arm != {"epoch":epoch,"grant_sha256":digest}: raise ValueError("switch not armed for grant")
        result["requested"]="AUTO"; result["mode"]="AUTO"
    except Exception:
        block("OWNER_AUTO_SWITCH_OFF_OR_INVALID")
    # 100% signed evidence is necessary, but is NOT itself permission.
    result["ready"]=(result["passed"]==len(CHECKS)
                     and not any(x!="OWNER_AUTO_SWITCH_OFF_OR_INVALID" for x in result["blockers"]))
    if result["ready"] and result["requested"]=="AUTO" and not result["blockers"]:
        result["mode"]="LIVE"; result["live_allowed"]=True
    return result

def status():
    """Read actual state; never takes caller-supplied percentage or trust."""
    try:
        return _state(kill.KillSwitch(),int(time.time()))
    except Exception:
        return {"mode":"OFF","requested":"OFF","ready":False,"live_allowed":False,
                "financial_posting":False,"transaction_authorized":False,"transaction_protection":"REQUIRED","rail":"UAH","bsc_live":False,"checks":{k:False for k in CHECKS},
                "passed":0,"total":len(CHECKS),"percent":0,"blockers":["CONTROLLER_ERROR"]}

def disable():
    """Rotate authorization generation under the existing emergency lock."""
    control=kill.KillSwitch()
    with control.lock():
        epoch=kill.rotate_live_epoch(control.root)
        control.audit("live_controller.disable",epoch=epoch)
    return status()

def arm_auto():
    """Owner must already have a short-lived signed grant for the current epoch."""
    control=kill.KillSwitch()
    with control.lock():
        policy=_policy()
        if control.status()["active"]: raise RuntimeError("emergency stop active")
        if any(os.environ.get(n,"false")!="false" for n in ("FINANCE_UAH_LIVE","FINANCE_BSC_LIVE")): raise RuntimeError("raw live flags blocked")
        root=kill.private_dir(control.root); epoch=_epoch(root)
        digest=_grant(root,policy,epoch,int(time.time()))
        # Audit before arming; failure does not grant permission.
        control.audit("live_controller.arm_auto",epoch=epoch,grant_sha256=digest)
        kill.atomic_private_json(root/"LIVE_AUTO",{"epoch":epoch,"grant_sha256":digest})
    return status()

def require_live(operation):
    """Readiness prerequisite only. Not a dispatch permit.
    The separate transaction guard must authorize and reserve each operation.
    """
    policy=_policy()
    if type(operation) is not str or operation not in policy.operations:
        raise RuntimeError("operation not approved for live rail")
    control=kill.KillSwitch()
    # Serialize the authorization decision with explicit OFF and G8 writes.
    # Do not hold the lock across future network I/O.
    with control.lock():
        s=_state(control,int(time.time()))
        if not s["live_allowed"]:
            raise RuntimeError("UAH live blocked by readiness controller")
        control.require_mutation("live."+operation)
        control.audit("live_controller.authorization_check",epoch=s["epoch"],
                      release_sha=policy.release_sha,operation=operation,decision="allow")
        return s

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("command",choices=("status","disable","auto"))
    args=p.parse_args(argv)
    os.umask(0o077)
    try:
        result={"status":status,"disable":disable,"auto":arm_auto}[args.command]()
    except Exception:
        # No exceptions, paths, signatures or secrets printed to operator log.
        result=status()
        result["error"]="CONTROLLER_COMMAND_DENIED"
        print(json.dumps(result,sort_keys=True))
        return 2
    print(json.dumps(result,sort_keys=True))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
