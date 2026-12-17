"""Local owner-operated G8 sandbox controls. Never activates real payments."""
import argparse
import json
import os
import sqlite3
from pathlib import Path
from contextlib import closing,ExitStack
import time
import finance_gates
import finance_kill_switch as kill
import finance_recovery as recovery
import finance_smart_dump as dump
import finance_hub_delivery as delivery

def readonly(root,name):
    kill.private_dir(root)
    p=root/name
    # Validate owner, file type and mode without opening a writable SQLite connection.
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        import stat
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o600 or st.st_nlink!=1:
            raise PermissionError("private sandbox DB required")
    finally: os.close(fd)
    db=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True)
    db.execute("PRAGMA query_only=ON")
    return db

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("command",choices=("kill-status","kill-engage","kill-clear","recovery-run","recovery-review","dlq-list","dump-create","dump-verify","dump-restore"))
    p.add_argument("--operator")
    p.add_argument("--reason")
    p.add_argument("--incident")
    p.add_argument("--plan",type=Path)
    p.add_argument("--sha")
    p.add_argument("--key-file",type=Path)
    p.add_argument("--archive",type=Path)
    p.add_argument("--dest",type=Path)
    a=p.parse_args(argv)
    os.umask(0o077)
    finance_gates.assert_sandbox_only()
    control=kill.KillSwitch()
    root=control.root
    def snapshot():
        if not a.key_file: raise ValueError("local snapshot key required")
        path=root/("finance-sandbox-"+str(time.time_ns())+".json")
        with closing(readonly(root,"idem-sandbox.sqlite")) as idem, closing(readonly(root,"risk-sandbox.sqlite")) as risk:
            return dump.create_snapshot(path,a.key_file,idem,risk)
    if a.command=="kill-status":
        result=control.status()
    elif a.command=="kill-engage":
        result=control.engage(a.operator,a.reason,a.incident,snapshot=snapshot)
    elif a.command=="dump-create":
        if not control.status()["active"]: raise ValueError("engage switch before incident snapshot")
        result=snapshot()
    elif a.command=="dump-verify":
        result=dump.verify_snapshot(a.archive,a.key_file)
    elif a.command=="dump-restore":
        result=dump.restore_isolated(a.archive,a.key_file,a.dest)
    elif a.command=="dlq-list":
        kill.identity(a.operator,a.reason,"dlq-list")
        with closing(readonly(root,"risk-sandbox.sqlite")) as risk:
            result={"events":delivery.list_dlq(risk),"mode":"sandbox"}
        control.audit("hub.dlq_list",operator=a.operator,reason=a.reason)
    else:
        with closing(readonly(root,"idem-sandbox.sqlite")) as idem:
            if a.command=="recovery-run":
                # No configured remote sandbox transport; CLI produces offline manual-review plan.
                result=recovery.run(control,idem)
            elif a.command=="recovery-review":
                result=recovery.apply_review(control,idem,a.plan,a.sha,operator=a.operator,reason=a.reason)
            elif a.command=="kill-clear":
                result=control.clear(a.operator,a.reason,a.incident,a.sha,idem)
    print(json.dumps(result,sort_keys=True))
    return result

if __name__=="__main__": main()
