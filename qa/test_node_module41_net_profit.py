import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from decimal import Decimal
import node_module41_runtime as m

ROOT=Path(__file__).resolve().parent.parent
class NetSession(unittest.TestCase):
 def test_real_child_213_and_loss(self):
  r=m.run_net_verified_bytes(ROOT)
  self.assertEqual((r['opened'],r['closed']),(13,13))
  self.assertEqual(r['owner_pool'],'41.46000000')
  self.assertEqual(r['trader_net'],'41.45608003')
  self.assertGreater(r['pool_decrease_count'],0)
  loss=m.run_net_verified_bytes(ROOT,ticks=500,scenario='down')
  self.assertLess(Decimal(loss['clean_realized']),0)
  self.assertEqual(loss['owner_pool'],'0.00000000')
  self.assertEqual(loss['distributable_profit'],'0.00000000')
 def test_profit_to_loss_releases_reserve(self):
  x=m.run_net_verified_bytes(ROOT,ticks=71,seed=1)
  self.assertTrue(x['zeroed_after_profit'])
  self.assertEqual(x['owner_pool'],'0.00000000')
  self.assertTrue(x['safe_stop'])
 def test_tamper_even_rehashed_or_live_scope_rejected(self):
  x=m.run_net_verified_bytes(ROOT)
  for k,v in [('owner_pool','0.00000000'),('live_order',True),('closed',0),('balance','0.00000000')]:
   core=dict(x);core.pop('sha256');core[k]=v;core['sha256']=m.digest(m.json_bytes(core))
   with self.assertRaises(ValueError): m.verify_net_report(m.json_bytes(core))
 def test_pinned_source_mutation_blocks_execution(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'qa';p.mkdir()
   for f in m.NET_PINS: shutil.copyfile(ROOT/f,Path(tmp)/f)
   (p/'node_module41_net_training.mjs').write_text('// bad')
   with self.assertRaisesRegex(ValueError,'SOURCE_PIN'): m.run_net_verified_bytes(tmp)
 def test_requires_explicit_paper_mode(self):
  r=subprocess.run([shutil.which('node'),str(ROOT/'qa/node_module41_net_profit.mjs'),'--ticks','1'],env={},capture_output=True,timeout=5)
  self.assertEqual(r.returncode,2)
if __name__=='__main__':unittest.main()
