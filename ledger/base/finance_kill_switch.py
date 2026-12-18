"""Owner-local mock finance emergency switch. No payment activation."""
import fcntl
import hashlib
import json
import os
import re
import stat
import tempfile
import time
from pathlib import Path
from contextlib import contextmanager

class KillSwitchActive(RuntimeError):
    pass

def default_root():
    return Path.home()/".local/state/cybra-finance"

def private_dir(root, create=False):
    root=Path(root)
    if not root.is_absolute() or root.resolve()!=root:
        raise PermissionError("canonical state directory required")
    if create:
        root.mkdir(parents=True,mode=0o700,exist_ok=True)
    s=root.stat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=0o700:
        raise PermissionError("owner-private state directory required")
    return root

def read_private(path,limit=65536):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        s=os.fstat(f.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=0o600 or s.st_nlink!=1:
            raise PermissionError("private regular state file required")
        data=f.read(limit+1)
    if len(data)>limit: raise ValueError("state file too large")
    return data

def sync_dir(root):
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)

def exclusive_json(path,obj):
    data=json.dumps(obj,sort_keys=True,separators=(",",":")).encode()+b"\n"
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(data); f.flush(); os.fsync(f.fileno())
    sync_dir(path.parent)
    return hashlib.sha256(data).hexdigest()

def atomic_private_json(path,obj):
    """Durable private replacement; called while the shared control lock is held."""
    root=private_dir(path.parent)
    fd,tmp=tempfile.mkstemp(prefix=".control-",dir=root)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(json.dumps(obj,sort_keys=True,separators=(",",":")).encode()+b"\n")
            f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
        sync_dir(root)
    finally:
        try: os.unlink(tmp)
        except FileNotFoundError: pass

def rotate_live_epoch(root):
    # A prior signed AUTO grant cannot survive an emergency or explicit OFF.
    epoch=os.urandom(32).hex()
    atomic_private_json(root/"LIVE_EPOCH",{"epoch":epoch})
    return epoch

def identity(operator,reason,incident):
    if not isinstance(operator,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",operator):
        raise ValueError("operator label required")
    if not isinstance(reason,str) or not reason.strip() or len(reason)>256:
        raise ValueError("nonempty reason required")
    if not isinstance(incident,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",incident):
        raise ValueError("incident ID required")

class KillSwitch:
    def __init__(self,root=None):
        self.root=Path(root) if root is not None else default_root()
        self.path=self.root/"KILL_SWITCH"

    def audit(self,op,**fields):
        root=private_dir(self.root,create=True)
        fd=os.open(root/"control-audit.jsonl",os.O_WRONLY|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"ab") as f:
            s=os.fstat(f.fileno())
            if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=0o600 or s.st_nlink!=1:
                raise PermissionError("unsafe audit file")
            fcntl.flock(f,fcntl.LOCK_EX)
            f.write(json.dumps({"ts":int(time.time()),"op":op,**fields},sort_keys=True).encode()+b"\n")
            f.flush(); os.fsync(f.fileno())
        sync_dir(root)

    def _marker(self):
        try:
            private_dir(self.root)
        except FileNotFoundError:
            return None
        try:
            data=json.loads(read_private(self.path))
        except FileNotFoundError:
            return None
        if not isinstance(data,dict) or set(data)!={"active","operator","reason","incident_id","ts"} or data["active"] is not True or type(data["ts"]) is not int:
            raise ValueError("invalid switch marker")
        identity(data["operator"],data["reason"],data["incident_id"])
        return data

    def status(self):
        try:
            marker=self._marker()
        except (OSError,ValueError,TypeError):
            try: self.audit("kill_switch.read_error",decision="deny")
            except Exception: pass
            return {"active":True,"source":"read_error"}
        env=os.environ.get("FINANCE_KILL_SWITCH","0")
        if env not in ("0","false",""):
            return {"active":True,"source":"environment","marker":marker}
        return {"active":marker is not None,"source":"file" if marker else "absent","marker":marker}

    def require_mutation(self,op):
        if self.status()["active"]:
            try: self.audit("kill_switch.blocked",operation=op,decision="deny")
            except Exception: pass
            raise KillSwitchActive("finance mutations stopped")

    @contextmanager
    def lock(self):
        root=private_dir(self.root,create=True)
        fd=os.open(root/"control.lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"rb+") as f:
            s=os.fstat(f.fileno())
            if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or stat.S_IMODE(s.st_mode)!=0o600 or s.st_nlink!=1:
                raise PermissionError("unsafe control lock")
            fcntl.flock(f,fcntl.LOCK_EX)
            yield

    def engage(self,operator,reason,incident,*,snapshot=None):
        identity(operator,reason,incident)
        with self.lock():
            record={"active":True,"operator":operator,"reason":reason,"incident_id":incident,"ts":int(time.time())}
            # O_EXCL makes an empty/partial file immediately visible as active.
            # Stop BEFORE backup. Never remove the marker on backup/audit failure.
            exclusive_json(self.path,record)
            rotate_live_epoch(self.root)
            self.audit("kill_switch.engage",incident_id=incident,operator=operator,reason=reason)
            outcome="not_requested"
            if snapshot is not None:
                try:
                    snapshot()
                    outcome="callback_completed"
                except Exception:
                    outcome="failed"
            self.audit("kill_switch.snapshot",incident_id=incident,result=outcome)
            return {"active":True,"incident_id":incident,"snapshot":outcome}

    def clear(self,operator,reason,incident,review_sha,idem_db):
        identity(operator,reason,incident)
        if not re.fullmatch(r"[0-9a-f]{64}",review_sha): raise ValueError("review hash required")
        from finance_recovery import _digest,_unresolved
        with self.lock():
            marker=self._marker()
            if marker is None or marker["incident_id"]!=incident:
                raise ValueError("incident mismatch")
            review=json.loads(read_private(self.root/("review-"+review_sha+".json")))
            if (review.get("plan_sha256")!=review_sha or review.get("incident_id")!=incident or
                review.get("marker_sha256")!=hashlib.sha256(read_private(self.path)).hexdigest() or
                review.get("unresolved_sha256")!=_digest(_unresolved(idem_db)) or
                review.get("financial_posting") is not False or review.get("retry_allowed") is not False):
                raise ValueError("incident review proof required")
            self.audit("kill_switch.clear_intent",incident_id=incident,operator=operator,reason=reason,plan_sha256=review_sha)
            rotate_live_epoch(self.root)
            self.path.unlink()
            sync_dir(self.root)
            self.audit("kill_switch.cleared",incident_id=incident,operator=operator)
            return {"active":self.status()["active"],"financial_posting":False,"auto_resume":False}

def require_mutation(op):
    KillSwitch().require_mutation(op)
