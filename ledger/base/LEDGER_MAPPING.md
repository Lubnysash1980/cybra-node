# CYBRA Ledger — source-of-truth path mapping (2026-12-14)

Repository: `Lubnysash1980/cybra-node`
Target branch: `main`
Integration branch: `feat/ledger-mapping-ci-sync-20261214`

| Layer | Repository-relative path | Role |
|---|---|---|
| 1. Tests | `ledger/base/test_ledger_db.py` | Unit regression checks |
| 2. Real | `ledger/base/ledger_db.py` | SQLite ledger CLI and accounting |
| 3. Independent verification | `ledger/base/verify_ledger_db.py` | Read-only database verifier |
| 4. Integrity + synchronization | `ledger/base/sync_ledger_mapping.py` | Runs test, real CLI, verifier, SQLite integrity and SHA-256 |
| 5. CI for PR and main | `.github/workflows/ledger-mapping-sync.yml` | Invokes layer 4 on PR and push to main |
| 6. Multiprocessing test | `ledger/base/test_ledger_multiprocessing.py` | Four-process SQLite stress, mandatory in the mapping gate |
| 7. Multiprocessing verifier | `ledger/base/verify_ledger_multiprocessing.py` | Independent read-only integrity verification invoked by the stress test |

Run from repository root: `python ledger/base/sync_ledger_mapping.py`.

The numbered table is the executable path inventory. The gate must read this table, reject missing/duplicate/invalid rows or absent files, execute the mapped base tests, real CLI, independent verifier and multiprocessing test, and report the mapping SHA-256. This is a base implementation gate, not proof of all 50 acceptance scenarios.

**Merge rule:** only merge after CI success on the PR head; after merge, verify the new `main` commit's CI run. PR success is not proof that the post-merge main run succeeded.

**Scope limitations:** current smoke uses an empty database and does not prove populated-transfer invariants, multiprocessing, storage/restore, device/SD, payments or Golden Smart Dump. Storage implementation and its own workflow are proposed in separate PR #54, not part of this mapping gate until merged and independently verified. No real-money operations.

**Status:** source paths verified in the integration branch; post-merge CI and end-to-end integrity are pending. Do not mark completed until observed workflow success.

## Multiprocessing layer
- Test script: `ledger/base/test_ledger_multiprocessing.py`
- CI execution: `.github/workflows/ledger-cross-platform.yml`, step `Multiprocessing SQLite integrity stress`
- Current test: 4 processes; 16 concurrent account creations; 16 concurrent unfunded transfers must all be rejected; independent verifier and zero event/entry assertion.
- Funded local contention and exactly-once replay tests added at `86077378a89001354f36a3d13870677b8179e342`; [mapping CI](https://github.com/Lubnysash1980/cybra-node/actions/runs/49344043962) and [base/storage CI](https://github.com/Lubnysash1980/cybra-node/actions/runs/49344043998) passed on that revision. Cross-platform results and production settlement are not confirmed.

## Mandatory execution policy — parallel work without idle waiting

- Read the existing canonical 50-scenario inventory and this implementation mapping before choosing work. Preserve scenario IDs and do not replace functional requirements with storage-only checks.
- For a missing implementation, test, verifier, integration or dependency required by the mapping, first search existing modules and reuse them; if absent, implement it beside its related code, bind it to the existing scenario ID and verify it. Preserve dependency order within each scenario and use parallel execution only for independent tasks. Newly discovered required gaps are added to the same mapping with their evidence and status, not a duplicate inventory.
- For every scenario: add or repair the test, implement the real code beside it, run the independent verification script, record results and fix defects. Use multiprocessing for independent work and contention checks; never run conflicting writes to the same files or branch concurrently.
- While a CI run is queued or running, switch to another independent unresolved mapping item (INIT, core functions, escrow, QR/NFC, custody integration, device checks, recovery). Do not wait idly or repeatedly ask the owner for the next mapped task.
- Use separate branches or isolated workspaces for independent changes when necessary so the revision being tested remains identifiable. Record the exact commit, test run and verifier output; stale CI does not authorize a newer revision.
- After required tests and independent verification pass on the same head, integrate into main; execute the main-specific verification and regression checks on the actual merge SHA. Diagnose failures and repeat before marking that item complete. No Golden Smart Dump or live readiness claim before all mandatory gates pass.
- This is an execution policy, not proof of a running autonomous agent or all 50 acceptance scenarios being implemented.

## Mandatory Fix Binary Smart Dump / NEURO error-repair gate

For every failed mapped test, real script, independent verifier, multiprocessing check, integration or Main regression:

1. Record the original mapping scenario ID, failing command, exact commit SHA, workflow/run/job, sanitized error and reproducible evidence in the existing mapping/error journal.
2. Route the diagnosis and repair through the existing licensed **Fix Binary Smart Dump** module and its NEURO component. Locate and verify their actual source, license, version and callable interface before invocation; do not create a duplicate repair module or substitute a mock and report it as real execution.
3. Preserve a verified pre-repair snapshot; diagnose the cause, apply the smallest corrective patch on an isolated branch, and verify the binary dump manifest, SHA-256 and restore integrity. Never copy wallet keys, credentials or financial data into diagnostic artifacts.
4. Execute the original failing test, the real script, adjacent independent verification layers and multiprocessing checks again. Record before/after evidence and exact revision. If repair fails, preserve the failure, roll back the isolated patch safely and retry diagnosis; never weaken a test to force a pass.
5. Integrate into Main only after all required checks on the same head are green. Verify the actual Main revision with its verification scripts. Continue independent mapped tasks while CI is running.
6. A module invocation alone does not close a scenario. Missing/unavailable Fix Binary Smart Dump or NEURO integration must be recorded as a blocker, not a successful repair. Golden Smart Dump remains gated on full verified acceptance.

Status: mandatory policy added per owner instruction; the licensed module's concrete NEURO interface and automatic invocation from the Ledger pipeline are not yet verified.

## Execution queue — ordered, no duplicate scripts
1. **ACTIVE — multiprocessing:** `ledger/base/test_ledger_multiprocessing.py` through `.github/workflows/ledger-cross-platform.yml`; verify Linux/Windows/macOS runs, repair failures, then extend with funded simultaneous transfers and idempotency under contention.
2. **NEXT — PR #55 CI gate:** `ledger/base/sync_ledger_mapping.py`, `ledger/base/integrate_ledger_platforms.py`, `.github/workflows/ledger-mapping-sync.yml`; merge only after successful PR checks; verify CI again on the actual main SHA.
3. **STORAGE PR CI PASSED — PR #54:** existing `ledger/base/ledger_storage.py`, `test_ledger_storage.py`, `verify_ledger_storage.py`; corruption error contract repaired, local storage tests and PR storage workflow passed. Merged into main at `d21c74e25d0e8e8884edfbe71687fbe1b49b1b81`; [storage CI](https://github.com/Lubnysash1980/cybra-node/actions/runs/49342685604) and [Node CI](https://github.com/Lubnysash1980/cybra-node/actions/runs/49342685554) passed. Integration with PR #55 remains pending.
4. **PENDING — native platforms:** Android/Termux and iOS device/build validation, with Windows checks in existing matrix. macOS CI is not an iOS test.
5. **BLOCKED — Golden Smart Dump:** only after verified storage restore and integrity on main.

Every queue item must record its exact path, PR, commit SHA, workflow run and pass/fail outcome before marked complete.

## Automated integrity CI
- Workflow: `.github/workflows/ledger-cross-platform.yml`
- Triggers implemented on PR #55 at `f1577e4467becac4fa1dd11491d06d06d265ac74`: manual, relevant PR/main changes, daily 02:17 UTC. Actual matrix results and activation on main remain pending.
- Platform matrix: Linux, Windows, macOS; runs `ledger/base/integrate_ledger_platforms.py` and `ledger/base/test_ledger_multiprocessing.py`.
- Integration entrypoint invokes `ledger/base/sync_ledger_mapping.py`, which runs unit tests, real CLI, independent verifier and SQLite integrity check.
- A failed command fails its job; only mark main verified after checking all matrix jobs and their exact commit SHA.
- Scheduling activates only after the workflow reaches the default branch. Desktop checks cannot prove Android or iOS runtime integrity.

## Canonical acceptance inventory and evidence (2026-12-14)

This path mapping is the active SQLite implementation queue, not a replacement for the original 50 acceptance scenarios. Retain their stable IDs and link each scenario to real code, its test, independent verifier, SHA-256/evidence, environment and exact CI revision. Unbound or unverified scenarios remain incomplete.

- Original acceptance specification: [issue #26](https://github.com/Lubnysash1980/cybra-node/issues/26); [50-scenario QA mapping](https://github.com/Lubnysash1980/cybra-node/blob/codex/ledger-coverage/qa/ledger_coverage.py). Categories: Mapping (8), INIT/Auto INIT (10), Ledger core (8), Escrow (8), Bank sandbox (6), QR (5), Smart Dump (5). Legacy bank sandbox checks are not real settlement or physical cold-storage evidence; see [cold-storage correction #52](https://github.com/Lubnysash1980/cybra-node/pull/52).
- Integration requirements: [Ledger V1 mapping](https://github.com/Lubnysash1980/cybra-node/blob/codex/sync-reconcile-synthetic-20261210/qa/ledger_v1_mapping.json). Synthetic results are not production or device evidence.
- [PR #55](https://github.com/Lubnysash1980/cybra-node/pull/55), audited head `04b8ed7ef0fcfe335fb3add8131ace231d26423f`: [mapping CI passed](https://github.com/Lubnysash1980/cybra-node/actions/runs/49334400314), [Node CI passed](https://github.com/Lubnysash1980/cybra-node/actions/runs/49334406701). Cross-platform matrix and actual main CI not verified. These results apply only to that revision.
- [PR #54](https://github.com/Lubnysash1980/cybra-node/pull/54), audited head `71c85970aafa80cd35d7318b37b5b25e2ad93252`: [base/storage CI failed](https://github.com/Lubnysash1980/cybra-node/actions/runs/49276063958). Diagnose before merge; storage recovery and Golden Smart Dump remain blocked.
- Completion: current full acceptance coverage is unmeasured. No 100% claim, automatic restore, live payments or physical device readiness is authorized by this audit.

## INIT implementation evidence — 2026-12-14

- Existing real script `ledger/base/ledger_db.py`: atomic versioned initialization and refusal of partial/incompatible schemas, commit `b7757acad8360fa01469f616b70403201232ea2c`.
- Adjacent tests `ledger/base/test_ledger_db.py`: first/repeat startup, concurrent startup, legacy schema, missing parent, partial state and unsupported version, commit `e3fab63f859cad110aa8521b0f711f0146921c30`.
- Independent `ledger/base/verify_ledger_db.py`: schema version and index checks, commit `54797cd50a37a3afd269d25770da007b296e4a6f`. Latest combined CI and merge into main are not yet confirmed. Remaining INIT recovery and interruption scenarios are not closed.

## Storage repair evidence — 2026-12-14
- [PR #54](https://github.com/Lubnysash1980/cybra-node/pull/54), fix commit [5e24902f24c98d574fb21d40e9ef93105317eeb6](https://github.com/Lubnysash1980/cybra-node/commit/5e24902f24c98d574fb21d40e9ef93105317eeb6): real restore script normalizes SQLite corruption to ValueError, checks foreign keys and closes the validation connection. Existing negative test unchanged.
- Local independent Linux execution: 5/5 storage tests passed on copies with Git blob SHA matching all three repository files: snapshot/restore and SHA-256, corruption rejection, no overwrite, WAL committed records, invalid paths.
- [Ledger Python Base and Storage CI](https://github.com/Lubnysash1980/cybra-node/actions/runs/49341733893): success on fix revision. [Node CI](https://github.com/Lubnysash1980/cybra-node/actions/runs/49341734094) was in progress at evidence capture. Neither PR merge nor main CI is established by this result.
- Physical media, cross-platform checks, trusted Golden Smart Dump and production recovery remain unverified.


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

Companion mapping: [modules/smart_dump/BINARY_FIX_METHOD.md](https://github.com/Lubnysash1980/cybra-node/blob/main/modules/smart_dump/BINARY_FIX_METHOD.md).


## Canonical 50-scenario SQLite acceptance implementation — PR #58 (2026-12-15)

Original 50 ID and order are retained by `qa/ledger_coverage.py`. This extension
does not redefine the seven existing base mapping layers above.

| Canonical IDs | Real implementation | Adjacent mapped tests | Independent check |
|---|---|---|---|
| `ledger.mapping.01-.08` | `qa/verify_ledger_inventory.py` | `qa/test_ledger_mapping_contract.py` | `python qa/verify_ledger_inventory.py` |
| `ledger.init.01-.10` | `ledger/base/ledger_db.py` | `ledger/base/test_ledger_db.py` | `ledger/base/verify_ledger_db.py` |
| `ledger.core.01-.08` | `ledger/base/ledger_db.py`; `modules/cybra_ledger/journal.py` | `test_ledger_db.py`; `modules/cybra_ledger/test_*.py` | `ledger/base/verify_ledger_db.py` |
| `ledger.escrow.01-.08` | `ledger/base/ledger_contracts.py` | `ledger/base/test_ledger_contracts.py` | `ledger/base/verify_ledger_contracts.py` |
| `ledger.bank.01-.06` | `ledger/base/ledger_contracts.py` (offline mock only) | `ledger/base/test_ledger_contracts.py` | `ledger/base/verify_ledger_contracts.py` |
| `ledger.qr.01-.05` | `ledger/base/ledger_contracts.py` | `ledger/base/test_ledger_contracts.py` | `ledger/base/verify_ledger_contracts.py` |
| `ledger.dump.01-.05` | `modules/smart_dump/golden_fixture_dump.py` | `modules/smart_dump/test_golden_fixture_dump.py` | Verified fixture SHA-256/restore, **not production Golden** |

Real local contract CLI: `ledger/base/ledger_contracts_cli.py`. Its
`init`, `hold`, `release`, `refund`, `timeout`, `mock-payment`,
`mock-webhook`, `qr-create`, `qr-scan`, `qr-link`, `reconcile`
and `verify` subcommands execute actual local SQLite actions. The companion
`ledger/base/test_ledger_contracts_cli.py` launches separate processes and
checks SQLite state after command completion. The full gate is
`python -B qa/ledger_coverage.py ledger-results` and the independent
mapping gate is `python -B qa/verify_ledger_inventory.py`.
Workflow: `.github/workflows/ledger-qa.yml` on PR and push.

The extension is opt-in and additive to SQLite v1, with exact schema checking
in `ledger/base/ledger_db.py` so previously created base databases remain
valid. Escrow holds and payouts are atomic conserved Ledger event/entry pairs.
Mock payments never issue, debit, deposit or settle money; confirmation changes
only sandbox records and linked QR status. Rejected sandbox webhooks free an
unconfirmed QR intent for retry. No wallet key or bank credential is used.

**Important fixture limitation:** tests create a balanced synthetic allocation
using a negative `reserve` account; the independent base verifier deliberately
flags that as invalid for production. The independent contracts verifier reports
`scope=sandbox_contracts_only` and `negative_balances`. Contract integrity
success must never be represented as production Ledger or bank settlement
approval. Real bank adapters, verified real funding, mobile media, key custody,
autonomous NEURO repair, full Binary Fix snapshot/rollback and production
Golden Smart Dump remain separate release blockers.

**Evidence and repair journal (same canonical mapping, no extra IDs):**
- On PR #58 head `cce9bfc7d3a136308c1f9220e536cf737e964394`,
  Ledger QA [run 49472100094](https://github.com/Lubnysash1980/cybra-node/actions/runs/49472100094)
  reported **82 tests passed / 50 of 50 mapped scenarios passed**.
  This is synthetic/SQLite QA coverage, not acceptance of live operations.
- AF-PR58-IMPORT, affected `ledger.mapping.02-.05`: isolated independent
  inventory command `python -B qa/verify_ledger_inventory.py`, head
  `e9d00639a79800ae498311f2af1909c46f2b69f1`,
  [failed run 49472294753](https://github.com/Lubnysash1980/cybra-node/actions/runs/49472294753):
  `ModuleNotFoundError: No module named 'qa'` because executing a file by
  pathname puts `qa/` before the repository root on `sys.path`.
  Corrective patch `da8091d1656e7e77c73ca23b25d1fffcf2346cb7`
  inserts the resolved repository root. This was a manually applied,
  source-level repair supported by CI logs, **not an autonomous Binary Fix
  or NEURO patch**. Retest original command and full QA on patched SHA.
- Further exact-head PR and Main CI results must be recorded before marking
  the integration complete. No stale run can authorize merge.


## Ledger recovery integration — PR #59 (2026-12-15)

Existing canonical acceptance inventory remains exactly **50 stable IDs**. Main
after PR #58 was verified on commit `e22e10c64e5b0e1d7de36cba315185a2cf2462d5`
with 88/88 Ledger QA tests and 50/50 mapped tests;
[post-merge run](https://github.com/Lubnysash1980/cybra-node/actions/runs/49472880880).
This covers the local/sandbox specification, **not** bank settlement,
hardware wallets, NFC, Android/iOS, live site sync, or production Golden Dump.

The existing licensed Fix/NEURO modules are now called from a concrete
isolated SQLite rehearsal in `ledger/base/ledger_recovery.py`; it reuses
`modules/module_500_neuro/evo_cycle.py:classify_recovery`,
`modules/smart_dump/binary_fix_recovery.py:verify_recovery`,
`modules/smart_dump/smart_dump.py:SmartDump`,
`ledger/base/ledger_storage.py:restore`, and independent verifiers
`ledger/base/verify_ledger_db.py` and
`ledger/base/verify_ledger_storage.py` without duplicate repair modules.

Dependency order: **pre-existing externally pinned trusted snapshot SHA-256 →
independent snapshot integrity → NEURO candidate classification →
Smart Dump detected/reproduced checkpoint → existing no-overwrite SQLite
restore to NEW isolated destination → independent Ledger and SQLite verifier →
original Binary Fix trusted-byte and regression gate → candidate_verified
checkpoint → staged checkpoint**. The damaged source is never overwritten.
Any post-restore failure removes the isolated candidate and records
`rolled_back`. No automatic code patch, NEURO approval, live deployment or
production recovery is performed.

Run: `python ledger/base/ledger_recovery.py SNAPSHOT PINNED_SHA256
DAMAGED_COPY NEW_DESTINATION CHECKPOINT_DB`. Arguments must be files in an
isolated workspace; do **not** pass a production destination or private
credentials. Adjacent tests: `ledger/base/test_ledger_recovery.py`; CI:
`qa/ledger_coverage.py` and `.github/workflows/ledger-mapping-sync.yml`.
Evidence for the exact PR and Main SHA must be recorded after the checks pass.

Known release blockers remain: verified external funding and custody,
real bank adapter (not mock), supported native device runtimes, secure
real-data Golden Dump and authorized Parliament/NEURO patch approval.
Do not treat this staged rehearsal as an autonomous repair or live readiness.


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


## AF-BOARD-LEDGER-EXPORT — actual Board JSON contract and offline reconciliation (2026-12-15)

**Status distinction:** This extends the existing mapped dependency
`ledger.core.04-.08` (append-only journal), `ledger.dump.02-.05`
(restore/integrity), and Ledger Board roundtrip, without renumbering or
claiming an additional canonical scenario. The existing **50 original IDs**
remain unchanged. It is an executable transport boundary from a **downloaded
account-scoped export** to a **new immutable Ledger order journal**, not live
payment execution, live account sync or a production Golden Smart Dump.

| Mapping layer | Actual code | Test / verification |
|---|---|---|
| Real Board source | `Lubnysash1980/cybra-ads/src/ledger-live.mjs`, route `/ledger/export.json` | `cybra-ads/tests/ledger-live-board.test.mjs` (separate repository) |
| Real parser/writer | `qa/board_ledger_import.py` | `qa/test_board_ledger_import.py` |
| Independent verifier | `qa/verify_board_ledger_import.py` | subprocess invocation and corrupt/missing/out-of-order tests |
| Ledger journal | `modules/cybra_ledger/journal.py` (actual append, hash-chain verification) | independent canonical hash-chain, per-order ID/sequence/field checks |
| Atomic no-overwrite staging | `modules/smart_dump/golden_fixture_dump.py:_staged_destination` | interruption test rejects incomplete output |
| CI | `.github/workflows/ledger-qa.yml` | exact-head CI must be green and checked again on merge SHA |

**The actual Board export is NOT the old 2026-12-10 synthetic four-field
`order_id/listing_id/created_at/delivery_status` array.** A logged-in
account downloads `{schema:1,role:"all",limit:100,hasMore:false,orders:[...]}`
where rows are `{id,title,createdAt,role,deliveryStatus}`; route includes
only buyer/seller orders visible to that authenticated user, ordered by
`createdAt DESC, id DESC`. This adapter rejects role filters, unknown schema,
duplicate IDs, extra fields and out-of-order records; **it refuses
`hasMore:true`**, because the live Board currently limits exports to 100
rows and may omit older orders. The `title` is intentionally stripped
from the Ledger journal to avoid propagating personal ad content.

**Local-only operator procedure** (private account data stays OFF Git and CI):
1. Download a genuine `/ledger/export.json?role=all` after authenticating
   in CYBRA Board. Save to a private local path, for example `board.json`.
2. Obtain the trusted SHA-256 through an independently controlled provenance
   channel, not by accepting an attacker-provided hash from the export itself.
   Both the original source and PIN must be protected against substitution.
3. Run `python -B qa/board_ledger_import.py board.json TRUSTED_SHA256
   snapshot-1 /private/path/new-ledger-snapshot` on a POSIX host.
4. Run `python -B qa/verify_board_ledger_import.py board.json
   /private/path/new-ledger-snapshot TRUSTED_SHA256 snapshot-1`.
   Successful result has `status=verified`, `board_sync_status=unverified_live`.
   No account transfers, financial entries or custody operations occur.
5. For Golden Smart Dump and production: require server-side export
   provenance/signed snapshot, full history pagination, a second independently
   exported view of the same source snapshot, real Board↔Ledger authentication,
   trusted device/storage, and independent replay checks. Neither passing
   fixtures nor this offline run can authorize real bank settlement.

**Automated regression** verifies exact actual Board schema (not synthetic
renaming), SHA pin, duplicate IDs, server ordering, privacy stripping, strict
nontruncation, no-overwrite, crash-before-publish cleanup, independent
detectability of altered data even when an attacker recomputes a manifest,
and separate-process CLI. No live customer files are in Git or CI.


## AF-LEDGER-PAGES — actual Board export >100 orders (2026-12-15)

Source dependency: `Lubnysash1980/cybra-ads`, PR #39,
`src/ledger-live.mjs` (v2 `GET /ledger/export-page.json`), with original
authoritative identity and ordering in the Board Worker. This extends existing
`ledger.core.04-.08` and `ledger.dump.02-.05` with complete *local*
page chains; **do not renumber the original 50 canonical scenario IDs**.

Real code `qa/board_ledger_paged_import.py`: validate an externally
pinned SHA-256 manifest of separate, locally downloaded, authenticated
100-row page files; enforce role=all, exact schema, asOf timestamp, strict
`before`/continuation cursors, deterministic global ordering, uniqueness,
page hashes and no silent truncation. Only then append order projections to
an actual hash-chained CYBRA Ledger journal and atomically stage a *new*
immutable copy. Private ad titles are intentionally discarded. New outputs
are never overwritten. No financial entries, bank payments or tokens.

Adjacent regression `qa/test_board_ledger_pages.py`: 245-entry roundtrip,
CLI run, 2+ page hash chain, missing/intermediate/extra page, manifest and
page tampering, forged cursor, changing asOf, duplicate IDs, cross-page order,
crash-before-publish cleanup, privacy, and legacy v1 compatibility.
Independent read-only verifier `qa/verify_board_ledger_pages.py` reopens
every source page and the resulting Ledger JSONL; cross-checks exact IDs and
order, manifest hashes and recomputed journal hash chain. Both execute
through `qa/ledger_coverage.py` in existing Ledger QA CI.

Local operator command (private files outside Git):
`python -B qa/board_ledger_paged_import.py PAGE_FOLDER PAGE_MANIFEST
  TRUSTED_MANIFEST_SHA256 snapshot-1 NEW_SNAPSHOT_FOLDER`
then
`python -B qa/verify_board_ledger_pages.py PAGE_FOLDER PAGE_MANIFEST
  TRUSTED_MANIFEST_SHA256 snapshot-1 NEW_SNAPSHOT_FOLDER`.
Manifest schema and `page-0000.json` naming are described in
`cybra-ads/docs/ledger-integration-mapping-2026-12-09.md`.
Do not commit or upload real customer snapshots, credentials, or private URLs.

**Unclosed production gates:** v2 page asOf is an upper timestamp bound,
not an atomic database snapshot; concurrent edits, deletions or backdated
inserts can still make sequential exports inconsistent. A verified page hash
manifest proves integrity of *local files only*, not live source
authentication. A second independent full export/reconciliation from a
trusted authorized server source and signed provenance are still required
for production. The CI fixture does not exercise real customer data,
live Board↔Ledger transport, real banks, NFC, cold storage, NEURO autonomous
patching or production Golden Smart Dump.


## AF-LEDGER-V3-REVISION — revision-locked Board full export verification (2026-12-15)

Source integration: `Lubnysash1980/cybra-ads`, PR #41,
`src/ledger-verified-export.mjs` and the authenticated
`/ledger/export-verified.json` version 3 endpoint. The existing
**50 canonical Ledger IDs stay unchanged**. The feature strengthens the
Ledger core journal and Smart Dump order-ID/sequence/integrity dependencies;
it is NOT a new live-money scenario.

Real production-flow boundary:
- The Board serves 100-row pages, up to 2000 orders, each bound to one
  SHA-256 of the *entire* account-scoped source projection, recomputed
  with ONE SQLite SELECT at each HTTP request. Any changed order, title,
  delivery status or affected row set returns HTTP 409; a final source
  receipt must repeat the same revision.
- The logged-in Board UI downloads a **single private JSON bundle**
  (pages and final revision receipt) and displays its file SHA-256.
  This is not a server signature and contains private ad titles; never
  upload it to GitHub, a public issue or unencrypted cloud storage.
- Adjacent real Ledger writer `qa/board_ledger_verified_import.py`
  accepts the downloaded bundle plus a separately recorded SHA-256,
  validates it **before** output publication, removes private titles
  from the Ledger projection and appends original order IDs and positions
  into a new, hash-chained, immutable journal.
- Independent read-only verifier
  `qa/verify_board_ledger_verified.py` recomputes the JavaScript
  `JSON.stringify({role,asOf,orders})` SHA-256, checks every
  page/receipt/count, global ordering, duplicate prevention, Ledger
  ID/sequence/content and the ledger hash chain; it is not a duplicate
  import code path.
- Adjacent tests `qa/test_board_ledger_verified.py` prove 245-order
  end-to-end import, empty account, upper count bound, forged receipt,
  corrupted revision, bad cursor, duplicates, interrupted write and
  separate-process independent verification. These tests run through
  `qa/ledger_coverage.py` and the existing strict Ledger QA workflow.

Private operator command (locally, on POSIX, outside Git):
`python -B qa/board_ledger_verified_import.py PRIVATE_BUNDLE.json
  RECORDED_SHA256 snapshot-v3 NEW_IMMUTABLE_LEDGER_FOLDER`
then independently:
`python -B qa/verify_board_ledger_verified.py PRIVATE_BUNDLE.json
  RECORDED_SHA256 snapshot-v3 NEW_IMMUTABLE_LEDGER_FOLDER`.
The SHA-256 visible in the Board page protects downloaded file integrity
but cannot independently attest to server identity. The internal
`snapshotSha256` likewise proves revision equality only; an authorized
source signature, trusted provenance and an independent second live
account export are separate release gates.

**Never mark live sync, Golden production restore, real bank funding,
NFC, hardware cold storage or autonomous NEURO patching as verified
from a fixture test.** Revision checks only compare observations during
the run; a later DB mutation is not ruled out. Invalid or oversized
inputs fail closed, outputs never overwrite previous snapshots, and no
financial balances are moved.


## AF-BOARD-ED25519 — verify source authenticity before importing Ledger (2026-12-15)

The existing canonical 50 IDs remain unchanged. Earlier v3 revision
checks prove internal data integrity across pages but not whether the
download genuinely came from the authorized CYBRA Board server.
The optional **Ed25519 signed final receipt** closes the *local public-key
verification* gap, not the production key-provisioning/identity gap.

Source PR: `Lubnysash1980/cybra-ads` PR #43. New account-scoped,
authenticated `GET /ledger/export-attested.json` signs an exact
domain-separated claim after v3 revision recheck using a PKCS#8 private
key stored solely in Worker secret
`LEDGER_EXPORT_SIGNING_KEY_PKCS8_B64`, identified by
`LEDGER_EXPORT_SIGNING_KEY_ID`. Claims bind the SHA-256 of all orders,
role, asOf, count, issuance time, key identifier and account fingerprint
(`SHA256("CYBRA:LedgerAccount:v1:"+accountId)`). A missing or malformed
secret makes signed export fail **503**, NOT silently downgrade to
unsigned. Source changes still return 409. The unconfigured key is a
live release blocker; private key materials never enter CI/GitHub.

| Existing mapping dependency | Real code | Evidence |
|---|---|---|
| Source receipt after full Board revision check | `cybra-ads/src/ledger-source-attestation.mjs` | `cybra-ads/tests/ledger-source-attestation.test.mjs` with newly generated ephemeral Ed25519 keys |
| Key generation/permissions (local, off-Git) | `cybra-ads/scripts/generate-ledger-signing-key.mjs` | `cybra-ads/tests/ledger-signing-key-management.test.mjs` |
| Independent public-key verification | `qa/verify_board_ledger_attested.py` | `qa/test_board_ledger_attested.py` (tampering, wrong key, account, key ID, forgery, unsigned downgrade) |
| Real immutable signed order projection | `qa/board_ledger_attested_import.py`, `modules/cybra_ledger/journal.py` | `qa/test_board_ledger_attested.py` and independent verification of every journal row |
| CI | `qa/ledger_coverage.py`, `.github/workflows/ledger-qa.yml` | `qa/requirements-signed-export.txt` supplies audited `cryptography` Ed25519 verifier |

Private offline commands (do not upload downloaded JSON or keys to Git):

`python -m pip install -r qa/requirements-signed-export.txt`

`python -B qa/verify_board_ledger_attested.py SIGNED_PRIVATE_BUNDLE.json
  RECORDED_BUNDLE_SHA256 TRUSTED_PUBLIC_KEY.pem TRUSTED_KEY_ID
  --expected-account-sha256 ACCOUNT_SHA256`

`python -B qa/board_ledger_attested_import.py SIGNED_PRIVATE_BUNDLE.json
  RECORDED_BUNDLE_SHA256 TRUSTED_PUBLIC_KEY.pem TRUSTED_KEY_ID
  NEW_SNAPSHOT_ID NEW_SNAPSHOT_FOLDER
  --expected-account-sha256 ACCOUNT_SHA256`

`python -B qa/verify_board_ledger_attested.py SIGNED_PRIVATE_BUNDLE.json
  RECORDED_BUNDLE_SHA256 TRUSTED_PUBLIC_KEY.pem TRUSTED_KEY_ID
  --expected-account-sha256 ACCOUNT_SHA256
  --ledger-snapshot NEW_SNAPSHOT_FOLDER --snapshot-id NEW_SNAPSHOT_ID`

The **public PEM must be installed and independently fingerprint-checked
by the operator beforehand**. Never use a PEM or key-ID supplied by the
same downloaded bundle as a trust anchor. The optional account fingerprint
must be calculated from the known account identity through an independent
trusted source; without this pin, only a cryptographic key/source claim
is checked, not an externally authenticated account owner. All test
keypairs are ephemeral and NOT production source keys.

**Remaining release blockers:** prove correct production server private-key
provisioning and public-key pinning/rotation; supply authenticated customer
export evidence; independently cross-check the live account source; resolve
GitHub Pages/Cloudflare deployment settings; complete real-money bank and
wallet custody operations, NFC, Android/iOS and production Golden Smart Dump.
No autonomous NEURO/Parliament patching is asserted. Successful cryptographic
unit tests are not live deployment attestation.


## AF-LEDGER-TRUST-REGISTRY — signer rotation, revocation and replay floor (2026-12-15)

This adds an actual **operator-controlled, SHA-pinned Ed25519 trust policy** to
the earlier offline signed-source verifier. It strengthens existing Ledger
signature/order-integrity dependencies. The original 50 canonical scenario
IDs remain unchanged; this is not a separate live-money scenario.

| Check | Real implementation | Test |
|---|---|---|
| Independently pinned policy SHA and strict schema | `qa/ledger_source_trust.py:load_pinned_registry` | `qa/test_ledger_source_trust.py` |
| Public-key fingerprint bound to the signature verification | `qa/verify_board_ledger_attested.py:verified_source` | swapped key, wrong ID and wrong account tests |
| Active/retired/revoked keys and minimum signature time | `qa/ledger_source_trust.py:resolve_trusted_signed_source` | rotation, retirement, revocation, signed replay floor |
| Complete signed Board-to-Ledger import with no overwrite | `qa/ledger_source_trust.py:import_registry_source` | 245 real local rows and independent output audit |
| Verify an existing snapshot against CURRENT revocation policy | `qa/ledger_source_trust.py:main` operation `audit` | revocation after an earlier successful import |
| CI | `qa/ledger_coverage.py`, `.github/workflows/ledger-qa.yml` | new mapped-adjacent suite plus original strict 50 IDs |

Private local policy `TRUSTED_POLICY.json` is **created, fingerprinted
and installed by the device owner using a separate trusted channel**;
never take it from the order export or a remote link suggested by that
export. Its format is:

```json
{
  "format": 1,
  "purpose": "CYBRA_LEDGER_SOURCE_TRUST_V1",
  "minimumIssuedAt": 0,
  "keys": [
    {
      "keyId": "my-trusted-key-id",
      "publicPemFile": "board-ed25519-public.pem",
      "spkiSha256": "64-lowercase-hex-digits-of-DER-SPKI-hash",
      "status": "active",
      "notBefore": 0,
      "notAfter": null
    }
  ]
}
```

Replace the `spkiSha256` description with the **actual** SHA-256 of
the public key's binary DER SubjectPublicKeyInfo before using the policy.
No example above is an operational trust anchor. Key files are local
`.pem` files adjacent to the policy; symbolic links, path traversal,
wrong Ed25519 key types, duplicates, wrong SHA, out-of-range periods
and revoked keys are rejected. The whole JSON file has an **independent
SHA-256 pin** held outside the downloaded Board data. Replacing or
revoking keys requires explicitly updating that pin after owner review.

Operator use (no private data or secrets in Git):

`python -B qa/ledger_source_trust.py verify SIGNED_PRIVATE_BUNDLE.json
  BUNDLE_SHA256 TRUSTED_POLICY.json TRUSTED_POLICY_SHA256
  KNOWN_ACCOUNT_SHA256`

`python -B qa/ledger_source_trust.py import SIGNED_PRIVATE_BUNDLE.json
  BUNDLE_SHA256 TRUSTED_POLICY.json TRUSTED_POLICY_SHA256
  KNOWN_ACCOUNT_SHA256 --snapshot-id UNIQUE_ID --ledger-folder NEW_DIR`

`python -B qa/ledger_source_trust.py audit SIGNED_PRIVATE_BUNDLE.json
  BUNDLE_SHA256 TRUSTED_POLICY.json TRUSTED_POLICY_SHA256
  KNOWN_ACCOUNT_SHA256 --snapshot-id UNIQUE_ID --ledger-folder NEW_DIR`

`KNOWN_ACCOUNT_SHA256` is independently computed from trusted account ID
using `SHA256("CYBRA:LedgerAccount:v1:"+accountId)`. The older manual
PEM verifier remains for expert offline analysis; for source-release
readiness the pinned trust-policy `verify/import/audit` path is required.

**Key state semantics:** `active` permits signatures in its
`notBefore..notAfter` lifetime; `retired` requires a finite
`notAfter` and permits historical signatures dated before that cutoff
for audit; `revoked` blocks all signatures, including formerly valid
signed snapshots, under the current policy. `minimumIssuedAt` is a
global replay floor (in Unix milliseconds) for signed artifacts. The
policy does not make a revoked historical immutable file disappear;
later `audit` rejects its current authorization. No automatic network
key discovery, automatic revocation source, monotonic replay ledger or
production signing-key activation is claimed.

**Release blockers:** operator-controlled signing secret and independently
trusted active public key/policy are not yet verified on production;
neither are a real authenticated customer export, live Board↔Ledger
settlement, bank/fund movement, production Golden Dump, NFC or hardware
cold storage. Ephemeral CI Ed25519 test signatures establish only
correct behavior of this local fail-closed gate.


## AF-LEDGER-TRUST-TRANSITION — verify policy rotation before activation (2026-12-15)

The signer trust registry previously accepted independently pinned Ed25519
keys and checked their current `active/retired/revoked` status, but a
human policy replacement could accidentally reactivate revoked keys, discard
revocation tombstones or lower the global replay floor. The new **explicit
offline transition gate** `qa/ledger_trust_policy_transition.py`
rejects these backward steps before any owner-controlled policy activation.
It is an adjacent hardening suite; the **original canonical 50 IDs remain
unchanged**.

- Requires independently pinned SHA-256 of both **previous** and
  **candidate** operator policies, using the real strict
  `qa/ledger_source_trust.py:load_pinned_registry` contract. It does
  not accept policy hashes from the Board's downloaded export.
- Enforces monotonically nondecreasing `minimumIssuedAt` and per-key
  `notBefore`, rejects increased/unset expiration for an existing
  bounded key and forbids `revoked → active` and
  `retired → active`.
- Preserves every previous key ID and its Ed25519 DER-SPKI fingerprint;
  revocation tombstones cannot be removed or overwritten with a new
  public key under the old identifier. Brand-new keys must be `active`
  and must not predate the previous replay floor. Nonrevoked candidate
  keys must have matching real PEM files.
- Creates a **new no-overwrite immutable transition receipt** using
  the existing staged Smart Dump publication helper. It records both
  policy SHA-256 values, changes in key status and the replay floor
  without including any private signing material. An independent
  `audit` recomputes the transition from the pinned source policies
  and verifies a **separately recorded receipt SHA-256**.
- Adjacent `qa/test_ledger_trust_policy_transition.py` includes
  key rotation and retirement, revocation, key ID reuse, revocation
  tombstone removal, signer identity and PEM substitution, replay floor
  rollback, stale pins, receipt tamper and separate-process CLI tests.
  Strict Ledger QA runs this suite without changing the 50 canonical
  scenario IDs.

Private operator procedure (outside Git and customer order data):

`python -B qa/ledger_trust_policy_transition.py verify OLD_POLICY.json
  INDEPENDENT_OLD_SHA256 NEW_POLICY.json INDEPENDENT_NEW_SHA256`

`python -B qa/ledger_trust_policy_transition.py stage OLD_POLICY.json
  INDEPENDENT_OLD_SHA256 NEW_POLICY.json INDEPENDENT_NEW_SHA256
  --new-directory NEW_PRIVATE_TRANSITION_RECEIPT_DIRECTORY`

`python -B qa/ledger_trust_policy_transition.py audit OLD_POLICY.json
  INDEPENDENT_OLD_SHA256 NEW_POLICY.json INDEPENDENT_NEW_SHA256
  --new-directory NEW_PRIVATE_TRANSITION_RECEIPT_DIRECTORY
  --receipt-sha256 INDEPENDENT_RECEIPT_SHA256`

**Operational truth:** The transition gate produces a **reviewable
offline change proof**, NOT an automatic switch of the Ledger's trusted
policy or a tamper-proof monotonic counter. After reviewing and pinning
the new policy hash through an independent owner-controlled channel,
the operator must activate it and retain the trusted current-policy
head outside the untrusted device. A fully compromised device that can
replace **both** its policy files and independent pins cannot be protected
by local SHA hashes alone. Trusted hardware/external signed audit is a
separate production need. Test-only keys do not prove deployed server
key provisioning, real-money settlement, production Golden Dump or live
CYBRA Board account identity.


## AF-BOARD-LIVE-HTTP — authenticated read-only Board→Ledger source transport (2026-12-15)

The 50 original canonical Ledger scenario IDs remain unchanged. This
bridges the previous **manual download** of verified order bundles to an
actual executable HTTPS client. There is no financial API in this path.
Source counterpart in `Lubnysash1980/cybra-ads`:
`src/ledger-agent-export.mjs`, private
`GET /ledger/agent/export-attested.json`.
The server maps a high-entropy bearer token to an owner-verified platform
account using private Worker secret `LEDGER_AGENT_TOKENS_JSON`. It
never trusts a caller-supplied `oai-authenticated-user-id` header.
The server returns only account-scoped v3 SHA revision pages and the
final Ed25519 attestation; missing/disabled secrets fail closed.

**Real client:** `qa/board_ledger_live_pull.py`
- Rejects HTTP URLs, URLs with credentials, query strings, non-443
  ports and unexpected paths; requires HTTPS with default system
  certificate verification. Follows **no redirects** carrying a bearer.
- Takes the token from a user-owned regular local mode-0600 file, not
  an environment dump or a CLI argument/URL.
- Accepts up to 20 signed-revision pages (100 orders each) with a
  fixed `asOf`, `snapshotSha256`, explicit continuation cursors,
  maximum 2 MiB per HTTP response and one final signed receipt. On
  HTTP 409/401/503, missing pages, invalid data or an interrupted
  connection, it fails without publishing a partial journal.
- Requires an independently SHA-pinned trusted Ed25519 policy and
  known account fingerprint. After download, it verifies real
  source signature and complete order-list semantics, appends the
  nonfinancial order projection to a real hash-chained Ledger journal,
  independently checks the output, and **atomically publishes** a
  new private snapshot. The private signed bundle remains in the
  snapshot directory for later audits; it includes private ad titles,
  so keep the directory encrypted/restricted and outside Git.
- Records a nonsecret transport manifest with hashes, origin and
  count. It does **not** record the access token or write to wallet
  balances, escrow, bank rails, NFC, USB/SD or an external cloud.

Operator run (only after Board Worker secrets and account access are
properly provisioned):

`python -m pip install -r qa/requirements-signed-export.txt`

`python -B qa/board_ledger_live_pull.py
  https://TRUSTED_BOARD_WORKER_ORIGIN
  /private/ledger-agent-token.txt /private/source-trust-policy.json
  INDEPENDENT_POLICY_SHA256 KNOWN_ACCOUNT_SHA256
  UNIQUE_SNAPSHOT_ID /private/NEW_LEDGER_SNAPSHOT`

The snapshot contains `signed-board-export.json`, `transport.json`,
and `ledger/ledger.jsonl` plus `ledger/manifest.json`. Existing
`qa/ledger_source_trust.py audit` independently re-verifies the
source against the **current** revocation policy and every journal row.

**Adjacent CI:** `qa/test_board_ledger_live_pull.py` verifies a
245-record signed token flow over an injected protocol transport,
current trust/Ed25519 verification, private file permissions,
rejected incorrect account, revoked key, mutated source, vanished
final receipt, unsafe origin, redirect and lost-write rollback.
Board counterpart tests exercise real Worker routing/SQL and signer.
This is **not** evidence of a production Worker secret configuration,
a real HTTPS customer pull or same-source cross-system reconciliation.
The owner must perform an actual authenticated pull and independently
compare the same account inventory before declaring
`board_sync_status=live_verified`. Full production Golden Smart Dump,
bank money movement, cold hardware storage and NEURO autonomous patches
remain separate blocked release gates.


## AF-BOARD-CROSS-CHANNEL — independent browser vs signed agent content check (2026-12-15)

Real CLI: `qa/board_ledger_cross_channel_reconcile.py`, with adjacent
tests `qa/test_board_ledger_cross_channel_reconcile.py` in the strict
Ledger coverage runner. This compares two **separately captured exports**
of the same owner account using different authentication paths:

1. Authenticated read-only agent HTTPS pull
   `qa/board_ledger_live_pull.py`, with a *genuine* signed Ed25519
   final Board receipt verified against the independently pinned current
   device trust registry, and a nonfinancial Ledger hash-chain journal.
2. A private browser-downloaded full export from the account owner’s
   `/ledger` UI (button **"Завантажити всю історію (з перевіркою SHA-256)"**).
   Record the SHA-256 printed by the UI independently and pass that
   exact hash as a CLI argument. Never use the machine snapshot's
   signed-board-export.json as a substitute for the independent browser
   file. Keep personal titles and the bearer token outside Git.

Run:
`python -B qa/board_ledger_cross_channel_reconcile.py
  PRIVATE_SIGNED_AGENT_SNAPSHOT
  SEPARATE_BROWSER_FULL_EXPORT.json BROWSER_SHA256
  DEVICE_TRUST_POLICY.json TRUST_POLICY_SHA256
  KNOWN_ACCOUNT_SHA256 SNAPSHOT_ID
  --new-evidence-directory NEW_PRIVATE_EVIDENCE_DIR`

The command independently rechecks the current Ed25519 source signature,
full SHA-bound agent export and every Ledger journal row; then validates
the browser SHA, its own complete 100-row pages and receipt and compares
**all order IDs, global sort order, roles, timestamps, delivery status and
private titles in memory**. A count mismatch, missing order, altered title,
changed role/status, wrong account, invalid signature, stale policy,
revoked key or modified journal produces an error rather than a green
cross-channel match. An immutable receipt includes only SHA-256 fingerprints,
count and sanitized status, *not* private titles or tokens. It never
overwrites prior evidence.

**Precise claim:** `cross_channel_content_matched` means the two local
exports contain matching orders and the machine export is signed by a
currently trusted key. Since both paths read the same underlying Board DB,
it does **not** independently prove correctness of that database, that the
browser file came from a legitimate browser session, or that a live account
has been checked just because generated CI fixtures passed. Capture on
a real authenticated account with provisioned owner-controlled key/token
must still be run and reviewed. Likewise this is not bank settlement,
Golden production Smart Dump recovery, custody, NFC or a grant to
autonomous code modification.

## Self-hosted HUB mapped execution parity — 2026-12-16

Base revision: `f6ddf42f52b4324819d7b0a78c5d94e35b3ad1b2` (Main after PR #70).
The existing `ops/cybra_hub_supervisor.py` is reused; no new runner.
The full scheduled cycle now launches two independent subprocess lanes:

- `qa/ledger_coverage.py`: canonical 50 IDs, including the existing signed
  Board import, live-pull protocol fixtures, cross-channel reconciliation
  and sealed cold snapshot regressions. No duplicate Bridge runner.
- `ledger/base/integrate_ledger_platforms.py`: original mapping gate,
  real CLI, independent verifier, multiprocessing stress and isolated
  storage rehearsal; followed by `ledger/base/verify_autofix.py` using the
  original Binary Fix / NEURO interfaces in isolated fixtures.

The full QA receipt must match the source Git SHA, and both lanes must
succeed before the cycle reports Ledger passed. A skipped full cycle is
not a new pass. The 50-event hash-linked Stack Dump stays unchanged.
Adjacent supervisor tests cover missing/stale evidence, failure of the
mapped base gate and failure of the original repair-interface verifier.
The candidate branch is not merged or installed; actual Termux execution,
independent post-merge Main verification and signed live Bridge pull are
pending. No autonomous source repair, live money or Golden promotion is
claimed. This change does not waive the current merge rule or platform
checks. Self-hosted acceptance/branch-policy migration requires separate
verified parity and approval.

### HUB-009 and receipt verification follow-up

The legacy Ledger V1 requirement `HUB-009` (read-only staging UI and access control)
remains linked to its original ID, without replacing or extending the 50-ID
acceptance inventory. Candidate implementation and regression paths:

- `ops/cybra_hub_local_panel.py` / `qa/test_cybra_hub_local_panel.py`:
  fixed display labels, nested detail redaction, normalized timestamps,
  rejection of unknown or duplicate modules, loopback Host and cross-site
  Origin/Fetch-Site controls. This is not remote staging authentication.
- `ops/cybra_hub_supervisor.py` / `qa/test_cybra_hub_supervisor.py`:
  exact canonical IDs and test bindings via the existing inventory verifier,
  positive evidence for each mapped test, consistent totals, bounded separate
  receipt size, and negative regression cases. No new runner.

Status: implementation candidate; tests must run on the exact PR head before
acceptance. The installed Termux Ledger receipt at
`f40d09d1d55bd44c23f68c04162232ca5c5008aa` covers a different historical
V1 revision. Its synthetic pass does not close any of these new gates.
Neither the remaining V1 production requirements nor remote staging access,
autonomous Fix Binary Smart Dump / NEURO, live Board publishing or Golden
promotion are marked verified by this change.

### Board → Ledger → sealed Smart Dump → restored comparison

Reuses PR #67 cross-channel verifier and PR #70 authenticated cold snapshot
restore. The existing `qa/ledger_sealed_cold_snapshot.py` now has a
`restore-reconcile` action. In private staging, it checks the independent
archive pin, AEAD and embedded file manifest, restores and independently
audits every signed Ledger row, compares an independently captured Board
browser export, requires a nonempty set and identical asOf/source revision,
and atomically publishes the restored snapshot and a counts-only receipt.
A failed comparison publishes neither. Tests in the existing
`qa/test_ledger_sealed_cold_snapshot.py` suite cover positive 245-row fixture,
wrong browser pin, empty source and no overwrite. Existing 50 IDs unchanged.

Operator command (private paths outside Git; existing independently trusted pins):

```sh
python -B qa/ledger_sealed_cold_snapshot.py restore-reconcile \\
  ARCHIVE NEW_PRIVATE_DIR VAULT_KEY_FILE TRUST_POLICY_JSON POLICY_SHA256 \\
  KNOWN_ACCOUNT_SHA256 SNAPSHOT_ID \\
  --externally-pinned-archive-sha256 ARCHIVE_SHA256 \\
  --browser-bundle INDEPENDENT_BROWSER_EXPORT --browser-sha256 BROWSER_SHA256
```

The current v3 source lacks the original PR #18 listing_id field. Successful
receipt status is only `restored_v3_projection_matched`, not V1 actual-record
synchronization. Both source paths require owner-authorized captures of the
same cut; fixture generation does not establish live provenance. The receipt
keeps `actual_v1_sync_confirmed=false`, `production_ready=false`, and
`golden_smart_dump=NOT_PROMOTED`. Live evidence, listing ID contract alignment,
reviewer identity and Termux exact-head execution remain open gates. No active
PM2 process, real data, production credential or Main changes are made here.

### V4 listing-ID contract alignment (companion cybra-ads PR #50)

Supersedes the missing listing_id limitation for new V4 captures only;
existing V3 archives and receipts retain their narrower meaning. V4 uses
four fields, a schema-bound digest, Ed25519 domain V2/version 2, and the
existing signed import/independent verifier with strict version-specific
projection. Use `qa/board_ledger_live_pull.py ... --schema 4` explicitly.
For a separate owner-authenticated browser export of the same source cut,
open `/ledger?schema=4&asOf=ASOF&snapshot=SOURCE_SHA256` using the signed
source bundle's top-level asOf and snapshotSha256. A changed cut fails closed.
Use the existing seal and restore-reconcile commands above. V4 receipt
`restored_v4_projection_matched` and listing_id_gate=matched_restored_projection
record the four-field comparison, not attested live provenance. Existing
sealed snapshot suite exercises a signed 245-order V4 fixture and rejects
listing ID tampering. No new scenario IDs or runners. Exact-head tests in
both repositories, deployment, independently obtained actual exports and
owner review remain required. Main and production Golden gates unchanged.

### Termux atomic publication compatibility — PR #71

The owner-reported Termux run on base 0627ed8a9ce7f691f247d21497883cf89b076de2
showed 250 passed / 30 failed, with 50/50 canonical scenarios. The local
Atomic Fix + Fix2 rehearsal reported 280 passed, 0 failed, 1 skipped and
50/50 mapped scenarios (2026-12-17). Those results are from a modified
isolated worktree, NOT exact-head CI evidence for the new commits.

Shared helper `ledger/base/atomic_publish.py` publishes staged files using
exclusive hardlink on hosts exposing os.link, otherwise libc renameat2 with
RENAME_NOREPLACE. If the primitive fails, publication fails closed; no
ordinary overwriting rename fallback. Existing SQLite storage, Smart Dump
sandbox and AES-256-GCM cold snapshot paths reuse the helper. The owner
Termux probe verified that renameat2 refuses an existing destination and
successfully publishes a fresh file, while native hardlink is unavailable.
The fault-injection tests target the shared publication interface. The vault
key nlink rejection is tested with an injected stat result, and the separate
native hardlink test remains mandatory on a supported Linux filesystem;
it explicitly skips only when Python lacks os.link. The strict HUB QA receipt
still rejects any skipped test. No change to the 50 canonical IDs, no live
funds, no production Golden promotion. Board PR #50 authorization and actual
record reconciliation remain open. Verify exact-head suites before merge.

## Parliament feedback from the local HUB (PR #71)

Read status.json → parliament_feedback alongside the hash-linked local history.
A failed lane (inventory, qa, integration or autofix_fixture) goes through
the existing NEURO classifier. The next three scheduled ticks retry full QA
and mapped base including the isolated Binary Fix / Smart Dump verifier.
After exhaustion, quick ticks retain the failed verdict until a scheduled
full pass. A new source revision forces fresh full verification.
The route lists intended reviewers only. No network dispatch, automatic
source edits, financial posting or production promotion. GPT reads supplied
evidence in an active session and sends a scoped plan back through Parliament.
The local retry counter is per revision, separate from IT repair attempts.
No canonical scenario IDs changed.

## Offline escrow integrity and credit limits

Task LEDGER-ESCROW-INTEGRITY extends ledger.core.01-.03, ledger.escrow.01-.08,
ledger.bank.01-.02 and ledger.qr.01 without renumbering the 50 scenarios.
The base API reserves escrow: accounts and hold:, released:, refunded: and
bank: event IDs. Inspect pre-existing uses of these prefixes before rollout.
No automatic migration. Contract settlement checks the original funding
event, legs and escrow history under the writer lock. Transfers and contract
moves reject credits beyond signed 64-bit range before posting either leg.
The read-only contract verifier checks event digests and escrow history in
one snapshot. Digests alone do not authenticate the database.
Regression coverage lives in test_ledger_contracts.py. Offline SQLite only.

## LEDGER-QR-RECONCILIATION — offline regression coverage

- ledger.qr.01-.05: ledger_contracts.py validates the canonical v1 payload
  against the stored intent and account on scan, link, retry and webhook.
  Noncanonical JSON (including duplicate keys or boolean amounts) is rejected.
- ledger.bank.03-.06: verify payment status, webhook presence and exact inbound
  linkage within one snapshot. No settlement, financial dispatch or schema change.
- ledger.dump.02-.03: verify_ledger_contracts.py rejects inconsistent QR data
  before publication, even when a new backup hash matches. Test evidence:
  test_ledger_contracts.py and test_ledger_recovery.py. All original IDs retained.

## LEDGER-JOURNAL — ledger.core.04-.08

modules/cybra_ledger/journal.py validates the locked file before append.
JSONL must end with a newline. Invalid tails, duplicate fields, nonfinite
amounts and reserved credential keys at any depth are rejected. Preserve
damaged files for review rather than truncating them. Regression evidence:
modules/cybra_ledger/test_journal_regressions.py.

## LEDGER-INVENTORY — ledger.mapping.04-.06 and ledger.init.01-.02

First startup now checks the empty schema separately from repeated startup
with saved data. Require 50 distinct canonical test bindings. Missing,
duplicate or skipped evidence fails QA. See qa/verify_ledger_inventory.py,
qa/ledger_coverage.py and qa/test_ledger_mapping_contract.py.
The HUB requires the explicit QA verdict, empty inventory errors, distinct
binding count and coverage summary to match the per-scenario evidence.
Regenerate legacy receipts with this revision before using its supervisor.

## Вхідне утримання без кінцевого отримувача · 19.12.2026

Обов'язковий додатковий набір Incoming holds у qa/ledger_coverage.py.
50 канонічних ID залишаються без змін. Джерела — ledger/base/incoming_hold_fixture.py та qa/test_incoming_hold_fixture.py.
Лише синтетична БД. Запис HELD не доводить наявності грошей у банку.

| Умова | Критерій приймання | Стан |
|---|---|---|
| Вхід | Надсилач із різних банків, окремий рахунок прийому, валюта й ціла додатна сума у мінімальних одиницях. Немає кінцевих реквізитів. | Два тестові банки |
| Захист від повтору | Один запис на рахунок і ID виписки, включно з 12 конкурентними доставками. Зміна суми, валюти чи банку з тим самим ключем відхиляється. | Локально перевірено |
| Тривале утримання | HELD після перезапуску без автоматичного строку виплати. Рахунки ізольовано. | Локально перевірено |
| Друга адреса | Одна прив’язка навіть за гонки. Не збігається з рахунком приймання. Сума і HELD незмінні. Немає виплати, переказу в Pool чи обміну. | Локально перевірено |
| Реальне надходження | Перевірити договір банку, дозволені строки, походження, підпис виписки, доступ власника, подвійний запис і незалежну звірку. Відкликання, санкційна перевірка й спір блокують розпорядження. | BLOCKED |
| Відновлення | Після Smart Dump звірити суми за валютами, ID, журнал адрес і захист від повторів. Протестувати тривале зберігання та збій під час запису. | OPEN |
| SWIFT | Окремі реквізити вхідного рахунку та майбутнього отримувача. Без підтвердження банку не зараховувати. Окреме рішення про виплату, авторизація кожної операції та звірка результату. | OPEN |

Валютні котирування належать тільки CYBRA Pool. Заборонено використовувати HELD як доступний баланс Pool. Перевірка набору — python -B -m unittest discover -s qa -p test_incoming_hold_fixture.py


## Proposed security and real-payment acceptance extension (2026-12-19)

Status: PROPOSED / NOT_RUN. Preserve all 50 canonical scenario IDs and existing gates G1–G8. These adjacent checks do not count as canonical passes or replace the finance gate. Owner request: finish Ledger, assess vulnerabilities, integrate real payment mechanism and Board. Parliament P09/P01/P12 scope; P02 implementation, P10 finance, P04 safety, P11 independent QA, P03 OPS, P07 hash. Runner: existing isolated HUB offline profile only; no remote dispatch.

| Proposed check | Acceptance evidence |
|---|---|
| SEC-01 authorization | Bind authenticated principal and explicit transaction authorization to debit account, amount, currency, recipient and expiry; reject cross-account and stale requests. Local CLI is not a public payment API. |
| SEC-02 journal integrity | Recompute event digest from canonical debit/credit entries; reject missing events, orphan entries, mismatched currencies, unexpected entry IDs and tampering. Independent verifier must agree. |
| SEC-03 concurrency | Concurrent duplicate and conflicting event IDs, insufficient funds, integer overflow and crash rollback; no double debit. |
| PAY-01 provider boundary | Select licensed provider and documented API with owner approval; sandbox adapter first; isolate credentials; no mock fallback in live mode. |
| PAY-02 payment lifecycle | Durable intent, provider reference, pending/confirmed/failed/unknown/reversed states; timeout is unknown, not success; retries use stable idempotency keys. |
| PAY-03 callback integrity | Verify provider-specific signature, timestamp/replay controls, merchant/account, currency, amount and reference; independently query provider before settlement; duplicate/out-of-order events tested. |
| PAY-04 reconciliation | Match provider settlement statements to immutable double-entry journal; fees, refunds and chargebacks use separate compensating entries; mismatch blocks release. |
| PAY-05 escrow | Use legally supported provider hold/capture/refund flow; local ledger hold alone is not custody. Require explicit authorization and verified release conditions. |
| PAY-06 Board | Bind order/listing ID to payment intent; UI shows pending until verified settlement; preserve account isolation and cross-channel reconciliation. |
| SEC-04 recovery | Restore isolated Smart Dump; verify hashes, journal, provider reconciliation and replay protection before any resumption; never overwrite live state. |

Static review of ledger/base/ledger_db.py (blob c606f21c12b6bd322e112067b3efe667bb8ed4bd): audit checks balanced pairs and events without entries, but does not explicitly reject entries without events, recompute event digests or compare account currencies per event. transfer accepts account IDs without an authenticated principal at this local boundary. These are code-review findings, not demonstrated exploits or claims about deployed API authorization.

Acceptance: implement and independently test exact head; run all 50 original scenarios plus adjacent checks, preserve mapping and report PASS/FAIL/SKIP/BLOCKED separately. NEURO diagnoses failures; Fix Binary proposes isolated repair; repeat QA and HASH; Builder records candidate only. Require IT/QA/Safety/OPS receipts and finance gates. Provider selection, jurisdiction, merchant account, credentials provisioning, independent production evidence and separate transaction authorization remain prerequisites. production_ready=false; financial_posting=false. No live payment, deployment or promotion authorized by this proposal.

## Integrated Ledger live-rail review candidate

See [ledger-live-release-review.md](../../docs/finance/ledger-live-release-review.md). PR81 distinct mappings, PR82 incoming fixture, PR83 quote fixture and PR85 finance guard are combined for offline review. The 12 additional live gates are unverified; the synthetic AI-advisory comparison is not a financial authorization.


## 2026-12-24 — owner token sale / commission-pool offline verifier (QA extension)
- Candidate baseline PR #87 `71b443e365172bfccc8a96e1a5f0ef3671d7c130`; canonical 50 scenario IDs unchanged. Central `ledger.connector` remains BLOCKED, `ledger.restore` PARTIAL.
- Adjacent implementation `modules/cybra_pool/owner_token_sale_verifier.py`, tests `qa/test_owner_token_sale_verifier.py`. TEST-only one-offer read-only verification: exact integer token allocation floor/consideration ceil, unspent remainder, stock conservation, owner proceeds by asset, reject duplicate proof/order, stale/expired offer, double fee or customer-principal delta. Does not authenticate receipt, post, withdraw, or connect PSP/chain. No durable journal or full hot/cold reconciliation claimed.
- Independent local exact-blob PR87 targeted regressions 26/26 (incoming hold 10, portable media 8, portable transfer 5, Pool FX 3); additional verifier 5/5. Full 50-scenario gate, physical media, external PSP/token settlement, production eligibility and QA/Safety/OPS/IT approvals remain unverified. No CI dispatched, no merge, real balances or PM2 touched. Test candidate only.
