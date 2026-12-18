"""Local mode switch plus independently provisioned signed deployment policy.

The switch is not a trust anchor. The separately installed deployment root is
a trust boundary, not generated here. Missing or invalid artifacts deny live.
"""
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit

import finance_kill_switch as kill
import finance_live_controller as live

PACKAGE_ROOT=Path(__file__).resolve().parents[2]
PROVIDER="monobank-acquiring"
MODES=("OFF","MOCK","LIVE")
SUPPORTED_OPERATIONS=frozenset(("invoice","hold"))
# Hash ecosystem binds the actual production entrypoints and original repair interfaces.
SOURCE_PATHS=(
    "ledger/base/finance_live_deployment.py","ledger/base/finance_runtime.py",
    "ledger/base/finance_monobank_live.py","ledger/base/finance_live_controller.py",
    "ledger/base/finance_transaction_guard.py","ledger/base/finance_kill_switch.py",
    "ledger/base/finance_gates.py","ledger/base/finance_provider_preflight.py",
    "ledger/base/finance_provider.py","ledger/base/finance_audit.py",
    "ledger/base/finance_crypto.py","ledger/base/finance_secrets.py",
    "ledger/base/finance_limits.py","ledger/base/finance_fraud.py",
    "ledger/base/finance_recon.py","ledger/base/finance_daily_recon.py",
    "ledger/base/finance_recovery.py","ledger/base/finance_smart_dump.py",
    "ledger/base/ledger_db.py","ledger/base/ledger_contracts.py",
    "ledger/base/verify_autofix.py","modules/module_500_neuro/evo_cycle.py",
    "modules/smart_dump/binary_fix_recovery.py","modules/smart_dump/smart_dump.py",
    "modules/smart_dump/test_ledger_recovery_e2e.py",
)
ARTIFACTS=("parliament-receipt.json","neuro-recovery.json","ci-receipt.json")
FIELDS=("schema","rail","provider","release_sha","merchant_binding_sha256",
        "verifier_key","owner_key","transaction_key","reservation_store_id",
        "operations","source_sha256","artifacts_sha256","token_sha256",
        "credential_provenance","redirect_url","webhook_url","issued_at","expires_at")

def config_root():
    return Path.home().resolve()/".config/cybra-finance"

def _hash(data): return hashlib.sha256(data).hexdigest()

def _hex(value): return type(value) is str and bool(live.HEX64.fullmatch(value)) and value!="0"*64

def _json(raw):
    return json.loads(raw,object_pairs_hook=live._strict_object,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid constant")))

def config():
    root=config_root()
    try:
        kill.private_dir(root)
        doc=live._read(root/"payments.json")
    except FileNotFoundError:
        return {"schema":1,"mode":"OFF","provider":PROVIDER}
    live._exact(doc,("schema","mode","provider"))
    if type(doc["schema"]) is not int or doc["schema"]!=1 or doc["mode"] not in MODES or doc["provider"]!=PROVIDER:
        raise RuntimeError("invalid payment config")
    return doc

def init_config():
    root=kill.private_dir(config_root(),create=True)
    path=root/"payments.json"
    if not path.exists():
        kill.exclusive_json(path,{"schema":1,"mode":"OFF","provider":PROVIDER})
    return config()

def _url(value):
    if type(value) is not str or not 0<len(value)<=512 or any(ord(c)<33 or ord(c)>126 for c in value):
        raise ValueError("invalid callback URL")
    p=urlsplit(value)
    if p.scheme!="https" or not p.hostname or p.username or p.password or p.fragment or p.port not in (None,443):
        raise ValueError("HTTPS callback required")
    return value

def _source_hashes():
    result={}
    for name in SOURCE_PATHS:
        p=PACKAGE_ROOT/name
        if p.resolve()!=p or not p.is_file():
            raise ValueError("missing or linked release source")
        raw=p.read_bytes()
        if len(raw)>4*1024*1024: raise ValueError("release source too large")
        result[name]=_hash(raw)
    return result

def _artifacts(root,p):
    live._exact(p["artifacts_sha256"],ARTIFACTS)
    out={}
    for name in ARTIFACTS:
        raw=kill.read_private(root/name,limit=1024*1024)
        if not _hex(p["artifacts_sha256"][name]) or _hash(raw)!=p["artifacts_sha256"][name]:
            raise ValueError("approval artifact hash mismatch")
        out[name]=_json(raw)
    review=out["parliament-receipt.json"]
    if (review.get("head")!=p["release_sha"] or review.get("mode")!="review-only"
        or review.get("all_judges_approve") is not True
        or any(review.get(k) is not False for k in ("executed_proposal","rollback","financial_posting","production_ready"))):
        raise ValueError("missing exact static Parliament review")
    neuro=out["neuro-recovery.json"]
    if (neuro.get("head")!=p["release_sha"] or neuro.get("status")!="verified_sandbox_only"
        or neuro.get("scope")!="fixture_only" or neuro.get("live_repair")!="blocked"
        or type(neuro.get("regression_tests")) is not int or neuro["regression_tests"]<4):
        raise ValueError("missing exact isolated NEURO/Binary Fix verification")
    ci=out["ci-receipt.json"]
    if (ci.get("head")!=p["release_sha"] or ci.get("required_checks_enforced") is not True
        or ci.get("all_required_checks_passed") is not True or ci.get("independent_review_approved") is not True):
        raise ValueError("missing signed deployment CI/review evidence")
    # The independent release signer must validate these artifacts externally;
    # the static judge votes alone grant no production permission.

def load_deployment():
    if config()["mode"]!="LIVE": raise RuntimeError("LIVE not requested")
    root=kill.private_dir(config_root()/"deployment")
    # Fixed, separately provisioned trusted root; never a mode-file field, env,
    # CLI argument, auto-generated fixture or key supplied in release.json.
    anchor=kill.read_private(root/"deployment-root.pub",limit=32)
    if len(anchor)!=32: raise ValueError("trusted deployment root required")
    p,_=live._signed(root/"release.json",anchor,b"cybra.finance.deployment.v1",FIELDS)
    live._now_window(p,int(time.time()),86400)
    if (type(p["schema"]) is not int or p["schema"]!=1 or p["rail"]!="UAH" or p["provider"]!=PROVIDER
        or p["credential_provenance"]!="PRODUCTION_PROVIDER_APPROVED" or not _hex(p["token_sha256"])):
        raise ValueError("approved production deployment required")
    if type(p["operations"]) is not list or not set(p["operations"])<=SUPPORTED_OPERATIONS:
        raise ValueError("only acquiring invoice/hold enabled in this adapter")
    keys=[bytes.fromhex(p[name]) for name in ("verifier_key","owner_key","transaction_key")]
    if anchor in keys:raise ValueError("separate deployment authority required")
    policy=live.ReleasePolicy(p["release_sha"],p["merchant_binding_sha256"],keys[0],keys[1],
        tuple(p["operations"]),keys[2],p["reservation_store_id"])
    policy.validate()
    if p["source_sha256"]!=_source_hashes(): raise ValueError("release hash ecosystem mismatch")
    _url(p["redirect_url"]);_url(p["webhook_url"]);_artifacts(root,p)
    # Verify pinned token availability without revealing it to the status caller.
    # Actual credential provisioning is a production G3 requirement.
    _credential(root,p)
    return policy,p

def _credential(root,p):
    raw=kill.read_private(root/"monobank.token",limit=512)
    if not raw or not re.fullmatch(rb"[!-~]{1,512}",raw) or raw==b"CYBRA_MOCK_ONLY" or _hash(raw)!=p["token_sha256"]:
        raise ValueError("approved credential unavailable")
    return raw.decode("ascii")

def credential_for(p):
    return _credential(kill.private_dir(config_root()/"deployment"),p)

def load_live_policy():
    return load_deployment()[0]
