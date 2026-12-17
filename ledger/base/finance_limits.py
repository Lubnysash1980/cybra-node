"""Atomic mock risk decision and conservative reservation; no payment dispatch."""
from dataclasses import dataclass
import re
import time
import finance_audit as audit
import finance_fraud as fraud
import finance_hub as hub
import finance_gates
import finance_kill_switch

IDENT=re.compile(r"[A-Za-z0-9_-]{1,128}")
MAX_MINOR=10**15

@dataclass(frozen=True)
class RiskRequest:
    account_id: str
    reference: str
    amount_minor: int

def valid(req):
    return (isinstance(req,RiskRequest) and isinstance(req.account_id,str)
            and isinstance(req.reference,str) and IDENT.fullmatch(req.account_id)
            and IDENT.fullmatch(req.reference) and type(req.amount_minor) is int
            and 0<req.amount_minor<=MAX_MINOR)

def evaluate(db,req,*,now=None):
    """Reserve authorized mock intents atomically. Replays never yield a new permit.
    All periods are rolling UTC durations, not calendar days/months.
    """
    finance_kill_switch.require_mutation('risk.check')
    finance_gates.assert_sandbox_only()
    now=int(time.time()) if now is None else now
    if not valid(req) or type(now) is not int or now<0:
        with db:
            audit.append(db,"risk.check","invalid","deny","INVALID_REQUEST")
        return {"decision":"deny","rule_code":"INVALID_REQUEST","dispatch_allowed":False}
    try:
        db.execute("BEGIN IMMEDIATE")
        existing=db.execute("SELECT account_id,amount,decision FROM risk_intents WHERE reference=?",(req.reference,)).fetchone()
        if existing:
            code="REPLAY_BLOCKED" if existing[:2]==(req.account_id,req.amount_minor) else "REFERENCE_CONFLICT"
            audit.append(db,"risk.check",req.reference,"deny",code,now=now)
            db.commit()
            return {"decision":"deny","rule_code":code,"dispatch_allowed":False}
        account=db.execute("SELECT created,blocked FROM risk_accounts WHERE account_id=?",(req.account_id,)).fetchone()
        config=db.execute("SELECT max_amount,daily_amount,monthly_amount,hourly_ops,daily_ops FROM risk_limits WHERE account_id=?",(req.account_id,)).fetchone()
        if account is None or config is None:
            decision,code="deny","NO_LIMITS_CONFIGURED"
        else:
            if any(type(v) is not int or v<=0 or v>MAX_MINOR for v in config) or not 0<=account[0]<=now:
                raise ValueError("invalid limits/account policy")
            # Include all allowed reservations, including unresolved payments.
            # No release of quota in this mock implementation.
            if db.execute("SELECT 1 FROM risk_intents WHERE account_id=? AND ts>?",(req.account_id,now)).fetchone():
                raise ValueError("clock regression")
            cap,daily,monthly,hour_ops,day_ops=config
            def usage(seconds):
                rows=db.execute("SELECT amount FROM risk_intents WHERE account_id=? AND decision='allow' AND ts>? AND ts<=?",(req.account_id,now-seconds,now)).fetchall()
                return len(rows),sum(r[0] for r in rows)
            dcount,dsum=usage(86400)
            _,msum=usage(30*86400)
            hcount,_=usage(3600)
            code=("AMOUNT_LIMIT" if req.amount_minor>cap else
                  "DAILY_LIMIT" if dsum+req.amount_minor>daily else
                  "MONTHLY_LIMIT" if msum+req.amount_minor>monthly else
                  "VELOCITY_LIMIT" if hcount+1>hour_ops or dcount+1>day_ops else None)
            decision,code=("deny",code) if code else fraud.evaluate(db,req,*account,now)
            db.execute("INSERT INTO risk_intents VALUES (?,?,?,?,?,?)",(req.reference,req.account_id,req.amount_minor,now,decision,code))
        audit.append(db,"risk.check",req.reference,decision,code,now=now)
        kind=("finance.limit.exceeded" if code.endswith("_LIMIT") else
              "finance.fraud.blocked" if code in ("BLACKLIST","ACCOUNT_BLOCKED") else
              "finance.fraud.review" if decision=="escalate" else None)
        if kind: hub.enqueue(db,kind,req.reference,now,req.reference)
        db.commit()
        return {"decision":decision,"rule_code":code,"dispatch_allowed":False}
    except Exception:
        db.rollback()
        # If audit itself is unavailable, propagate and no operation is allowed.
        with db:
            audit.append(db,"risk.check",req.reference,"deny","ENGINE_ERROR",now=now)
        return {"decision":"deny","rule_code":"ENGINE_ERROR","dispatch_allowed":False}
