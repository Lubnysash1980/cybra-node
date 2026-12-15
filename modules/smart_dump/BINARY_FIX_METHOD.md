# CYBRAFIX Binary Smart Dump — operational method notice

This document accompanies the MIT LICENSE in this directory. It describes
the project's required development and verification workflow; it does **not**
change, replace, or add legal conditions to the MIT License.

## Required verification method for CYBRA and Ledger

1. Record a reproducible failure and immutable, trusted baseline.
2. Verify manifest and SHA-256 before attempting a sandbox restore.
3. Restore into isolated staging; preserve the source and original artifacts.
4. Verify the staged candidate against the trusted baseline.
5. Repeat synchronization using stable event IDs; reject duplicates and conflicts.
6. Run unit, module, integration, rollback and regression tests in CI against
   the exact commit SHA. Keep run URLs and failure evidence.
7. On any failure, block application, diagnose, stage a new candidate and
   repeat verification. Never label an untested change as fixed.
8. Require independent review and the existing approval / 3% evolution gates
   before any separate, authorized application.

## Implementation references

- `binary_fix_recovery.py`: fail-closed synthetic recovery verification.
- `test_binary_fix_recovery.py`: integrity, failed tests, duplicate sync and
  non-mutation regression tests.
- `.github/workflows/smart-dump.yml`: CI gate.
- Mapping: `Lubnysash1980/cybra-node` issue #17; original Smart Dump PR #18; merged integration PR #30.

The current verifier **does not** autonomously patch software, atomically
replace live state, execute shell commands, handle credentials, move assets,
or deploy to production. Passing isolated CI does not prove live recovery.

## License

The accompanying source code is distributed under the MIT License in
`LICENSE`. This notice is engineering documentation, not a license amendment.


## AutoFix reference case — PR #55 / Windows SQLite (2026-12-14)

Case ID: AF-PR55-WIN32 (operational example, not a new acceptance scenario).
Classification: human/assistant-directed repair with automated CI verification; reference workflow for future autonomous repair, NOT evidence of autonomous NEURO patching.

1. Detect: head `78c948c8ebdc15118f5db0e35ddc73ec21fd1c50`, [failed cross-platform run](https://github.com/Lubnysash1980/cybra-node/actions/runs/49403183941/job/152058266551), Windows command `python ledger/base/integrate_ledger_platforms.py`; WinError 32 on temporary ledger.sqlite3 cleanup. Linux/macOS passed.
2. Diagnose: SQLite connection context managers commit/rollback but do not close handles. Preserve failing revision and logs; no verified pre-repair binary snapshot or automatic rollback was demonstrated in this case.
3. Repair: [b7dbfb5](https://github.com/Lubnysash1980/cybra-node/commit/b7dbfb503bdab01207c33fa8eee8e17722065c3a) explicitly closes source, destination and verification connections using contextlib.closing; existing tests unchanged.
4. Verify exact repaired head: [cross-platform](https://github.com/Lubnysash1980/cybra-node/actions/runs/49403687682), [mapping and isolated AutoFix](https://github.com/Lubnysash1980/cybra-node/actions/runs/49403687883), [base/storage](https://github.com/Lubnysash1980/cybra-node/actions/runs/49403687655), [Node](https://github.com/Lubnysash1980/cybra-node/actions/runs/49403687569) — all four successful.
5. Integrate: [PR #55](https://github.com/Lubnysash1980/cybra-node/pull/55) merged at `31e0c2a175abeb9115e694ea3a1d7baee3f0192c`. Main CI must be checked independently; PR evidence alone does not close acceptance.
6. Reuse: `ledger/base/verify_autofix.py` invokes original NEURO classification and Binary Fix verification in an isolated fixture; `.github/workflows/ledger-mapping-sync.yml` executes it. For autonomous execution, require authorized real target scope, trusted pre-repair snapshot, actual NEURO patch/approval, original regression and independent verification, rollback on failure, same-head CI and Main verification. Continue independent mapped work during CI. Never claim autonomous repair or Golden Smart Dump from this example.

Main CI evidence at documentation capture: Ledger cross-platform integration: queued (run 49404410356); Node.js CI: success (run 49404410357); Ledger Python Base and Storage: success (run 49404410347); Ledger mapping sync and integrity: success (run 49404410345).

Companion mapping: [ledger/base/LEDGER_MAPPING.md](https://github.com/Lubnysash1980/cybra-node/blob/main/ledger/base/LEDGER_MAPPING.md).


## Ledger 50-ID acceptance case — AF-PR58-IMPORT (2026-12-15)

This is a **manual, verified source repair example** fed back into both the
[Ledger mapping](../../ledger/base/LEDGER_MAPPING.md) and Fix method.
It does not demonstrate automatic software patching by NEURO, automatic
Binary Smart Dump restoration, production snapshots or wallet recovery.

- Original command: `python -B qa/verify_ledger_inventory.py`.
- Failed exact head: `e9d00639a79800ae498311f2af1909c46f2b69f1`;
  [GitHub run 49472294753](https://github.com/Lubnysash1980/cybra-node/actions/runs/49472294753).
- Observed failure: `ModuleNotFoundError: No module named 'qa'` from the
  independent inventory checker; the standalone script inherited `qa/`
  rather than the repository root on Python's import path.
- Minimal patch: `da8091d1656e7e77c73ca23b25d1fffcf2346cb7` adds the
  resolved repository root to `sys.path` before importing the canonical map.
- Rerun evidence: [Ledger QA run 49472452377](https://github.com/Lubnysash1980/cybra-node/actions/runs/49472452377):
  independent inventory checked 50 references; 88 tests passed and all
  50/50 scenarios had passing mapped tests. Cross-platform/Main checks must
  be verified separately on the exact final integration head.
- Repair classification: human-directed, reviewed GitHub code change.
  Existing licensed Binary Fix and NEURO interface verification remains the
  proper prerequisite for autonomous repair. No pre-repair binary snapshot or
  autonomous rollback was performed in this import-failure case.


## Ledger real SQLite recovery rehearsal (PR #59)

The original MIT-licensed `binary_fix_recovery.py:verify_recovery` and
`module_500_neuro/evo_cycle.py:classify_recovery` are reused from
`ledger/base/ledger_recovery.py`, with real `ledger_storage.restore`,
independent base/storage SQLite verifiers and the original `SmartDump`
checkpoint journal. This is an **isolated new-file restore from an externally
pinned SHA-256**, not software patching or automatic live rollback.

`ledger/base/test_ledger_recovery.py` injects corrupted snapshots, invalid
pins, existing targets, NEURO retry exhaustion, post-restore tampering,
as well as real subprocess CLI and verified recovery. Both Ledger QA and
the mapping CI execute this test and must pass on the same head SHA.

An original `SmartDump` `candidate_verified` event establishes only
that the *isolated candidate* matches the pinned source and independent
checks pass. The method does not emit an approval, modify source code or
release funds. Autonomous patch application, physical cold storage,
production Golden Dump, Parliament approval and real-money transactions
remain outside this isolated safety gate.


### AF-PR59-STAGED-SHA — caught by injected corruption regression

- Original mapped recovery integrity: `ledger.dump.02` (restore) and
  `ledger.dump.03` (corrupted dump rejection), with additional regression
  `ledger/base/test_ledger_recovery.py::test_binary_gate_rejection_rolls_back_isolated_candidate`.
- Failure command: `python -m unittest discover -s ledger/base -p
  'test_ledger_recovery.py' -v`. Exact failed head
  `a6c4b27a21da08d019a2ee86d70c435e7266a1a3`, ledger mapping
  [run 49473502548](https://github.com/Lubnysash1980/cybra-node/actions/runs/49473502548),
  Ledger QA [run 49473502637](https://github.com/Lubnysash1980/cybra-node/actions/runs/49473502637).
- Fault: after a restored file was created, the fault-injection test altered its
  bytes; the code trusted the SHA-256 reported by the storage function and
  allowed `sqlite3.DatabaseError: file is not a database` to arise before
  Binary Fix's intended candidate check. The candidate was still rolled back,
  but error handling and post-publication hash verification were insufficient.
- Source repair: `5f6caea3536bce7a59a748753bd223c3841ab65c` now independently
  hashes the **actual candidate file** before any SQLite parser and fails
  closed if changed, deleting only that isolated new candidate. No regression
  test was weakened.
- NEURO classification and licensed Binary Fix are reused; the patch was
  assistant-directed, **not autonomously applied by NEURO**. No real wallet,
  production snapshot or secrets were used. Latest exact-head CI is the
  acceptance gate; verify post-merge Main separately.


## AF-LEDGER-EXT-RESTORE — integrity extension (2026-12-15)

Mapping dependency under existing canonical IDs (unchanged, still 50):
`ledger.dump.02` (backup/restore) and `ledger.dump.03` (corrupted dump),
plus `ledger.escrow.01-.08`, `ledger.bank.01-.06`, `ledger.qr.01-.05`.

- Real runtime: `ledger/base/ledger_recovery.py`; original licensed
  `modules/smart_dump/binary_fix_recovery.py` and
  `modules/module_500_neuro/evo_cycle.py` remain unmodified.
- Independent data validators: `ledger/base/verify_ledger_db.py`,
  `ledger/base/verify_ledger_storage.py`, and
  `ledger/base/verify_ledger_contracts.py`.
- Regression script: `ledger/base/test_ledger_recovery.py`, executed by
  `qa/ledger_coverage.py` and `.github/workflows/ledger-mapping-sync.yml`.
  It creates genuine temporary SQLite v1 + additive escrow/bank/QR tables,
  confirms QR via an **offline mock** webhook, snapshots with
  `ledger_storage.snapshot`, pins SHA-256, restores to a distinct destination,
  and independently verifies all contract rows and an immutable byte match.
- Negative tests create an **externally pinned, physically valid SQLite
  snapshot with deliberately invalid semantic data**, including QR
  confirmation without a bank mock, mismatched QR payment amount and partial
  extension schema. These must fail **before** any candidate is published
  or repair checkpoint is created. Existing base-only backups must still pass.
- Required gate: source and restored candidate must both have a complete
  valid extension schema (or both be base-only). A valid SHA-256 alone never
  proves escrow/bank/QR consistency. Negative balances are forbidden by the
  existing independent base verifier. No simulated bank confirmation credits
  a real Ledger account. NEURO decides only candidate classification; Binary
  Fix still only certifies an isolated identical candidate, not live patches.
- No change to real-bank/payment authorization, device encryption/SD,
  NFC, actual live asset funding, externally audited Golden Dump, Parliament
  approval or autonomous production deployment is claimed.
- After CI completes on the exact head and merge SHA, attach workflow/run
  evidence in PR. CI success means local-sandbox integrity proof only.
