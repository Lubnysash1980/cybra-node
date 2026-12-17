"""Bounded event-only delivery attempts and durable DLQ. No payment retry."""
import fcntl
import os
import sqlite3
import time
from pathlib import Path
import finance_audit as audit
import finance_hub as hub
from finance_kill_switch import private_dir,exclusive_json,read_private
import json
import re

def initialize(db):
    db.execute("CREATE TABLE IF NOT EXISTS risk_delivery (event_id TEXT PRIMARY KEY REFERENCES risk_events(event_id), attempts INTEGER NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','delivered','dlq')))")
    db.commit()

def list_dlq(db):
    return [{"event_id":r[0],"kind":r[1],"subject":r[2],"attempts":r[3]} for r in db.execute(
        "SELECT d.event_id,e.kind,e.subject,d.attempts FROM risk_delivery d JOIN risk_events e ON e.event_id=d.event_id WHERE d.state='dlq' ORDER BY e.ts,d.event_id")]

def deliver_pending(db,sink,*,pause=time.sleep):
    """Only caller-verified sinks; ACK must bind event ID. One worker per DB.
    A crash after send consumes a durable attempt; receivers deduplicate IDs.
    """
    initialize(db)
    path=Path(db.execute("PRAGMA database_list").fetchone()[2])
    if not path.is_absolute(): raise ValueError("file-backed risk DB required")
    fd=os.open(path.parent/"hub-delivery.lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"rb+") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return _deliver(db,sink,pause)

def _deliver(db,sink,pause):
    summary={"delivered":0,"dlq":0}
    rows=db.execute("SELECT event_id,kind,subject,ts FROM risk_events WHERE delivered=0 ORDER BY ts,event_id").fetchall()
    for eid,kind,subject,ts in rows:
        with db:
            db.execute("INSERT OR IGNORE INTO risk_delivery VALUES (?,0,'pending')",(eid,))
        attempts,state=db.execute("SELECT attempts,state FROM risk_delivery WHERE event_id=?",(eid,)).fetchone()
        if state!="pending": continue
        event={"event_id":eid,"kind":kind,"subject":subject,"ts":ts,"severity":hub.SEVERITY[kind],"mode":"sandbox","retry_allowed":False}
        acked=False
        while attempts<3:
            attempts+=1
            with db:
                db.execute("UPDATE risk_delivery SET attempts=? WHERE event_id=?",(attempts,eid))
                audit.append(db,"hub.attempt",subject,"manual","EVENT_ATTEMPT",payload={"event_id":eid,"attempt":attempts})
            try:
                ack=sink(event.copy())
                acked=isinstance(ack,dict) and ack.get("acked") is True and ack.get("event_id")==eid
            except Exception:
                acked=False
            if acked:
                with db:
                    db.execute("UPDATE risk_delivery SET state='delivered' WHERE event_id=?",(eid,))
                    db.execute("UPDATE risk_events SET delivered=1 WHERE event_id=?",(eid,))
                    audit.append(db,"hub.delivered",subject,"manual","EVENT_ACK",payload={"event_id":eid,"attempts":attempts})
                summary["delivered"]+=1
                break
            if attempts<3: pause(2**(attempts-1))
        if not acked:
            with db:
                db.execute("UPDATE risk_delivery SET state='dlq' WHERE event_id=?",(eid,))
                audit.append(db,"hub.dlq",subject,"escalate","EVENT_UNDELIVERED",payload={"event_id":eid,"attempts":attempts})
            summary["dlq"]+=1
    return summary

class LocalInbox:
    """Owner-private durable local ACK fixture, NOT the running HUB ingress.
    A real receiver must implement this ACK and deduplication contract.
    """
    def __init__(self,root):
        self.root=private_dir(root,create=True)

    def __call__(self,event):
        eid=event.get("event_id")
        if not isinstance(eid,str) or not re.fullmatch(r"[0-9a-f]{64}",eid):
            raise ValueError("invalid event ID")
        path=self.root/(eid+".json")
        try:
            exclusive_json(path,event)
        except FileExistsError:
            if json.loads(read_private(path))!=event:
                raise ValueError("event ID collision or incomplete receipt")
        return {"acked":True,"event_id":eid}
