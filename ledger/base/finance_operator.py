"""Owner-local mock review CLI. No provider calls or authorization to retry."""
import argparse
import json
import os
from pathlib import Path
import re
import time
import finance_audit as audit
import finance_hub as hub
import finance_gates

def action(db, command, subject, *, operator_id, reason, now=None):
    finance_gates.assert_sandbox_only()
    # Local OS ownership is the only authenticated boundary in this fixture.
    # Operator label is not a production identity proof.
    if not isinstance(operator_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",operator_id):
        raise ValueError("operator ID required")
    if not isinstance(reason,str) or not reason.strip() or len(reason)>256:
        raise ValueError("nonempty reason required (no personal data)")
    if command not in ("approve","deny","force-retry","show","list"):
        raise ValueError("invalid review command")
    now=int(time.time()) if now is None else now
    db.execute("BEGIN IMMEDIATE")
    try:
        if command=="list":
            result={"events":db.execute("SELECT subject,kind,ts FROM risk_events WHERE kind LIKE 'finance.idem.%' OR kind='finance.fraud.review' ORDER BY ts,subject").fetchall()}
            subject="all"
        else:
            if not isinstance(subject,str) or not re.fullmatch(r"[A-Za-z0-9_:-]{1,140}",subject):
                raise ValueError("invalid subject")
            rows=db.execute("SELECT kind,ts FROM risk_events WHERE subject=? AND (kind LIKE 'finance.idem.%' OR kind='finance.fraud.review') ORDER BY ts",(subject,)).fetchall()
            if not rows: raise ValueError("unknown review subject")
            if command in ("approve","deny"):
                disposition="reviewed" if command=="approve" else "denied"
                old=db.execute("SELECT disposition FROM risk_reviews WHERE subject=?",(subject,)).fetchone()
                if old and old[0]!=disposition:
                    raise ValueError("review disposition already recorded")
                db.execute("INSERT OR IGNORE INTO risk_reviews VALUES (?,?)",(subject,disposition))
                result={"disposition":disposition}
            elif command=="force-retry":
                result={"status":"blocked_pending_verified_psp_resolution"}
            else:
                result={"events":rows,"disposition":db.execute("SELECT disposition FROM risk_reviews WHERE subject=?",(subject,)).fetchone()}
        result.update({"retry_allowed":False,"financial_posting":False,"mode":"sandbox"})
        audit.append(db,"operator."+command,subject,"deny" if command in ("deny","force-retry") else "manual","OPERATOR_REVIEW",operator_id=operator_id,reason=reason,now=now)
        event_id=db.execute("SELECT last_insert_rowid()").fetchone()[0]
        hub.enqueue(db,"finance.operator.action",subject,now,event_id)
        db.commit()
        return result
    except BaseException:
        db.rollback()
        raise

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",type=Path,required=True)
    p.add_argument("command",choices=("list","show","approve","deny","force-retry"))
    p.add_argument("subject",nargs="?",default="all")
    p.add_argument("--operator",required=True)
    p.add_argument("--reason",required=True)
    a=p.parse_args()
    os.umask(0o077)
    db=audit.connect(a.db)
    try:
        print(json.dumps(action(db,a.command,a.subject,operator_id=a.operator,reason=a.reason),sort_keys=True))
    finally:
        db.close()

if __name__=="__main__": main()
