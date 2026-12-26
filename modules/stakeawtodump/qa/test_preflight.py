#!/usr/bin/env python3
"""StakeAutoDump acceptance regressions. Original live entrypoints are never executed."""
from contextlib import redirect_stdout
import copy
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import preflight as p
import verify_preflight as v

ROOT=Path(__file__).resolve().parents[3]
def read_original(path):
    # Read exact repository files, not runtime state or logs.
    return p.read_pinned(ROOT,path)

def run(*,mode="TEST",reader=read_original,which=lambda _:True,plan=None,**opts):
    return p.assess(reader,mode=mode,which=which,plan=plan,
                    scope="FIXTURE",**opts)

class StakeDumpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original={path:read_original(path) for path in p.PINS}
    def reader(self,path):
        return self.original[path]
    def result(self,mode="TEST",**kw):
        return run(mode=mode,reader=self.reader,**kw)
    def test_01_exact_source_license_syntax(self):
        r=self.result()
        self.assertTrue(r["source_match"])
        self.assertEqual(sum(row["bash_syntax"]=="PASS" for row in r["sources"]),18)
        self.assertEqual(json.loads(self.original["modules/stakeawtodump/manifest.json"][0])["license"],"MIT")
        self.assertIn(b"Copyright (c) 2026 CYBRA / Lubnysash1980", self.original["modules/stakeawtodump/LICENSE"][0])
        self.assertEqual(r["status"],"BLOCKED")
        self.assertEqual(v.verify(r)["integrity"],"PASS")
    def test_02_no_dependency_probe_execution(self):
        lookups=[]
        r=self.result(which=lambda x:lookups.append(x) or x!="pm2")
        self.assertEqual(lookups,list(p.REQUIRED))
        self.assertFalse(r["dependencies"]["pm2"])
        self.assertIn("MISSING_DEPENDENCIES",r["blockers"])
    def test_03_missing_source(self):
        def missing(path):
            if path=="modules/stakeawtodump/LICENSE": raise OSError("not found")
            return self.reader(path)
        r=run(reader=missing)
        self.assertFalse(r["source_match"])
        self.assertIn("SOURCE_MISMATCH_REVIEW_REQUIRED",r["blockers"])
        self.assertEqual(v.verify(r)["status"],"BLOCKED")
    def test_04_tampered_script_never_parsed(self):
        wrong=b"echo modified"
        seen=[]
        def tampered(path):
            return (wrong,True) if path=="bin/cybra_dump.sh" else self.reader(path)
        r=run(reader=tampered,syntax=lambda b:seen.append(b) or "PASS")
        self.assertNotIn(wrong,seen)
        self.assertFalse(r["source_match"])
        self.assertIn("SCRIPT_MODE_OR_SYNTAX",r["blockers"])
    def test_05_bad_executable_mode(self):
        def modes(path):
            data,mode=self.reader(path)
            return data,False if path=="modules/stakeawtodump/bin/start.sh" else mode
        r=run(reader=modes)
        self.assertIn("SCRIPT_MODE_OR_SYNTAX",r["blockers"])
    def test_06_shell_syntax_only(self):
        self.assertEqual(p.syntax_check(b"if true; then"),"FAIL")
        self.assertEqual(p.syntax_check(b"echo syntax_only"),"PASS")
    def test_07_scheduler_conflicts(self):
        self.assertEqual(p.check_scheduler({"pm2":1,"nohup":0,"cron":0}),"PLAN_ONLY")
        for a,b,c in [(1,1,0),(0,1,1),(1,0,1),(1,1,1)]:
            with self.subTest(count=(a,b,c)):
                self.assertEqual(p.check_scheduler({"pm2":a,"nohup":b,"cron":c}),"CONFLICT")
        r=self.result(plan={"pm2":1,"nohup":1,"cron":0})
        self.assertIn("SCHEDULER_CONFLICT",r["blockers"])
        self.assertFalse(r["scheduler_runtime_verified"])
    def test_08_unknown_invalid_scheduler(self):
        self.assertEqual(p.check_scheduler(None),"UNVERIFIED")
        self.assertEqual(p.check_scheduler({"pm2":0,"nohup":0,"cron":0}),"NONE")
        for bad in [{"pm2":True,"nohup":0,"cron":0},{"pm2":2,"nohup":0,"cron":0},
                    {"pm2":-1,"nohup":0,"cron":1},{"pm2":1},{"pm2":"1","nohup":0,"cron":0}]:
            self.assertEqual(p.check_scheduler(bad),"INVALID")
    def test_09_environment_conflict(self):
        r=self.result()
        self.assertIn("HARDCODED_HOME_CHECKOUT_NOT_MATCHED",r["blockers"])
        self.assertIn("PM2_HOME_NOT_ISOLATED",r["blockers"])
    def test_10_healthy_fixture_cannot_activate_main(self):
        r=self.result(mode="MAIN_REVIEW",plan={"pm2":1,"nohup":0,"cron":0},
                      root_matches_home=True,pm2_home_isolated=True)
        for k in v.FALSE_FLAGS: self.assertIs(r[k],False)
        self.assertEqual(r["status"],"BLOCKED")
        self.assertIn("RAW_PM2_SECRET_RISK",r["blockers"])
        self.assertIn("UNVERIFIED_RESTORE",r["blockers"])
    def test_11_receipt_tamper_rejection(self):
        r=self.result()
        r["blockers"].pop()
        with self.assertRaises(ValueError): v.verify(r)
    def test_12_rehashed_fake_pass_rejected(self):
        for field,value in [("status","PASS"),("merge_allowed",True),("production_ready",True),
                            ("financial_posting",True),("scheduler_runtime_verified",True),
                            ("blockers",[]),("source_match",False)]:
            r=self.result(); r[field]=value
            r["sha256"]=p.digest({k:x for k,x in r.items() if k!="sha256"})
            with self.subTest(field=field),self.assertRaises(ValueError):
                v.verify(r)
    def test_13_compare_exact_test_main(self):
        a,b=self.result(),self.result("MAIN_REVIEW")
        out=v.compare(a,b)
        self.assertEqual(out["integrity"],"PASS")
        self.assertTrue(out["same_environment_observation"])
        self.assertFalse(out["merge_allowed"])
    def test_14_compare_detects_environment_drift(self):
        a=self.result()
        b=self.result("MAIN_REVIEW",which=lambda x:x!="pm2")
        self.assertFalse(v.compare(a,b)["same_environment_observation"])
    def test_15_compare_rejects_mode_or_source_substitution(self):
        a=self.result()
        with self.assertRaises(ValueError): v.compare(a,a)
        def missing(path): raise OSError()
        b=run(mode="MAIN_REVIEW",reader=missing)
        with self.assertRaises(ValueError): v.compare(a,b)
    def test_16_sanitized_manifest_no_secrets(self):
        r=self.result(which=lambda _:"/private/path/with/secret")
        out=json.dumps(r)
        self.assertNotIn("/private/path",out)
        self.assertNotIn("api_key",out)
    def test_17_unknown_runtime_mode(self):
        with self.assertRaises(ValueError): run(mode="LIVE")
    def test_18_read_rejects_unlisted_path_before_touching_fs(self):
        with self.assertRaises(ValueError): p.read_pinned(ROOT,"../.env")
    def test_19_cli_fails_closed_without_daemons(self):
        with patch("sys.argv",["preflight","--root",str(ROOT),"--mode","MAIN_REVIEW"]), \
             patch.object(p,"read_pinned",side_effect=lambda _,path:self.reader(path)), \
             redirect_stdout(io.StringIO()) as out:
            self.assertEqual(p.main(),2)
            parsed=json.loads(out.getvalue())
            self.assertEqual(parsed["scope"],"ACTUAL_READ_ONLY")
            self.assertEqual(parsed["status"],"BLOCKED")
    def test_20_syntax_check_rejects_invalid_pin_before_parse(self):
        # Reading a symlink / arbitrary path or changed file never reaches bash -n.
        calls=[]
        def missing(path):
            if path.endswith("start.sh"): return (b"untrusted source",True)
            return self.reader(path)
        r=run(reader=missing,syntax=lambda b:calls.append(b) or "PASS")
        self.assertNotIn(b"untrusted source",calls)
        self.assertFalse(r["source_match"])

if __name__=="__main__":
    unittest.main()
