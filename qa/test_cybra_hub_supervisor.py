"""Read-only CYBRA Hub local daemon, PM2/nohup and Stack Dump regressions.

All checks simulate command invocation, without starting background processes,
GitHub API, customer data, bank APIs, or real signing credentials.
"""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from ops import cybra_hub_supervisor as hub
from qa.ledger_coverage import COMPONENTS, DEPENDENCY_PATHS, MAPPING
from qa.verify_ledger_inventory import inventory_rows


class HubLocalRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state=Path(self.temp.name)/"hub"
        self.config={"interval":600,"full_qa_every":6,
                     "runner":"manual","state_dir":self.state}
        self.calls=[]
        self.fail_inventory=False
        self.fail_qa=False
        self.fail_base=False
        self.fail_autofix=False
        self.wrong_commit=False
        self.duplicate_id=False
        self.missing_evidence=False
        self.wrong_binding=False
        self.large_receipt=False

    def fake_run(self,command,**kwargs):
        self.assertIsInstance(command,list)
        self.assertTrue(all(isinstance(x,str) for x in command))
        self.assertEqual(kwargs.get("cwd"),str(hub.ROOT))
        self.assertFalse(kwargs.get("shell",False))
        self.assertNotIn("PRIVATE_LEDGER_SECRET",kwargs["env"])
        self.calls.append(command)
        if "verify_ledger_inventory.py" in command[1]:
            return SimpleNamespace(returncode=1 if self.fail_inventory else 0)
        if "verify_autofix.py" in command[1]:
            return SimpleNamespace(returncode=1 if self.fail_autofix else 0)
        if "integrate_ledger_platforms.py" in command[1]:
            return SimpleNamespace(returncode=1 if self.fail_base else 0)
        if "ledger_coverage.py" in command[1]:
            folder=Path(command[2])
            mapping=[{"id":row["id"],"test":row["test"],"status":"passed"}
                     for row in inventory_rows(MAPPING,COMPONENTS,DEPENDENCY_PATHS)]
            tests={row["test"]:{"status":"passed"} for row in mapping}
            tests.update({f"fixture.extra.{i}":{"status":"passed"}
                          for i in range(240-len(tests))})
            totals={"passed":len(tests),"failed":0,"skipped":0,"total":len(tests)}
            if self.fail_qa:
                totals["failed"]=1
            if self.duplicate_id:
                mapping[-1]=dict(mapping[0])
            if self.missing_evidence:
                tests.pop(mapping[0]["test"])
            if self.wrong_binding:
                mapping[0]["test"]="fixture.extra.0"
            receipt={"totals":totals,"mapping":mapping,"tests":tests,
                     "qa_passed":not self.fail_qa, "inventory_errors":[],
                     "distinct_mapped_tests":len(mapping), "mapping_coverage":{"passed":len(mapping)},
                     "commit":"0"*40 if self.wrong_commit else hub.source_revision()}
            if self.large_receipt:
                receipt["fixture_padding"]="x"*200000
            (folder/"results.json").write_text(json.dumps(receipt))
            return SimpleNamespace(returncode=1 if self.fail_qa else 0)
        raise AssertionError("Unapproved local test command")

    def test_contradictory_inventory_verdict_is_blocked(self):
        hub.one_cycle(self.config, self.fake_run)
        receipt = json.loads((self.state/"qa-results"/"results.json").read_text())
        for change in ({"qa_passed":False}, {"qa_passed":1}, {"inventory_errors":["duplicate"]},
                       {"distinct_mapped_tests":49}, {"mapping_coverage":{"passed":49}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                hub.verify_qa_receipt(dict(receipt, **change), receipt["commit"])

    def test_feedback_rechecks_full_gate_after_fixture_failure(self):
        self.fail_autofix=True
        first=hub.one_cycle(self.config,self.fake_run)["parliament_feedback"]
        self.assertEqual(first["failed_lanes"],["autofix_fixture"])
        self.assertEqual(first["category"],"neuro_repair_candidate")
        self.assertFalse(first["runtime_dispatch"])
        self.fail_autofix=False
        recovered=hub.one_cycle(self.config,self.fake_run)
        self.assertEqual(recovered["full_ledger_qa"]["last_verified_cycle"],2)
        self.assertEqual(recovered["parliament_feedback"]["failures"],0)

    def test_feedback_exhaustion_preserves_failure_until_scheduled_full_pass(self):
        self.fail_base=True
        for step in range(1,5):
            feedback=hub.one_cycle(self.config,self.fake_run)["parliament_feedback"]
            self.assertEqual(feedback["retry_next_tick"],step<4)
        self.assertEqual(feedback["category"],"blocked_assistance")
        self.fail_base=False
        quick=hub.one_cycle(self.config,self.fake_run)
        self.assertEqual(quick["full_ledger_qa"]["status"],"skipped")
        self.assertEqual(quick["modules"][1]["status"],"failed")
        self.assertEqual(quick["parliament_feedback"]["failed_lanes"],["integration"])
        self.assertEqual(hub.one_cycle(self.config,self.fake_run)["modules"][1]["status"],"passed")

    def test_feedback_rejects_invalid_budget(self):
        result=hub.one_cycle(self.config,self.fake_run)
        result["parliament_feedback"]["failures"]=-1
        hub.write_atomic(self.state/"status.json",result)
        with self.assertRaises(ValueError):
            hub.one_cycle(self.config,self.fake_run)

    def test_first_10_minute_cycle_executes_real_inventory_and_full_qa_and_status(self):
        output=hub.one_cycle(self.config,self.fake_run)
        self.assertEqual(output["cycle"],1)
        self.assertEqual(output["cadence_seconds"],600)
        self.assertEqual(output["source"],"cybra-hub-local")
        self.assertEqual(output["full_ledger_qa"]["status"],"passed")
        self.assertEqual(output["full_ledger_qa"]["tests_passed"],240)
        self.assertEqual(output["full_ledger_qa"]["mapping_passed"],50)
        self.assertEqual(len(self.calls),4)
        self.assertEqual(output['mapped_base_gate']['autofix_fixture']['status'],'passed')
        self.assertEqual(output['mapped_base_gate']['status'],'passed')
        self.assertEqual(output['mapped_base_gate']['commit'],hub.source_revision())
        self.assertFalse(output["live_money"])
        self.assertEqual(output["production_board_sync"],"unverified")
        self.assertEqual(json.loads((self.state/"status.json").read_text())["cycle"],1)
        self.assertEqual(hub.validate_history(json.loads(
            (self.state/"stack-dump.json").read_text())),output["stack_dump"]["head_sha256"])
        if os.name=="posix":
            self.assertEqual((self.state/"status.json").stat().st_mode&0o777,0o600)
            self.assertEqual(self.state.stat().st_mode&0o777,0o700)

    def test_10_minute_inventory_repeats_and_hourly_full_qa_is_not_falsely_green(self):
        for i in range(1,8):
            out=hub.one_cycle(self.config,self.fake_run)
            self.assertEqual(out["cycle"],i)
        self.assertEqual(len([c for c in self.calls if "ledger_coverage.py" in c[1]]),2)
        self.assertEqual(len([c for c in self.calls if "integrate_ledger_platforms.py" in c[1]]),2)
        self.assertEqual(len([c for c in self.calls if "verify_autofix.py" in c[1]]),2)
        self.assertEqual(out["mapped_base_gate"]["status"],"skipped")
        self.assertEqual(len([c for c in self.calls if "verify_ledger_inventory.py" in c[1]]),7)
        self.assertEqual(out["full_ledger_qa"]["status"],"skipped")
        self.assertEqual(out["full_ledger_qa"]["last_verified_cycle"],6)
        self.assertEqual(out["modules"][1]["status"],"unverified")

    def test_failed_inventory_fail_closed_even_when_full_qa_was_green(self):
        hub.one_cycle(self.config,self.fake_run)
        self.fail_inventory=True
        out=hub.one_cycle(self.config,self.fake_run)
        self.assertEqual(out["modules"][1]["status"],"failed")
        self.assertEqual(out["inventory"]["status"],"failed")

    def test_failed_full_qa_never_says_50_of_50_verified(self):
        self.fail_qa=True
        out=hub.one_cycle(self.config,self.fake_run)
        self.assertEqual(out["full_ledger_qa"]["status"],"failed")
        self.assertIsNone(out["full_ledger_qa"]["last_verified_cycle"])
        self.assertEqual(out["modules"][1]["status"],"failed")

    def test_failed_mapped_base_gate_blocks_ledger_success(self):
        self.fail_base=True
        output=hub.one_cycle(self.config,self.fake_run)
        self.assertEqual(output["full_ledger_qa"]["status"],"passed")
        self.assertEqual(output["mapped_base_gate"]["status"],"failed")
        self.assertEqual(output["modules"][1]["status"],"failed")

    def test_failed_original_autofix_verifier_blocks_ledger_success(self):
        self.fail_autofix=True
        output=hub.one_cycle(self.config,self.fake_run)
        self.assertEqual(output["mapped_base_gate"]["integration"]["status"],"passed")
        self.assertEqual(output["mapped_base_gate"]["autofix_fixture"]["status"],"failed")
        self.assertEqual(output["modules"][1]["status"],"failed")

    def test_wrong_commit_report_fails_closed(self):
        self.wrong_commit=True
        output=hub.one_cycle(self.config,self.fake_run)
        self.assertEqual(output["full_ledger_qa"]["status"],"failed")
        self.assertEqual(output["modules"][1]["status"],"failed")

    def test_duplicate_canonical_id_blocks_full_qa(self):
        self.duplicate_id=True
        result=hub.one_cycle(self.config,self.fake_run)
        self.assertEqual(result["modules"][1]["status"],"failed")

    def test_missing_mapped_test_record_blocks_full_qa(self):
        self.missing_evidence=True
        result=hub.one_cycle(self.config,self.fake_run)
        self.assertEqual(result["modules"][1]["status"],"failed")

    def test_wrong_canonical_test_binding_blocks_full_qa(self):
        self.wrong_binding=True
        result=hub.one_cycle(self.config,self.fake_run)
        self.assertEqual(result["modules"][1]["status"],"failed")

    def test_large_full_qa_receipt_has_separate_bounded_limit(self):
        self.large_receipt=True
        result=hub.one_cycle(self.config,self.fake_run)
        self.assertEqual(result["modules"][1]["status"],"passed")
        report=self.state/"qa-results"/"results.json"
        with self.assertRaises(ValueError):
            hub.read_json(report,{})

    def test_stack_dump_retains_last_fifty_events_and_chained_anchor(self):
        hub.private_dir(self.state)
        for i in range(1,74):
            hub.append_history(self.state,i,"passed","2026-12-15T12:00:00+00:00")
        history=json.loads((self.state/"stack-dump.json").read_text())
        self.assertEqual(len(history["events"]),50)
        self.assertEqual(history["events"][0]["cycle"],24)
        self.assertEqual(history["events"][-1]["cycle"],73)
        self.assertRegex(history["anchor"],r"^[a-f0-9]{64}$")
        self.assertEqual(hub.validate_history(history),
                         history["events"][-1]["sha256"])

    def test_stack_dump_tamper_is_detected_before_next_event(self):
        hub.private_dir(self.state)
        hub.append_history(self.state,1,"passed","2026-12-15T12:00:00+00:00")
        h=json.loads((self.state/"stack-dump.json").read_text())
        h["events"][0]["state"]="failed"
        (self.state/"stack-dump.json").write_text(json.dumps(h))
        with self.assertRaisesRegex(ValueError,"integrity"):
            hub.append_history(self.state,2,"passed","2026-12-15T12:10:00+00:00")

    def test_stack_dump_cycle_regression_rejected(self):
        hub.private_dir(self.state)
        hub.append_history(self.state,3,"passed","2026-12-15T12:00:00+00:00")
        with self.assertRaisesRegex(ValueError,"regression"):
            hub.append_history(self.state,3,"passed","2026-12-15T12:00:00+00:00")

    def test_duplicate_process_lock_prevents_pm2_nohup_overlap(self):
        with hub.exclusive_worker(self.state):
            with self.assertRaises((BlockingIOError,OSError)):
                with hub.exclusive_worker(self.state):
                    pass

    def test_custom_env_file_is_literal_whitelisted_and_private(self):
        file=Path(self.temp.name)/"local.env"
        file.write_text("CYBRA_HUB_INTERVAL_SECONDS=600\nCYBRA_HUB_FULL_QA_EVERY=3\n"
                        "CYBRA_HUB_RUNNER=nohup\nCYBRA_HUB_STATE_DIR=runtime/hub\n")
        if os.name=="posix":file.chmod(0o600)
        settings=hub.load_config(file)
        self.assertEqual(settings["interval"],600)
        self.assertEqual(settings["full_qa_every"],3)
        self.assertEqual(settings["runner"],"nohup")
        self.assertEqual(settings["state_dir"],hub.ROOT/"runtime/hub")

    def test_malicious_env_is_never_evaluated(self):
        file=Path(self.temp.name)/"malicious.env"
        for value in ("600;rm -rf /","$(whoami)","`touch /tmp/foo`"):
            file.write_text("CYBRA_HUB_INTERVAL_SECONDS="+value+"\n")
            if os.name=="posix":file.chmod(0o600)
            with self.assertRaises(ValueError):
                hub.load_config(file)

    def test_unknown_env_secret_and_duplicates_rejected(self):
        file=Path(self.temp.name)/"untrusted.env"
        for body in (
            "CYBRA_HUB_API_TOKEN=sensitive\n",
            "CYBRA_HUB_INTERVAL_SECONDS=600\nCYBRA_HUB_INTERVAL_SECONDS=900\n",
            "CYBRA_HUB_STATE_DIR=../../other\n",
            "CYBRA_HUB_RUNNER=aws\n",
        ):
            file.write_text(body)
            if os.name=="posix":file.chmod(0o600)
            with self.assertRaises(ValueError):
                hub.load_config(file)

    def test_permissive_env_file_is_rejected(self):
        if os.name!="posix":self.skipTest("POSIX mode")
        file=Path(self.temp.name)/"world.env"
        file.write_text("CYBRA_HUB_INTERVAL_SECONDS=600\n")
        file.chmod(0o644)
        with self.assertRaisesRegex(ValueError,"0600"):
            hub.load_config(file)

    def test_termux_child_environment(self):
        prefix="/data/data/com.termux/files/usr"
        lib=prefix+"/lib/libtermux-exec.so"
        with patch.dict(os.environ,{"PREFIX":prefix,"TEMP":"/tmp/isolated",
                "LD_PRELOAD":lib,"GH_TOKEN":"hidden","PYTHONPATH":"untrusted",
                "LD_LIBRARY_PATH":"/tmp/foreign"},clear=True), patch.object(
                sys,"executable",prefix+"/bin/python"):
            env=hub.child_environment()
            self.assertEqual(env["LD_PRELOAD"],lib)
            self.assertEqual(env["LD_LIBRARY_PATH"],prefix+"/lib")
            self.assertEqual(env["TMPDIR"],"/tmp/isolated")
            self.assertNotIn("GH_TOKEN",env)
            self.assertNotIn("PYTHONPATH",env)
            os.environ["LD_PRELOAD"]=lib+":/tmp/foreign.so"
            self.assertNotIn("LD_PRELOAD",hub.child_environment())

    def test_non_termux_loader_environment_is_excluded(self):
        with patch.dict(os.environ,{"PREFIX":"/usr","LD_PRELOAD":"foreign",
                                   "LD_LIBRARY_PATH":"foreign"},clear=True):
            env=hub.child_environment()
            self.assertNotIn("LD_PRELOAD",env)
            self.assertNotIn("LD_LIBRARY_PATH",env)

    def test_child_python_resolves_git_revision(self):
        code=("import subprocess,sys; "
              "sys.exit(subprocess.check_output(['git','rev-parse','HEAD'],"
              " text=True).strip()!=sys.argv[1])")
        result=hub.run_command([sys.executable,"-c",code,hub.source_revision()])
        self.assertEqual(result["exit_code"],0)

    def test_status_does_not_expose_inherited_secrets(self):
        os.environ["PRIVATE_LEDGER_SECRET"]="NEVER_EMIT_THIS_SECRET"
        self.addCleanup(os.environ.pop,"PRIVATE_LEDGER_SECRET",None)
        status=hub.one_cycle(self.config,self.fake_run)
        self.assertNotIn("NEVER_EMIT_THIS_SECRET",json.dumps(status))
        self.assertNotIn("NEVER_EMIT_THIS_SECRET",(self.state/"stack-dump.json").read_text())

    def test_no_open_web_service_and_no_synthetic_live_claim(self):
        result=hub.one_cycle(self.config,self.fake_run)
        self.assertNotIn("token",json.dumps(result).lower())
        names={v["name"] for v in result["modules"]}
        self.assertIn("Ledger",names)
        self.assertIn("Smart Dump",names)
        self.assertIn("CYBRA Hub",names)
        self.assertEqual(result["production_golden_dump"],"unverified")
        self.assertEqual(result["github_actions_billing"],"not_used_for_local_cycles")


    def test_public_runtime_directory_is_not_chmodded_or_accepted(self):
        if os.name!="posix":
            self.skipTest("POSIX permissions")
        folder=Path(self.temp.name)/"public"
        folder.mkdir()
        folder.chmod(0o755)
        with self.assertRaisesRegex(ValueError,"0700"):
            hub.private_dir(folder)
        self.assertEqual(folder.stat().st_mode&0o777,0o755)

    def test_stale_full_qa_report_cannot_fake_success(self):
        hub.private_dir(self.state)
        folder=hub.private_dir(self.state/"qa-results")
        (folder/"results.json").write_text(json.dumps({
            "totals":{"passed":240,"failed":0,"skipped":0},
            "mapping":[{"status":"passed"}]*50
        }))
        def no_report(command,**kwargs):
            self.assertFalse("PRIVATE_LEDGER_SECRET" in kwargs["env"])
            return SimpleNamespace(returncode=0)
        result=hub.one_cycle(self.config,no_report)
        self.assertEqual(result["full_ledger_qa"]["status"],"failed")
        self.assertEqual(result["modules"][1]["status"],"failed")

    def test_actual_read_only_mapping_inventory_command_runs(self):
        report=hub.run_command([
            sys.executable,str(hub.ROOT/"qa/verify_ledger_inventory.py")
        ])
        self.assertEqual(report["status"],"passed")
        self.assertEqual(report["exit_code"],0)


if __name__=="__main__":
    unittest.main()
