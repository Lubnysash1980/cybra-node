"""Four deterministic rules. Explicit configuration, no external data or ML."""
import json
import statistics

CODES={"BLACKLIST","NEW_ACCOUNT_LARGE","VELOCITY_BURST","AMOUNT_DEVIATION"}

def positive(value):
    if type(value) is not int or value<=0:
        raise ValueError("positive integer required")
    return value

def evaluate(db, req, created, blocked, now):
    rules={code:(enabled,json.loads(raw)) for code,enabled,raw in db.execute("SELECT code,enabled,params FROM risk_rules")}
    if set(rules)!=CODES:
        raise ValueError("all four rule policies must be explicitly configured")
    if blocked:
        return "deny","ACCOUNT_BLOCKED"
    # Blacklist is mandatory, cannot be disabled accidentally.
    if rules["BLACKLIST"]!=(1,{}):
        raise ValueError("blacklist must be enabled")
    if db.execute("SELECT 1 FROM risk_blacklist WHERE subject IN (?,?)",(req.account_id,req.reference)).fetchone():
        return "deny","BLACKLIST"
    for code in ("NEW_ACCOUNT_LARGE","VELOCITY_BURST","AMOUNT_DEVIATION"):
        enabled,p=rules[code]
        if enabled not in (0,1) or not isinstance(p,dict):
            raise ValueError("invalid rule")
        if not enabled:
            continue
        if code=="NEW_ACCOUNT_LARGE":
            if set(p)!={"age_days","threshold_kop"}: raise ValueError("invalid rule params")
            if now-created<positive(p["age_days"])*86400 and req.amount_minor>positive(p["threshold_kop"]):
                return "escalate",code
        elif code=="VELOCITY_BURST":
            if set(p)!={"n","window_min"}: raise ValueError("invalid rule params")
            count=db.execute("SELECT COUNT(*) FROM risk_intents WHERE account_id=? AND ts>=? AND ts<=?",(req.account_id,now-positive(p["window_min"])*60,now)).fetchone()[0]
            if count+1>=positive(p["n"]):
                return "escalate",code
        else:
            if set(p)!={"multiplier","min_samples"}: raise ValueError("invalid rule params")
            amounts=[r[0] for r in db.execute("SELECT amount FROM risk_intents WHERE account_id=? AND decision='allow' AND ts>=? AND ts<=?",(req.account_id,now-30*86400,now))]
            if len(amounts)>=positive(p["min_samples"]):
                ordered=sorted(amounts)
                n=len(ordered)
                # exact integer median comparison, including even sample counts
                twice_median=ordered[n//2]*2 if n%2 else ordered[n//2-1]+ordered[n//2]
                if req.amount_minor*2>positive(p["multiplier"])*twice_median:
                    return "escalate",code
    return "allow","OK"
