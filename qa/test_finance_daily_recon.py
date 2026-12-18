import copy
import json
import os
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"ledger/base"))
import finance_daily_recon as daily

DAY="2026-12-18"

def row(id="fixture-t1",amount=100,status="settled"):
    return {"transaction_id":id,"amount_minor":amount,"currency":"UAH","status":status}

def export(source,rows=None):
    start,end=daily.day_window(DAY)
    return {"schema":1,"source":source,"environment":"fixture","from_epoch":start,
            "to_epoch":end,"complete":True,"rows":[row()] if rows is None else rows}

class DailyReconTests(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{"FINANCE_UAH_LIVE":"false","FINANCE_BSC_LIVE":"false"})
        self.env.start(); self.addCleanup(self.env.stop)

    def test_matched_day_read_only(self):
        a,b=export("ledger_fixture"),export("psp_fixture")
        originals=copy.deepcopy((a,b))
        result=daily.daily_reconcile(DAY,a,b)
        self.assertEqual(result["status"],"matched")
        self.assertEqual((a,b),originals)
        self.assertEqual(result["to_epoch"]-result["from_epoch"],86400)
        self.assertFalse(result["financial_posting"])
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["external_psp_settlement_verified"])
        self.assertNotIn("fixture-t1",json.dumps(result))

    def test_missing_extra_mismatch_counts(self):
        a=export("ledger_fixture",[row("missing"),row("changed")])
        b=export("psp_fixture",[row("extra"),row("changed",101)])
        r=daily.daily_reconcile(DAY,a,b)
        self.assertEqual(r["status"],"RECON_DIFF")
        self.assertEqual([r["missing_count"],r["extra_count"],r["mismatch_count"]],[1,1,1])

    def test_duplicate_row_rejected(self):
        with self.assertRaises(ValueError):
            daily.daily_reconcile(DAY,export("ledger_fixture",[row(),row()]),export("psp_fixture"))

    def test_source_scope_and_incomplete_rejected(self):
        for patch_ in ({"source":"ledger_fixture"},{"environment":"production"},{"complete":False}):
            with self.assertRaises(ValueError):
                daily.daily_reconcile(DAY,export("ledger_fixture"),dict(export("psp_fixture"),**patch_))

    def test_different_window_rejected(self):
        b=export("psp_fixture"); b["to_epoch"]+=1
        with self.assertRaises(ValueError):
            daily.daily_reconcile(DAY,export("ledger_fixture"),b)

    def test_invalid_currency_status_boolean_amount_rejected(self):
        for key,value in (("currency","USD"),("status","processing"),("amount_minor",True)):
            with self.assertRaises(ValueError):
                daily.daily_reconcile(DAY,export("ledger_fixture",[dict(row(),**{key:value})]),export("psp_fixture"))

    def test_declared_empty_day_no_inferred_live_settlement(self):
        r=daily.daily_reconcile(DAY,export("ledger_fixture",[]),export("psp_fixture",[]))
        self.assertEqual(r["status"],"matched")
        self.assertFalse(r["source_authenticity_verified"])

    def test_snapshot_digest_changes_on_content(self):
        a=export("ledger_fixture")
        r=daily.daily_reconcile(DAY,a,export("psp_fixture"))
        other=daily.daily_reconcile(DAY,dict(a,rows=[row(amount=200)]),export("psp_fixture"))
        self.assertNotEqual(r["ledger_snapshot_sha256"],other["ledger_snapshot_sha256"])

    def test_invalid_date_rejected(self):
        for day in ("2026-02-31","20261218","2026-12-18T00:00:00Z"):
            with self.assertRaises(ValueError): daily.day_window(day)

    def test_live_flag_denies(self):
        with patch.dict(os.environ,{"FINANCE_BSC_LIVE":"true"}),self.assertRaises(RuntimeError):
            daily.daily_reconcile(DAY,export("ledger_fixture"),export("psp_fixture"))
        with patch.dict(os.environ,{"FINANCE_ENV":"production"}),self.assertRaises(ValueError):
            daily.daily_reconcile(DAY,export("ledger_fixture"),export("psp_fixture"))

if __name__=="__main__": unittest.main()
