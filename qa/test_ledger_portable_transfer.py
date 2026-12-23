import importlib.util, tempfile, unittest,zipfile
from pathlib import Path
from cryptography.exceptions import InvalidTag
spec=importlib.util.spec_from_file_location('transfer',Path(__file__).resolve().parents[1]/'ledger/base/portable_transfer.py');p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p);base=p.load_base()
PW="synthetic-transfer-passphrase"
class Tests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name);self.work=p.private_dir(self.root/'private');self.sd=self.root/'sd';self.sd.mkdir()
  self.src=p.init_or_seal(base,self.work,self.root,'device','device',PW)
  self.zip=self.root/'transfer.zip';p.export_zip(self.src['path'],self.src['sha256'],self.zip)
 def test_exact_cross_device_import_and_restore(self):
  out=p.import_zip(base,self.work,self.zip,self.src['sha256'],self.sd,'copy','sd',PW)
  self.assertEqual(out['sha256'],self.src['sha256'])
  self.assertEqual(p.restore(base,self.work,out['path'],out['sha256'],'new',PW)['status'],'PORTABLE_RESTORE_PASS')
 def test_archive_only_two_encrypted_entries(self):
  with zipfile.ZipFile(self.zip) as z:
   self.assertEqual(set(z.namelist()),{'ledger.cybra','READY.json'})
   self.assertNotIn(b'SQLite format 3',z.read('ledger.cybra'))
 def test_wrong_passphrase_and_externally_wrong_hash(self):
  with self.assertRaises(InvalidTag):p.import_zip(base,self.work,self.zip,self.src['sha256'],self.sd,'bad','sd','wrong-passphrase-123')
  with self.assertRaises(ValueError):p.import_zip(base,self.work,self.zip,'0'*64,self.sd,'bad','sd',PW)
  self.assertFalse((self.sd/'bad').exists())
 def test_injected_zip_entry_rejected(self):
  with zipfile.ZipFile(self.zip,'a') as z:z.writestr('../unsafe','x')
  with self.assertRaises(ValueError):p.import_zip(base,self.work,self.zip,self.src['sha256'],self.sd,'bad','sd',PW)
  self.assertFalse((self.sd/'bad').exists())
 def test_no_overwrite(self):
  with self.assertRaises(FileExistsError):p.export_zip(self.src['path'],self.src['sha256'],self.zip)
if __name__=='__main__':unittest.main()
