# CYBRA integration readiness — Ledger SDK / Smart Dump (PR #29)

Status: **STAGING / NOT PRODUCTION READY**. This branch is a preparation package for CYBRA integration, not authorization to move real funds or enable automatic restore.

## Component mapping

| Component | Integration contract | Evidence / current limitation |
| --- | --- | --- |
| Ledger SDK | Source ledger account `ledger_sdk`, destination pool IDs, positive integer minor units, unique request ID | `qa/test_ledger_payment_contract_spec.py` is a synthetic contract; no production SDK transport verified |
| Ledger Pool | Ledger-to-pool and pool-to-pool transfer; balance conservation; idempotency | Synthetic tests only; no live settlement evidence |
| Secure transport | Verified TLS, authenticated peer, valid signature, authorization, allowed destination, matching currency, non-expired request | Boolean acceptance model only; real TLS/certificate/signature validation not integrated |
| Escrow / hold | Verified funding, seller proof and buyer confirmation; disputed funds remain held | Synthetic state machine only |
| QR payment | QR generation is not proof of bank or chain settlement | Synthetic negative assertion only |
| Ledger Smart Dump | Deterministic snapshot, SHA-256 integrity, corruption and duplicate transaction rejection | `qa/test_ledger_sdk_smart_dump_integrity.py`; does not prove authenticity or full journal completeness |
| Stake Dump / Binary Smart Dump | Fail-closed restore dispatch, shell interfaces, dump integrity checks | `qa/test_stake_dump_interface.py`, `qa/test_stake_dump_restore_dispatch.py`; Binary Smart Dump Fix compatibility not established |
| PM2 / cron / Termux | Assessment-only restore, no unattended mutation | `bin/cybra_autorestore.sh` deliberately blocks apply until atomic rollback and runtime verification exist |
| CYBRA site / Hub / board | Read-only integration status and module links; no live wallet actions | Site integration and UI acceptance not verified |

## V1 acceptance policy (mapping-aligned)

- **Minimum test inventory: 3,000 distinct executable tests** across the agreed CYBRA V1 scope, not a target or proof of readiness by itself. Count discovered tests from CI reports, deduplicate parameterized cases, and publish per-component totals. Current total is **not measured**, so the threshold is **not verified**.
- **Interface version:** V1 must publish a versioned SDK/Pool/Smart Dump interface contract, supported operations, request/response schemas, errors, compatibility matrix and upgrade behavior. The version is a proposed acceptance label until an implementation and release are verified.
- **Coverage gate:** each mapping requirement needs traceable positive, negative, security, recovery and integration tests where applicable; synthetic tests remain labeled synthetic.
- **Release gate:** no V1 production-ready designation until the 3,000-test minimum is measured, mapped requirements pass real integration tests, final commit CI is green, and the operator approves merge/deployment.
- **Scope boundary:** 3,000 tests must not be manufactured through duplicate assertions or trivial parameter changes. The test count alone cannot validate funds, cryptography or disaster recovery.

## Required gates before production integration

1. Bind tests to real Ledger SDK and Pool modules, including ledger journal reconciliation, atomic debit/credit, concurrency and durable idempotency.
2. Test mutual TLS or authenticated encrypted transport, certificate trust, signed payloads, nonce/expiry, key rotation and unauthorized destinations using real adapters.
3. Integrate updated Binary Smart Dump Fix with Ledger Smart Dump and verify compatibility, signed/trusted manifest, snapshot freshness and rollback prevention.
4. Validate corrupted/missing/old dumps, atomic restore, recovery after interruption, PM2/cron/Termux isolation, and no changes to balances on failed restore.
5. Verify actual escrow holds, QR settlement evidence and no double spend with isolated integration infrastructure.
6. Require green CI on the final commit, independent security review and explicit deployment approval. Keep the PR draft until all production gates pass.

## Safe CYBRA integration sequence

1. Add **Ledger SDK**, **Ledger Pool**, **Ledger Smart Dump**, **Stake Dump** and **Binary Smart Dump** as staging components in CYBRA Hub.
2. Display readiness and CI evidence; leave send/withdraw/restore controls disabled until the corresponding production gate is verified.
3. Add the read-only mapping to the site. Do not enable token transfers, payment collection, or unattended restore from this branch.
4. After adapter-level tests, review, and rollback plan, create a separate deployment PR. Do not conflate synthetic green CI with production readiness.

PR: https://github.com/Lubnysash1980/cybra-node/pull/29
CI: https://github.com/Lubnysash1980/cybra-node/pull/29/checks
