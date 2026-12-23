import unittest,tempfile,sys,sqlite3,hashlib,json,os
from pathlib import Path
from importlib.util import module_from_spec,spec_from_file_location
from types import SimpleNamespace
from contextlib import closing
from cryptography.exceptions import InvalidTag

def load(name,path):
 spec=spec_from_file_location(name,path);m=module_from_spec(spec);spec.loader.exec_module(m);return m
p=load("portable",Path(__file__).resolve().parents[1]/"ledger/base/portable_ledger.py")
# For isolated local regression use byte-verified copies of base modules.
src=Path(os.environ.get("CYBRA_PORTABLE_TEST_BASE",str(Path(__file__).resolve().parents[1])))
ledger=load("ledger",src/"ledger/base/ledger_db.py");verifier=load("verifier",src/"ledger/base/verify_ledger_db.py")
base=SimpleNamespace(connect=ledger.connect,initialize=ledger.initialize,verify=verifier.verify,schema=ledger.SCHEMA,contract_schema=ledger.CONTRACT_SCHEMA,schema_objects=ledger._schema_objects)
PASSWORD="synthetic-passphrase-123"
class PortableTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  self.work=p.private_dir(self.root/"private")
  self.targets={name:p.target_root(self.root/name) for name in []}
  for name in p.TARGETS:(self.root/name).mkdir()
 def init(self):return p.init_or_seal(base,self.work,self.root/"device","base","device",PASSWORD)
 def test_all_five_labels_encrypted_replicated_and_restored(self):
  result=self.init();src=Path(result["path"]);sha=result["sha256"]
  self.assertNotIn(b"SQLite format 3", (src/"ledger.cybra").read_bytes())
  for name in ("sd","usb","cloud","pool"):
   out=p.replicate(base,self.work,src,sha,self.root/name,"copy",name,PASSWORD)
   self.assertEqual(out["sha256"],sha)
   self.assertEqual(p.verify_package(base,self.work,out["path"],sha,PASSWORD)["status"],"PORTABLE_VERIFY_PASS")
  restored=p.restore(base,self.work,self.root/"pool"/"copy",sha,"restored",PASSWORD)
  self.assertEqual(verifier.verify(restored["path"])["status"],"verified")
  with sqlite3.connect(restored["path"]) as db:self.assertEqual(db.execute("select count(*) from accounts").fetchone()[0],0)
 def test_real_local_database_snapshot_with_existing_nonfinancial_account(self):
  db=self.work/"source.sqlite3"
  with closing(ledger.connect(db)) as conn:
   ledger.initialize(conn);ledger.create_account(conn,"fixture-only","TEST")
  result=p.init_or_seal(base,self.work,self.root/"device","backup","device",PASSWORD,db)
  restore=p.restore(base,self.work,result["path"],result["sha256"],"restored",PASSWORD)
  with sqlite3.connect(restore["path"]) as c:self.assertEqual(c.execute("select account_id from accounts").fetchone()[0],"fixture-only")
  self.assertNotIn(b"fixture-only",(Path(result["path"])/"ledger.cybra").read_bytes())
 def test_wrong_password_no_restore(self):
  result=self.init()
  with self.assertRaises(InvalidTag):p.restore(base,self.work,result["path"],result["sha256"],"wrong","incorrect-password")
  self.assertFalse((self.work/"wrong").exists())
 def test_corruption_and_checkpoint_refused(self):
  result=self.init();src=Path(result["path"]);f=src/"ledger.cybra";data=f.read_bytes();f.write_bytes(data[:-1]+bytes([data[-1]^1]))
  with self.assertRaises(ValueError):p.verify_package(base,self.work,src,result["sha256"],PASSWORD)
  # Even when the adjacent READY is edited to match a corrupted envelope, AEAD rejects it.
  marker=json.loads((src/"READY.json").read_text());marker["sha256"]=hashlib.sha256(f.read_bytes()).hexdigest();(src/"READY.json").write_text(json.dumps(marker))
  with self.assertRaises(InvalidTag):p.verify_package(base,self.work,src,marker["sha256"],PASSWORD)
 def test_incomplete_package_and_overwrite_refused(self):
  result=self.init();src=Path(result["path"])
  with self.assertRaises(FileExistsError):self.init()
  (src/"READY.json").unlink()
  with self.assertRaises(OSError):p.load_package(src,result["sha256"])
 def test_unrecognized_schema_refused(self):
  db=self.work/"other.sqlite3"
  with closing(ledger.connect(db)) as conn:ledger.initialize(conn);conn.execute("CREATE TABLE extra(secret TEXT)");conn.commit()
  with self.assertRaises(ValueError):p.init_or_seal(base,self.work,self.root/"device","bad","device",PASSWORD,db)
  self.assertFalse((self.root/"device"/"bad").exists())
 def test_symlink_and_traversal_refused(self):
  result=self.init();link=self.root/"linked";link.symlink_to(Path(result["path"]))
  with self.assertRaises(ValueError):p.load_package(link,result["sha256"])
  with self.assertRaises(ValueError):p.replicate(base,self.work,result["path"],result["sha256"],self.root/"usb","../escape","usb",PASSWORD)
 def test_missing_or_inaccessible_mount_not_created(self):
  result=self.init();missing=self.root/"missing"
  with self.assertRaises(ValueError):p.replicate(base,self.work,result["path"],result["sha256"],missing,"copy","sd",PASSWORD)
  self.assertFalse(missing.exists())
if __name__=="__main__":unittest.main()
