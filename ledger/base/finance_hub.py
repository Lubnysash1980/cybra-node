"""Durable event handoff to an injected HUB sink; no guessed live HUB API."""
import hashlib
import json

SEVERITY={
 "finance.limit.exceeded":"info",
 "finance.fraud.blocked":"warn",
 "finance.fraud.review":"warn",
 "finance.idem.review_required":"warn",
 "finance.idem.manual_required":"critical",
 "finance.operator.action":"info",
}

def enqueue(db, kind, subject, now, event_key):
    if kind not in SEVERITY:
        raise ValueError("unsupported finance event")
    event_id=hashlib.sha256(json.dumps([kind,subject,event_key],separators=(",",":")).encode()).hexdigest()
    db.execute("INSERT OR IGNORE INTO risk_events(event_id,kind,subject,ts) VALUES (?,?,?,?)",(event_id,kind,subject,now))
    return event_id

def import_idem_escalations(db, idem_store):
    """Explicit read-only import from the existing G4 mock store, idempotent."""
    rows=idem_store.db.execute("SELECT op_key,level,recorded FROM mono_escalation_events ORDER BY recorded,op_key,level").fetchall()
    with db:
        for key,level,recorded in rows:
            if level not in ("review_required","manual_required"):
                raise ValueError("invalid escalation level")
            enqueue(db,"finance.idem."+level,key,recorded,level)
    return len(rows)

def deliver(db, hub_emit):
    """At-least-once, stable event IDs. Sink must ACK and deduplicate by event_id.
    Until an actual HUB ingress is verified, use only a mock sink; no PM2 edits.
    """
    count=0
    for event_id,kind,subject,ts in db.execute("SELECT event_id,kind,subject,ts FROM risk_events WHERE delivered=0 ORDER BY ts,event_id").fetchall():
        event={"event_id":event_id,"kind":kind,"subject":subject,"ts":ts,
               "severity":SEVERITY[kind],"mode":"sandbox","retry_allowed":False}
        if hub_emit(event) is not True:
            raise RuntimeError("HUB acknowledgement missing")
        with db:
            db.execute("UPDATE risk_events SET delivered=1 WHERE event_id=?",(event_id,))
        count+=1
    return count
