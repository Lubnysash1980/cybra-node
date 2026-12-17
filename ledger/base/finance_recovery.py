"""Read-only mock incident plan. Applying records operator review, never settlement."""
from datetime import datetime
import hashlib
import json
import time
from pathlib import Path
import finance_gates
from finance_kill_switch import KillSwitch,exclusive_json,read_private,identity

def _marker(control):
    marker=control._marker()
    if not marker: raise ValueError("engage kill switch before recovery")
    return marker,hashlib.sha256(read_private(control.path)).hexdigest()

def _unresolved(db):
    rows=db.execute("SELECT o.key,o.state,o.created,i.reference,i.amount_minor,i.currency FROM mono_operations o LEFT JOIN mono_create_intents i ON i.op_key=o.key WHERE o.state IN ('pending','uncertain') ORDER BY o.key").fetchall()
    return [list(r) for r in rows]

def _digest(rows):
    return hashlib.sha256(json.dumps(rows,separators=(",",":"),sort_keys=True).encode()).hexdigest()

def _classify(row,provider,now):
    key,state,created,reference,amount,currency=row
    out={"operation_key":key,"state":state,"classification":"manual_check_needed","provider_id":None,"retry_allowed":False}
    if not key.startswith("create:") or not reference or currency!=980 or provider is None:
        return out
    start=max(0,created-300)
    if not start<=now or now-start>=366*86400:
        return out
    try:
        matches=[r for r in provider.statement(start,now+1) if r.get("reference")==reference]
        if not matches:
            out["classification"]="not_in_statement"
            return out
        if len(matches)!=1: return out
        match=matches[0]
        if match.get("amount_minor")!=amount or match.get("currency")!="UAH" or not start<=match["timestamp"]<=now:
            return out
        invoice=match["provider_id"]
        detail=provider.invoice_status(invoice_id=invoice)
        dt=datetime.fromisoformat(detail["createdDate"].replace("Z","+00:00"))
        if (detail.get("invoiceId")!=invoice or detail.get("reference")!=reference or detail.get("ccy")!=currency
            or type(detail.get("amount")) is not int or detail["amount"]!=amount or detail.get("status")!=match.get("status")
            or dt.tzinfo is None or not start<=dt.timestamp()<=now):
            return out
        status=detail["status"]
        out["provider_id"]=invoice
        out["classification"]=("found_settled" if status=="success" else "found_failed" if status in ("failure","expired","reversed") else "found_nonterminal")
        out["provider_status"]=status
        out["requires_manual_reconciliation"]=True
    except Exception:
        out["classification"]="provider_read_error"
    return out

def run(control,idem_db,provider=None,*,now=None):
    finance_gates.assert_sandbox_only()
    marker,marker_sha=_marker(control)
    now=int(time.time()) if now is None else now
    if type(now) is not int or now<0: raise ValueError("invalid time")
    rows=_unresolved(idem_db)
    plan={"schema":1,"mode":"sandbox","incident_id":marker["incident_id"],"marker_sha256":marker_sha,
          "created":now,"unresolved_sha256":_digest(rows),"proposals":[_classify(row,provider,now) for row in rows],
          "financial_posting":False,"retry_allowed":False}
    if _unresolved(idem_db)!=rows or _marker(control)[1]!=marker_sha:
        raise RuntimeError("state changed during recovery; rerun read-only plan")
    name="recovery-"+str(now)+"-"+__import__("uuid").uuid4().hex+".json"
    path=control.root/name
    digest=exclusive_json(path,plan)
    return {"path":str(path),"sha256":digest,"plan":plan}

def apply_review(control,idem_db,plan_path,expected_sha,*,operator,reason):
    """Apply review receipt ONLY. G4 state and balance remain unchanged."""
    finance_gates.assert_sandbox_only()
    plan_path=Path(plan_path)
    if plan_path.parent!=control.root or not plan_path.name.startswith("recovery-"):
        raise ValueError("incident-local plan required")
    with control.lock():
        marker,marker_sha=_marker(control)
        identity(operator,reason,marker["incident_id"])
        raw=read_private(plan_path,4*1024*1024)
        if hashlib.sha256(raw).hexdigest()!=expected_sha: raise ValueError("plan checksum mismatch")
        plan=json.loads(raw)
        if (plan.get("schema")!=1 or plan.get("mode")!="sandbox" or plan.get("incident_id")!=marker["incident_id"]
            or plan.get("marker_sha256")!=marker_sha or plan.get("unresolved_sha256")!=_digest(_unresolved(idem_db))
            or plan.get("financial_posting") is not False or plan.get("retry_allowed") is not False):
            raise ValueError("stale or invalid incident plan")
        receipt={"plan_sha256":expected_sha,"incident_id":marker["incident_id"],"marker_sha256":marker_sha,
                 "operator":operator,"reason":reason,"ts":int(time.time()),"unresolved_sha256":plan["unresolved_sha256"],"financial_posting":False,"retry_allowed":False,
                 "disposition":"review_recorded_only"}
        control.audit("recovery.review",incident_id=marker["incident_id"],operator=operator,reason=reason,plan_sha256=expected_sha)
        exclusive_json(control.root/("review-"+expected_sha+".json"),receipt)
        return receipt
