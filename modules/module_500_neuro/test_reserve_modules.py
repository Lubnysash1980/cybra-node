import hashlib
import importlib.util
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
def load(name):
    spec = importlib.util.spec_from_file_location(name,ROOT/"modules"/("module_"+name)/"main.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

class ReserveTests(unittest.TestCase):
    def test_staging_integrity(self):
        m=load("153_staging_integrity")
        p="modules/module_1_demo/main.py"
        data=b"print(1)"
        manifest={"status":"creation_review_only","files":{p:{"before_sha256":None,"after_sha256":hashlib.sha256(data).hexdigest()}}}
        self.assertTrue(m.audit(manifest,{p:data})["ok"])
        self.assertFalse(m.audit(manifest,{p:b"changed"})["ok"])
        self.assertFalse(m.audit(manifest,{p:data,"extra":b""})["ok"])
    def test_catalog_crosswalk(self):
        m=load("155_catalog_crosswalk")
        c=[{"id":"legacy-001","menuItemId":1,"handler":"demo","source":"modules/demo.py"}]
        q=[{"catalogId":"legacy-001"}]
        menu=[{"id":1,"handler":"demo"}]
        self.assertTrue(m.audit(c,q,menu,{"modules/demo.py"})["ok"])
        self.assertFalse(m.audit(c,q,menu,set())["ok"])
        self.assertFalse(m.audit(c,q+q,menu,{"modules/demo.py"})["ok"])
    def test_dependencies(self):
        m=load("156_dependency_inventory")
        self.assertTrue(m.audit(["qrcode==8.2"],{"qrcode":"8.2"})["ok"])
        self.assertFalse(m.audit(["qrcode==8.2"],{})["ok"])
        with self.assertRaises(ValueError): m.audit(["qrcode>=8"],{})
    def test_evidence(self):
        m=load("157_test_evidence_index")
        row={"name":"CI","sha":"a"*40,"conclusion":"success","run_id":1}
        self.assertTrue(m.audit("a"*40,["CI"],[row])["all_reported_success"])
        self.assertEqual(m.audit("b"*40,["CI"],[row])["entries"][0]["status"],"stale")
        self.assertFalse(m.audit("a"*40,["CI"],[row,row])["all_reported_success"])
    def test_web(self):
        m=load("158_web_tui_consistency")
        c=[{"id":"500.9","menuOption":9}]
        self.assertTrue(m.audit(c,[9],["500.9"])["ok"])
        self.assertFalse(m.audit(c,[8],["500.9"])["ok"])
    def test_queue(self):
        m=load("159_task_queue_audit")
        t={"id":"a","history":["pending_review","awaiting_requirements_review"],"status":"awaiting_requirements_review"}
        self.assertTrue(m.audit([t])["ok"])
        self.assertFalse(m.audit([t,t])["ok"])
        self.assertFalse(m.audit([{**t,"history":["pending_review","reviewed"],"status":"reviewed"}])["ok"])
