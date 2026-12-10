"""Smart Dump: append-only repair checkpoints; no memory or secret capture."""
import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path

STATES = ("detected", "reproduced", "candidate_verified", "staged",
          "integration_verified", "approved", "applied", "verified")
ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
HEX = re.compile(r"[0-9a-f]{64}")

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("ascii")

def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()

class SmartDump:
    """Pass an app-private database path. No automatic deployment or queue."""
    def __init__(self, path):
        self.path = str(Path(path))
        with self.connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS checkpoints (
                task TEXT NOT NULL, seq INTEGER NOT NULL,
                event TEXT NOT NULL, payload TEXT NOT NULL,
                sha TEXT NOT NULL, PRIMARY KEY(task, seq), UNIQUE(task,event))""")

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA synchronous=FULL")
        return db

    def _history(self, db, task):
        rows = db.execute("SELECT seq,event,payload,sha FROM checkpoints "
                          "WHERE task=? ORDER BY seq", (task,))
        previous = None
        result = []
        for seq, event, payload, sha in rows:
            entry = json.loads(payload)
            if (seq != len(result)+1 or entry["seq"] != seq or
                entry["task"] != task or entry["event"] != event or
                entry["previous_sha"] != previous or digest(entry) != sha):
                raise ValueError("checkpoint integrity failure")
            result.append(dict(entry, sha256=sha))
            previous = sha
        return result

    def history(self, task):
        with self.connect() as db:
            return self._history(db, task)

    def latest(self, task):
        history = self.history(task)
        return history[-1] if history else None

    def record(self, task, event, state, attempt, *, evidence_sha=None,
               dependencies=(), conflicts=(), passed=None, total=None):
        # A plain string is not a collection of dependency identifiers.
        if (not isinstance(dependencies, (list, tuple)) or
                not isinstance(conflicts, (list, tuple))):
            raise ValueError("dependencies and conflicts must be lists or tuples")
        for value in (task, event, *dependencies, *conflicts):
            if not isinstance(value, str) or not ID.fullmatch(value):
                raise ValueError("invalid identifier")
        if state not in (*STATES, "blocked", "rolled_back"):
            raise ValueError("invalid state")
        if type(attempt) is not int or attempt < 1:
            raise ValueError("invalid attempt")
        if evidence_sha is not None and not HEX.fullmatch(evidence_sha):
            raise ValueError("invalid evidence hash")
        if (passed is None) != (total is None) or (
            total is not None and (type(passed) is not int or
            type(total) is not int or not 0 <= passed <= total)):
            raise ValueError("invalid test counts")
        if state in ("candidate_verified", "integration_verified", "verified"):
            if not evidence_sha or not total or passed != total:
                raise ValueError("successful tests and evidence required")
        body = dict(task=task,event=event,state=state,attempt=attempt,
                    evidence_sha=evidence_sha,dependencies=list(dependencies),
                    conflicts=list(conflicts),passed=passed,total=total)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            history = self._history(db, task)
            for old in history:
                if old["event"] == event:
                    if any(old[k] != v for k,v in body.items()):
                        raise ValueError("event ID conflict")
                    return old
            last = history[-1] if history else None
            if last and attempt < last["attempt"]:
                raise ValueError("attempt regression")
            # A retry starts at detected or reproduced; other states cannot skip.
            if not last or attempt > last["attempt"]:
                if state not in ("detected", "reproduced"):
                    raise ValueError("start with diagnosis")
            elif state in STATES:
                prev = last["state"]
                if prev not in STATES or STATES.index(state) not in (
                        STATES.index(prev), STATES.index(prev)+1):
                    raise ValueError("invalid state transition; start a new attempt")
            entry = dict(body,seq=len(history)+1,time_ns=time.time_ns(),
                         previous_sha=last["sha256"] if last else None)
            sha = digest(entry)
            db.execute("INSERT INTO checkpoints VALUES (?,?,?,?,?)",
                       (task,entry["seq"],event,canonical(entry).decode("ascii"),sha))
            return dict(entry,sha256=sha)

if __name__ == "__main__":
    import tempfile
    import unittest

    class Tests(unittest.TestCase):
        def setUp(self):
            self.tmp = tempfile.TemporaryDirectory()
            self.addCleanup(self.tmp.cleanup)
            self.dump = SmartDump(Path(self.tmp.name)/"dump.sqlite")
        def test_resume(self):
            row = self.dump.record("CRON-01","a","detected",1)
            self.assertEqual(SmartDump(self.dump.path).latest("CRON-01"),row)
        def test_dedup(self):
            row = self.dump.record("t","a","detected",1)
            self.assertEqual(self.dump.record("t","a","detected",1),row)
            self.assertEqual(len(self.dump.history("t")),1)
        def test_conflict(self):
            self.dump.record("t","a","detected",1)
            with self.assertRaises(ValueError):
                self.dump.record("t","a","reproduced",1)
        def test_retry(self):
            self.dump.record("t","a","detected",1)
            self.dump.record("t","b","blocked",1)
            self.dump.record("t","c","reproduced",2)
            self.assertEqual(len(self.dump.history("t")),3)
        def test_skip(self):
            self.dump.record("t","a","detected",1)
            with self.assertRaises(ValueError):
                self.dump.record("t","b","approved",1)
        def test_evidence(self):
            self.dump.record("t","a","reproduced",1)
            with self.assertRaises(ValueError):
                self.dump.record("t","b","candidate_verified",1)
            self.dump.record("t","c","candidate_verified",1,
                             evidence_sha="a"*64,passed=8,total=8)
        def test_tamper(self):
            self.dump.record("t","a","detected",1)
            with self.dump.connect() as db:
                db.execute("UPDATE checkpoints SET sha=?",("0"*64,))
            with self.assertRaises(ValueError):
                self.dump.latest("t")
        def test_rollback_then_repair_retry(self):
            self.dump.record("LEDGER-ROLLBACK", "detect-1", "detected", 1)
            self.dump.record("LEDGER-ROLLBACK", "rollback-1", "rolled_back", 1)
            self.dump.record("LEDGER-ROLLBACK", "detect-2", "detected", 2)
            self.dump.record("LEDGER-ROLLBACK", "repro-2", "reproduced", 2)
            self.dump.record("LEDGER-ROLLBACK", "verified-2",
                             "candidate_verified", 2,
                             evidence_sha="b"*64, passed=2, total=2)
            history = SmartDump(self.dump.path).history("LEDGER-ROLLBACK")
            self.assertEqual([row["state"] for row in history],
                             ["detected", "rolled_back", "detected",
                              "reproduced", "candidate_verified"])
            self.assertEqual([row["seq"] for row in history], list(range(1, 6)))

        def test_repeated_sync_does_not_duplicate_checkpoint(self):
            self.dump.record("LEDGER-SYNC", "start", "detected", 1)
            first = self.dump.record("LEDGER-SYNC", "sync-pass",
                                     "reproduced", 1,
                                     dependencies=("LEDGER-ROLLBACK",))
            repeated = SmartDump(self.dump.path).record(
                "LEDGER-SYNC", "sync-pass", "reproduced", 1,
                dependencies=("LEDGER-ROLLBACK",))
            self.assertEqual(first, repeated)
            self.assertEqual(len(self.dump.history("LEDGER-SYNC")), 2)
            with self.assertRaisesRegex(ValueError, "event ID conflict"):
                self.dump.record("LEDGER-SYNC", "sync-pass", "blocked", 1)

        def test_counts(self):
            with self.assertRaises(ValueError):
                self.dump.record("t","a","detected",1,passed=2,total=1)

        def test_reject_string_dependencies(self):
            with self.assertRaises(ValueError):
                self.dump.record("t", "a", "detected", 1,
                                 dependencies="unreviewed")
            with self.assertRaises(ValueError):
                self.dump.record("t", "a", "detected", 1,
                                 conflicts="another-task")
            self.assertIsNone(self.dump.latest("t"))

    unittest.main()
