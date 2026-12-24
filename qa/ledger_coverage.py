"""Run the Ledger-focused suites and report coverage of GitHub issue #26."""
import json
import os
import subprocess
import sys
import unittest
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SUITES = {
    "Incoming holds": ("qa", "test_incoming_hold_fixture.py"),
    "SQLite base": ("ledger/base", "test_ledger_db.py"),
    "Ledger contracts": ("ledger/base", "test_ledger_contracts.py"),
    "Ledger contracts CLI": ("ledger/base", "test_ledger_contracts_cli.py"),
    "Ledger recovery": ("ledger/base", "test_ledger_recovery.py"),
    "Board Ledger roundtrip": ("qa", "test_board_ledger_roundtrip.py"),
    "Board authenticated export offline": ("qa", "test_board_ledger_import.py"),
    "Board complete paged export offline": ("qa", "test_board_ledger_pages.py"),
    "Board revision-locked full export offline": ("qa", "test_board_ledger_verified.py"),
    "Board Ed25519 attested export offline": ("qa", "test_board_ledger_attested.py"),
    "Board Ed25519 pinned trust registry": ("qa", "test_ledger_source_trust.py"),
    "Ed25519 trust policy transition": ("qa", "test_ledger_trust_policy_transition.py"),
    "Read-only signed HTTPS Board agent": ("qa", "test_board_ledger_live_pull.py"),
    "Board-Ledger two-channel reconciliation": ("qa", "test_board_ledger_cross_channel_reconcile.py"),
    "Ledger signed encrypted cold snapshot": ("qa", "test_ledger_sealed_cold_snapshot.py"),
    "CYBRA Hub local PM2 nohup runtime": ("qa", "test_cybra_hub_supervisor.py"),
    "CYBRA Hub read-only local panel": ("qa", "test_cybra_hub_local_panel.py"),
    "Mapping contract": ("qa", "test_ledger_mapping_contract.py"),
    "Finance guard and fixture regression": ("qa", "test_finance*.py"),
    "Pool quote fixture": ("qa", "test_pool_fx_preview.py"),
    "Release advisory synthetic reconciliation": ("ops/ledger-release-review", "test_review.py"),
    "Ledger journal": ("modules/cybra_ledger", "test_*.py"),
    "Smart Dump fixtures": ("modules/smart_dump", "test_golden_fixture_dump.py"),
    "Portable Ledger media": ("qa", "test_ledger_portable_media.py"),
    "Portable Ledger transfer": ("qa", "test_ledger_portable_transfer.py"),
    "Node legacy bot pinned review": ("qa", "test_node_bot_fix_bridge.py"),
}
# Each row is one acceptance scenario. A test ID is listed only when the
# check exercises the named behavior. Unbound scenarios fail coverage.
MAPPING = {
    "Mapping": {
        "Component ID required": "test_ledger_mapping_contract.MappingContractTests.test_missing_component",
        "Implementation reference": "test_ledger_mapping_contract.MappingContractTests.test_implementation_reference",
        "Dependency reference": "test_ledger_mapping_contract.MappingContractTests.test_dependency_reference",
        "Test ID required": "test_ledger_mapping_contract.MappingContractTests.test_missing_tests",
        "Canonical inventory completeness": "test_ledger_mapping_contract.MappingContractTests.test_canonical_inventory_completeness",
        "Duplicate mapping IDs": "test_ledger_mapping_contract.MappingContractTests.test_duplicate",
        "Mapping ID required": "test_ledger_mapping_contract.MappingContractTests.test_missing_id",
        "INIT reference required": "test_ledger_mapping_contract.MappingContractTests.test_missing_init",
    },
    "INIT / Auto INIT": {
        "First startup": "test_ledger_db.LedgerInitTests.test_first_start_creates_verified_empty_schema",
        "Repeat startup": "test_ledger_db.LedgerInitTests.test_first_and_repeat_start_preserves_data",
        "Partial state": "test_ledger_db.LedgerInitTests.test_partial_schema_rejected_without_modification",
        "Dependency order": "test_ledger_db.LedgerInitTests.test_dependency_order", "Missing config": "test_ledger_db.LedgerInitTests.test_missing_config", "Rollback": "test_ledger_db.LedgerInitTests.test_init_rollback",
        "Restart recovery": "test_ledger_db.LedgerInitTests.test_restart_recovery",
        "Concurrent startup": "test_ledger_db.LedgerInitTests.test_concurrent_startup",
        "Interrupted startup": "test_ledger_db.LedgerInitTests.test_interrupted_startup",
        "Version compatibility": "test_ledger_db.LedgerInitTests.test_unsupported_version_rejected",
    },
    "Ledger core": {
        "Balances": "test_ledger_db.LedgerBaseTests.test_balances",
        "Sum invariant": "test_ledger_db.LedgerBaseTests.test_sum_invariant",
        "Atomic transfer": "test_ledger_db.LedgerBaseTests.test_atomic_transfer",
        "Append-only journal": "test_journal.LedgerTests.test_append_and_verify",
        "Duplicate journal sequence": "test_journal_regressions.JournalRegressionTests.test_duplicate_sequence_rejected_without_mutating_journal",
        "Concurrent journal writes": "test_journal_regressions.JournalRegressionTests.test_concurrent_writers_preserve_every_record",
        "Storage error and retry": "test_journal_regressions.JournalRegressionTests.test_storage_error_propagates_and_later_append_succeeds",
        "Reopen journal": "test_journal_regressions.JournalRegressionTests.test_reopen_preserves_chain_and_resumes_sequence",
    },
    "Escrow": {
        "Hold": "test_ledger_contracts.LedgerContractTests.test_hold",
        "Release": "test_ledger_contracts.LedgerContractTests.test_release",
        "Refund": "test_ledger_contracts.LedgerContractTests.test_refund",
        "Timeout": "test_ledger_contracts.LedgerContractTests.test_timeout",
        "Unauthorized release": "test_ledger_contracts.LedgerContractTests.test_unauthorized_release",
        "Repeat operation": "test_ledger_contracts.LedgerContractTests.test_repeat_operation",
        "Double debit": "test_ledger_contracts.LedgerContractTests.test_double_debit",
        "Mid-operation failure": "test_ledger_contracts.LedgerContractTests.test_mid_operation_failure",
    },
    "Bank sandbox": {
        "Inbound mock payment": "test_ledger_contracts.LedgerContractTests.test_inbound_mock_payment",
        "Outbound mock payment": "test_ledger_contracts.LedgerContractTests.test_outbound_mock_payment",
        "Pending payment": "test_ledger_contracts.LedgerContractTests.test_pending_payment",
        "Confirmed or rejected payment": "test_ledger_contracts.LedgerContractTests.test_confirmed_rejected_payment",
        "Webhook replay": "test_ledger_contracts.LedgerContractTests.test_webhook_replay",
        "Reconciliation": "test_ledger_contracts.LedgerContractTests.test_reconciliation",
    },
    "QR": {
        "Payload": "test_ledger_contracts.LedgerContractTests.test_qr_payload",
        "Account details": "test_ledger_contracts.LedgerContractTests.test_qr_account_details",
        "Amount and currency": "test_ledger_contracts.LedgerContractTests.test_qr_amount_currency",
        "Repeat scan": "test_ledger_contracts.LedgerContractTests.test_repeat_scan",
        "Confirmation by sandbox webhook": "test_ledger_contracts.LedgerContractTests.test_qr_confirmation_by_sandbox_webhook",
    },
    "Smart Dump": {
        "Checksum": "test_golden_fixture_dump.GoldenIntegrityTests.test_valid_manifest_and_hashes",
        "Backup and restore": "test_golden_fixture_dump.GoldenIntegrityTests.test_restore_both_histories_and_sqlite_integrity",
        "Corrupted dump": "test_golden_fixture_dump.GoldenIntegrityTests.test_modified_ledger_rejected",
        "Version compatibility": "test_golden_fixture_dump.GoldenIntegrityTests.test_unsupported_format_rejected_even_with_valid_checksum",
        "Interrupted restore": "test_golden_fixture_dump.GoldenIntegrityTests.test_restore_failure_hides_partial_output",
    },
}


COMPONENTS = {
    "Mapping": ("mapping", "qa/verify_ledger_inventory.py", None),
    "INIT / Auto INIT": ("init", "ledger/base/ledger_db.py", None),
    "Ledger core": ("core", "ledger/base/ledger_db.py", None),
    "Escrow": ("escrow", "ledger/base/ledger_contracts.py", None),
    "Bank sandbox": ("bank", "ledger/base/ledger_contracts.py", None),
    "QR": ("qr", "ledger/base/ledger_contracts.py", None),
    "Smart Dump": ("dump", "modules/smart_dump/golden_fixture_dump.py", None),
}


# Issue #27 requires a real Ledger synchronization and repair pipeline.
# Journal corruption rejection and fixture restoration do not exercise it.
LEDGER_AUTOFIX_BLOCKER = (
    "Existing NEURO classification and MIT-licensed Binary Fix verification "
    "are integrated with pinned, isolated SQLite Ledger recovery via "
    "ledger/base/ledger_recovery.py, tested by test_ledger_recovery.py. "
    "The restored candidate is independently checked for Ledger, Escrow, "
    "Bank Sandbox and QR integrity. Autonomous source patch creation, "
    "Parliament approval, live application/rollback and production Golden "
    "Smart Dump are NOT implemented or certified by the local gate."
)


DEPENDENCY_PATHS = {
    "Mapping": ("qa/ledger_coverage.py", "qa/test_ledger_mapping_contract.py"),
    "INIT / Auto INIT": ("ledger/base/verify_ledger_db.py",),
    "Ledger core": ("modules/cybra_ledger/journal.py", "ledger/base/verify_ledger_db.py"),
    "Escrow": ("ledger/base/ledger_db.py", "ledger/base/verify_ledger_contracts.py"),
    "Bank sandbox": ("ledger/base/ledger_db.py", "ledger/base/verify_ledger_contracts.py"),
    "QR": ("ledger/base/ledger_db.py", "ledger/base/verify_ledger_contracts.py"),
    "Smart Dump": ("modules/cybra_ledger/journal.py", "modules/smart_dump/smart_dump.py",
                   "ledger/base/ledger_recovery.py", "ledger/base/verify_ledger_contracts.py"),
}


def markdown_link(label, url):
    return f"[{label}]({url})" if url else "—"


class Results(unittest.TextTestResult):
    def __init__(self, *args):
        super().__init__(*args)
        self.records = {}

    def addSuccess(self, test):
        super().addSuccess(test)
        self.records[test.id()] = {"status": "passed"}

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.records[test.id()] = {"status": "failed", "detail": self.failures[-1][1]}

    def addError(self, test, err):
        super().addError(test, err)
        self.records[test.id()] = {"status": "failed", "detail": self.errors[-1][1]}

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.records[test.id()] = {"status": "skipped", "detail": reason}

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            self.records[test.id()] = {
                "status": "failed",
                "detail": self._exc_info_to_string(err, subtest),
            }


def suite_complete(result):
    return (result.testsRun > 0 and result.wasSuccessful()
            and not result.skipped and not result.expectedFailures
            and len(result.records) == result.testsRun)


def main(output):
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    run_id = os.getenv("GITHUB_RUN_ID")
    server = os.getenv("GITHUB_SERVER_URL", "https://github.com")
    repository = os.getenv("GITHUB_REPOSITORY", "Lubnysash1980/cybra-node")
    repository_url = f"{server}/{repository}"
    run_url = f"{repository_url}/actions/runs/{run_id}" if run_id else None
    source_base = f"{repository_url}/blob/{commit}"
    report = {
        "commit": commit, "time": datetime.now(timezone.utc).isoformat(),
        "run_url": run_url, "tests": {}, "mapping": [],
        "ledger_autofix": {"status": "blocked", "detail": LEDGER_AUTOFIX_BLOCKER},
    }
    successful = True
    for component, (directory, pattern) in SUITES.items():
        path = str(ROOT / directory)
        sys.path.insert(0, path)
        try:
            tests = unittest.TestLoader().discover(path, pattern)
            result = unittest.TextTestRunner(resultclass=Results, verbosity=2).run(tests)
        finally:
            sys.path.remove(path)
        successful &= suite_complete(result)
        if report["tests"].keys() & result.records.keys():
            successful = False
        for test_id, record in result.records.items():
            module = test_id.split(".", 1)[0]
            test_path = f"{directory}/{module}.py"
            test_url = f"{source_base}/{test_path}" if (ROOT / test_path).is_file() else None
            report["tests"][test_id] = {"component": component, "url": test_url, **record}

    counts = Counter(record["status"] for record in report["tests"].values())
    report["totals"] = {status: counts[status] for status in ("passed", "failed", "skipped")}
    report["totals"]["total"] = sum(counts.values())
    for component, scenarios in MAPPING.items():
        component_id, source, blocker = COMPONENTS[component]
        for index, (scenario, test_id) in enumerate(scenarios.items(), 1):
            outcome = report["tests"].get(test_id, {})
            report["mapping"].append({
                "id": f"ledger.{component_id}.{index:02d}",
                "component": component, "source": source, "scenario": scenario, "test": test_id,
                "source_url": f"{source_base}/{source}" if source else None,
                "dependency_urls": [
                    f"{source_base}/{path}" for path in DEPENDENCY_PATHS.get(component, ())
                ],
                "test_url": outcome.get("url"),
                "run_url": run_url if outcome else None,
                "blocker": blocker if not test_id else None,
                "status": outcome.get("status", "missing"),
            })
    roundtrip = report["tests"].get("test_board_ledger_roundtrip.BoardLedgerRoundtrip.test_all_mapping_ids_roundtrip", {})
    report["board_roundtrip"] = roundtrip.get("status", "missing")
    board_adapter = report["tests"].get(
        "test_board_ledger_import.AuthenticatedBoardOfflineImportTests.test_real_board_envelope_and_privacy_preserving_roundtrip", {})
    report["board_export_adapter"] = {
        "status": "verified_offline" if board_adapter.get("status") == "passed" else "unverified",
        "board_repo": "Lubnysash1980/cybra-ads",
        "format": "/ledger/export.json v1 (max 100); /ledger/export-page.json v2 (keyset pages)",
        "real_server_account_sync": "unverified",
        "limit": "v1 rejects hasMore=true; v2 requires complete cursor chain with pinned page manifest; no private export in CI",
    }
    paged_adapter = report["tests"].get(
        "test_board_ledger_pages.BoardPagedLedgerTests.test_import_all_245_orders_and_independent_roundtrip", {})
    report["board_paged_adapter"] = {
        "status": "verified_offline" if paged_adapter.get("status") == "passed" else "unverified",
        "real_live_board_connection": "unverified",
        "cross_request_snapshot_consistency": "unverified",
        "source": "cybra-ads/src/ledger-live.mjs /ledger/export-page.json schema=2",
    }
    verified_v3 = report["tests"].get(
        "test_board_ledger_verified.BoardVerifiedBundleTests.test_complete_245_order_revision_import_and_independent_check", {})
    report["board_revision_checked_bundle"] = {
        "status": "verified_offline" if verified_v3.get("status") == "passed" else "unverified",
        "source": "cybra-ads /ledger/export-verified.json schema=3",
        "account_live_sync": "unverified",
        "server_signature": "unverified",
        "source_consistency": "SHA-256 rechecked per request and at finalize, bounded 2000 records",
        "max_records": 2000,
    }
    signed_attestation = report["tests"].get(
        "test_board_ledger_attested.SignedBoardSourceTests.test_real_signature_245_order_to_ledger_and_independent_audit", {})
    report["board_ed25519_attestation"] = {
        "status": "verified_ephemeral_ci_key" if signed_attestation.get("status") == "passed" else "unverified",
        "server_signing_credential_configured": "unverified",
        "production_trusted_public_key_provisioned": "unverified",
        "live_authenticated_export_verified": "unverified",
        "source": "cybra-ads /ledger/export-attested.json",
    }
    trusted_registry = report["tests"].get(
        "test_ledger_source_trust.LedgerSourceTrustRegistryTests.test_active_key_import_and_independent_audit_245_orders", {})
    report["board_ed25519_trust_registry"] = {
        "status": "verified_ephemeral_ci_policy" if trusted_registry.get("status") == "passed" else "unverified",
        "trusted_production_policy_installed": "unverified",
        "revoked_key_rejection": "tested_offline",
        "fingerprint_pinning": "tested_offline",
        "live_account_sync": "unverified",
        "source": "qa/ledger_source_trust.py",
    }
    trust_transition = report["tests"].get(
        "test_ledger_trust_policy_transition.LedgerTrustPolicyTransitionTests.test_stage_immutable_transition_and_verify_receipt", {})
    report["ed25519_trust_transition"] = {
        "status": "verified_offline" if trust_transition.get("status") == "passed" else "unverified",
        "owner_review": "required_before_activation",
        "independent_prev_and_next_policy_pins": "required",
        "production_trust_state_activated": "unverified",
        "rollback_resistance": "verified_for_explicit_transition_only",
        "source": "qa/ledger_trust_policy_transition.py",
    }
    https_agent = report["tests"].get(
        "test_board_ledger_live_pull.BoardLiveSignedPullTests.test_full_245_record_agent_flow_imports_and_independently_verifies", {})
    report["board_https_agent"] = {
        "status": "verified_mock_transport" if https_agent.get("status") == "passed" else "unverified",
        "actual_server_service_token_provisioned": "unverified",
        "real_https_customer_export_checked": "unverified",
        "signed_output_journal": "covered_by_ci",
        "financial_posting": False,
        "source": "qa/board_ledger_live_pull.py",
    }
    cross_channel = report["tests"].get(
        "test_board_ledger_cross_channel_reconcile.LedgerCrossChannelReconcileTests.test_real_245_row_content_match_against_independently_verified_signed_journal", {})
    report["board_two_channel_reconciliation"]={
        "status":"verified_fixture_two_channel" if cross_channel.get("status")=="passed" else "unverified",
        "live_independent_browser_capture":"unverified",
        "production_account_source_match":"unverified",
        "signer_authenticated":"ephemeral_test_keys_only",
        "source":"qa/board_ledger_cross_channel_reconcile.py",
    }
    cold_restore = report["tests"].get(
        "test_ledger_sealed_cold_snapshot.LedgerSealedColdSnapshotTests.test_245_orders_encrypted_snapshot_and_full_signed_journal_restore", {})
    report["ledger_encrypted_cold_storage"]={
        "status":"verified_ephemeral_aes_key_ci" if cold_restore.get("status")=="passed" else "unverified",
        "encrypted_signed_order_copy":"AES-256-GCM",
        "owner_held_key_installed_on_real_media":"unverified",
        "usb_sd_restore_verified":"unverified",
        "production_golden_smart_dump":"unverified",
        "bank_balances_custodied":False,
        "source":"qa/ledger_sealed_cold_snapshot.py",
    }
    for row in report["mapping"]:
        row["board_fixture_id"] = row["id"]
        row["run_url"] = run_url
        row["test_result"] = row["status"]
        row["fixture_roundtrip_status"] = report["board_roundtrip"]
        row["board_sync_status"] = "unverified"
        row["board_offline_adapter_status"] = report["board_export_adapter"]["status"]
        row["board_paged_adapter_status"] = report["board_paged_adapter"]["status"]
        row["board_revision_checked_status"] = report["board_revision_checked_bundle"]["status"]
        row["board_signed_source_status"] = report["board_ed25519_attestation"]["status"]
        row["board_trust_registry_status"] = report["board_ed25519_trust_registry"]["status"]
        row["board_trust_transition_status"] = report["ed25519_trust_transition"]["status"]
        row["board_https_agent_status"] = report["board_https_agent"]["status"]
        row["board_two_channel_status"] = report["board_two_channel_reconciliation"]["status"]
        row["cold_encrypted_snapshot_status"] = report["ledger_encrypted_cold_storage"]["status"]
    coverage = Counter(row["status"] for row in report["mapping"])
    report["mapping_coverage"] = dict(coverage)
    from qa.verify_ledger_inventory import validate_inventory
    inventory_errors = validate_inventory(report["mapping"])
    unique_tests = len({row["test"] for row in report["mapping"] if row["test"]})
    report["inventory_errors"] = inventory_errors
    report["distinct_mapped_tests"] = unique_tests
    accepted = successful and not inventory_errors and coverage["passed"] == len(report["mapping"])
    report["qa_passed"] = accepted
    output.mkdir(parents=True, exist_ok=True)
    (output / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# Ledger QA", "", f"Commit: `{commit}`",
        f"Time: {report['time']}", f"Run: {run_url or 'local'}", "",
        f"Tests: {counts['passed']} passed, {counts['failed']} failed, {counts['skipped']} skipped.",
        f"Mapping: {coverage['passed']}/{len(report['mapping'])} passed, {coverage['missing']} missing.",
        f"Distinct mapped tests: {unique_tests}. QA: {'PASS' if accepted else 'FAIL'}.",
        *[f"Inventory error: {error}" for error in inventory_errors],
        "", "| ID | Component | Scenario | Component code | Dependencies | Test | Run | Status | Blocker |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in report["mapping"]:
        source_link = markdown_link("Code", row["source_url"])
        dependency_links = ", ".join(
            markdown_link(url.rsplit("/", 1)[-1], url) for url in row["dependency_urls"]
        ) or "—"
        test_link = markdown_link(row["test"], row["test_url"])
        run_link = markdown_link("CI", row["run_url"])
        status = "FAIL (missing)" if row["status"] == "missing" else row["status"]
        lines.append(
            f"| {row['id']} | {row['component']} | {row['scenario']} | {source_link} | {dependency_links} | {test_link} | {run_link} | {status} | {row['blocker'] or '—'} |"
        )
    lines.extend(["", "## Ledger sync and AutoFix (#27)", "", LEDGER_AUTOFIX_BLOCKER])
    summary = "\n".join(lines) + "\n"
    (output / "summary.md").write_text(summary, encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
            handle.write(summary)
    print(summary)
    return 0 if accepted else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
